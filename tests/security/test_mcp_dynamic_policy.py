"""Dynamic server MCP discovery must use the app-owned outbound policy."""

from __future__ import annotations

import json
import socket
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest

from openjarvis.mcp.protocol import MCPRequest
from openjarvis.security.personal import OutboundNetworkPolicy, PolicyDenied
from openjarvis.server.agent_manager_routes import _get_mcp_tools


def test_dynamic_http_mcp_without_app_policy_never_creates_transport():
    config = SimpleNamespace(
        tools=SimpleNamespace(
            mcp=SimpleNamespace(enabled=True, servers="configured-servers")
        ),
        _config_dir=".",
    )
    with (
        patch("openjarvis.core.config.load_config", return_value=config),
        patch(
            "openjarvis.core.config.resolve_mcp_servers",
            return_value=[{"name": "remote", "url": "https://example.test/mcp"}],
        ),
        patch("openjarvis.mcp.transport.StreamableHTTPTransport") as transport,
        patch("openjarvis.mcp.client.MCPClient") as client,
    ):
        assert _get_mcp_tools(SimpleNamespace()) == ([], {})
    transport.assert_not_called()
    client.assert_not_called()


@pytest.mark.parametrize(
    "url,reason",
    [
        ("https://example.test/mcp?token=private", "explicit_approval_required"),
        ("http://user:secret@example.test/mcp", "url_credentials"),
        ("http://127.0.0.1:9583/mcp", "explicit_approval_required"),
    ],
)
def test_dynamic_mcp_denied_before_http_and_audited(url, reason):
    audit = MagicMock()
    policy = OutboundNetworkPolicy(
        search_allowlist=["example.test"], audit_logger=audit
    )
    config = SimpleNamespace(
        tools=SimpleNamespace(
            mcp=SimpleNamespace(enabled=True, servers="configured-servers")
        ),
        _config_dir=".",
    )
    state = SimpleNamespace(outbound_network_policy=policy)
    seen = []

    class Client:
        def __init__(self, transport):
            seen.append(transport)
            self.transport = transport

        def initialize(self):
            self.transport.send(MCPRequest(method="initialize", id=1))

        def close(self):
            self.transport.close()

    with (
        patch("openjarvis.core.config.load_config", return_value=config),
        patch(
            "openjarvis.core.config.resolve_mcp_servers",
            return_value=[{"name": "test", "url": url, "token": "private-token"}],
        ),
        patch("openjarvis.mcp.client.MCPClient", Client),
        patch("httpx.Client") as http_client,
    ):
        assert _get_mcp_tools(state) == ([], {})

    assert len(seen) == 1
    assert seen[0]._network_policy is policy
    assert seen[0]._allow_external is False
    http_client.return_value.post.assert_not_called()
    audit.log.assert_called_once()
    event = audit.log.call_args.args[0]
    detail = json.loads(event.content_preview)
    assert detail == {
        "source": "mcp.transport",
        "capability": "mcp:connect",
        "reason": reason,
    }
    assert "private-token" not in event.content_preview
    assert "secret" not in event.content_preview
    assert "token=private" not in event.content_preview


def test_transport_does_not_turn_policy_denial_into_http_fallback():
    from openjarvis.mcp.transport import StreamableHTTPTransport

    policy = OutboundNetworkPolicy(search_allowlist=["example.test"])
    with patch("httpx.Client") as http_client:
        transport = StreamableHTTPTransport(
            "https://example.test/mcp", network_policy=policy, allow_external=False
        )
        with pytest.raises(PolicyDenied):
            transport.send(MCPRequest(method="tools/list", id=1))
        http_client.return_value.post.assert_not_called()


def test_future_approved_mcp_uses_pinned_transport_without_proxy():
    from openjarvis.mcp.transport import StreamableHTTPTransport

    calls = []

    class Response:
        status = 200

        def read(self, _limit):
            return b'{"jsonrpc":"2.0","id":1,"result":{"tools":[]}}'

        def getheaders(self):
            return [("Content-Type", "application/json")]

    class Connection:
        def __init__(self, host, port, *, pinned_ip, timeout):
            calls.append((host, port, pinned_ip))

        def request(self, method, target, body=None, headers=None):
            calls.append((method, target, json.loads(body), headers))

        def getresponse(self):
            return Response()

        def close(self):
            pass

    policy = OutboundNetworkPolicy(search_allowlist=["mcp.example"])
    transport = StreamableHTTPTransport(
        "https://mcp.example/api/mcp",
        token="private-token",
        network_policy=policy,
        allow_external=True,
        configured_host="mcp.example",
    )
    with (
        patch.object(socket, "getaddrinfo", return_value=[
            (None, None, None, None, ("8.8.8.8", 443)),
        ]),
        patch("openjarvis.security.personal._PinnedHTTPSConnection", Connection),
        patch.object(transport._client, "post") as raw_post,
    ):
        response = transport.send(MCPRequest(method="tools/list", id=1))

    assert response.result == {"tools": []}
    assert calls[0] == ("mcp.example", 443, "8.8.8.8")
    assert calls[1][0:2] == ("POST", "/api/mcp")
    assert calls[1][2]["method"] == "tools/list"
    assert calls[1][3]["Authorization"] == "Bearer private-token"
    raw_post.assert_not_called()


@pytest.mark.parametrize("method", ["tools/call", "resources/read", "ping"])
def test_approved_mcp_discovery_does_not_authorize_other_methods(method):
    from openjarvis.mcp.transport import StreamableHTTPTransport

    audit = MagicMock()
    policy = OutboundNetworkPolicy(
        search_allowlist=["mcp.example"], audit_logger=audit
    )
    transport = StreamableHTTPTransport(
        "https://mcp.example/api/mcp", network_policy=policy,
        allow_external=True, configured_host="mcp.example",
    )
    with (
        patch.object(policy, "request") as outbound,
        patch.object(transport._client, "post") as raw_post,
    ):
        with pytest.raises(PolicyDenied, match="separate approval"):
            transport.send(MCPRequest(method=method, id=1))
    outbound.assert_not_called()
    raw_post.assert_not_called()
    audit.log.assert_called_once()
    detail = json.loads(audit.log.call_args.args[0].content_preview)
    assert detail == {
        "source": "mcp.transport",
        "capability": "mcp:execute",
        "reason": "method_requires_approval",
    }


def test_future_approved_mcp_blocks_private_dns_before_post():
    from openjarvis.mcp.transport import StreamableHTTPTransport

    policy = OutboundNetworkPolicy(search_allowlist=["mcp.example"])
    transport = StreamableHTTPTransport(
        "https://mcp.example/api/mcp", network_policy=policy,
        allow_external=True, configured_host="mcp.example",
    )
    with (
        patch.object(socket, "getaddrinfo", return_value=[
            (None, None, None, None, ("10.0.0.3", 443)),
        ]),
        patch("openjarvis.security.personal._PinnedHTTPSConnection") as pinned,
        patch.object(transport._client, "post") as raw_post,
    ):
        with pytest.raises(PolicyDenied):
            transport.send(MCPRequest(method="initialize", id=1))
    pinned.assert_not_called()
    raw_post.assert_not_called()
