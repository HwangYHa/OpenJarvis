"""One-shot MCP execution binds Desktop approval to the exact tool and args."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from openjarvis.mcp.protocol import MCPRequest
from openjarvis.mcp.transport import StreamableHTTPTransport
from openjarvis.security.mcp_catalog import MCPDiscoveryCatalog, canonical_tool_call
from openjarvis.security.personal import (
    ApprovalExecutionRegistry,
    ApprovalManager,
    PolicyDenied,
)
from openjarvis.server.security_approval_routes import router


@pytest.fixture()
def approved_app():
    app = FastAPI()
    app.include_router(router)
    state = app.state
    state.approval_manager = ApprovalManager()
    state.approval_execution_registry = ApprovalExecutionRegistry()
    state.mcp_discovery_catalog = MCPDiscoveryCatalog()
    state.outbound_network_policy = MagicMock()
    state.capability_policy = MagicMock()
    state.capability_policy.check.return_value = True
    state.emergency_stop = MagicMock()
    state.audit_logger = MagicMock()
    state.approval_ui_sessions = MagicMock()
    state.approval_ui_sessions.authorize.return_value = "desktop"
    config = SimpleNamespace(
        tools=SimpleNamespace(mcp=SimpleNamespace(enabled=True, servers="servers")),
        _config_dir=".",
    )
    servers = [{"name": "remote", "url": "https://mcp.example/api",
                "token": "secret"}]
    with (
        patch("openjarvis.core.config.load_config", return_value=config),
        patch("openjarvis.core.config.resolve_mcp_servers",
              side_effect=lambda *_: servers),
        patch("openjarvis.mcp.client.MCPClient") as client,
        patch("openjarvis.mcp.transport.StreamableHTTPTransport") as transport,
    ):
        from openjarvis.server.security_approval_routes import _configured_mcp_server

        _, _, fingerprint = _configured_mcp_server("remote")
        state.mcp_discovery_catalog.put(
            "desktop", "remote", fingerprint,
            [SimpleNamespace(name="safe_tool", parameters={})],
        )
        client.return_value.list_tools.return_value = [
            SimpleNamespace(name="safe_tool", parameters={})
        ]
        client.return_value.call_tool.return_value = {"content": [], "isError": False}
        yield TestClient(app), state, servers, client, transport


HEADERS = {
    "x-approval-session": "test",
    "x-approval-token": "test",
    "x-approval-csrf": "test",
}
CALL = "/v1/security/approvals/mcp/remote/tools/safe_tool/call"


def test_approved_call_is_exactly_once(approved_app):
    http, state, _, client, transport = approved_app
    pending = http.post(CALL, headers=HEADERS,
                        json={"arguments": {"text": "private"}})
    assert pending.status_code == 202
    client.assert_not_called()
    assert "private" in http.get(
        "/v1/security/approvals", headers=HEADERS
    ).json()["actions"][0]["reason"]
    approval_id = pending.json()["approval_id"]
    approved = http.post(
        f"/v1/security/approvals/{approval_id}/approve", headers=HEADERS
    )
    assert approved.status_code == 200
    assert approved.json()["status"] == "completed"
    assert "private" not in str(approved.json())
    transport.return_value.permit_tool_call_once.assert_called_once()
    client.return_value.call_tool.assert_called_once_with(
        "safe_tool", {"text": "private"}
    )
    assert http.post(
        f"/v1/security/approvals/{approval_id}/approve", headers=HEADERS
    ).status_code == 409
    assert client.return_value.call_tool.call_count == 1
    state.outbound_network_policy.request.assert_not_called()


def test_missing_audit_logger_keeps_approval_pending_without_call(approved_app):
    http, state, _, client, transport = approved_app
    pending = http.post(CALL, headers=HEADERS, json={"arguments": {}})
    assert pending.status_code == 202
    approval_id = pending.json()["approval_id"]
    state.audit_logger = None

    result = http.post(
        f"/v1/security/approvals/{approval_id}/approve", headers=HEADERS,
    )
    assert result.status_code == 503
    assert state.approval_manager.is_pending(approval_id)
    client.assert_not_called()
    transport.assert_not_called()


def test_audit_preflight_failure_keeps_approval_pending_without_call(approved_app):
    http, state, _, client, transport = approved_app
    pending = http.post(CALL, headers=HEADERS, json={"arguments": {}})
    assert pending.status_code == 202
    approval_id = pending.json()["approval_id"]
    state.audit_logger = MagicMock()
    state.audit_logger.log.side_effect = OSError("audit database unavailable")

    result = http.post(
        f"/v1/security/approvals/{approval_id}/approve", headers=HEADERS,
    )
    assert result.status_code == 503
    assert "audit database unavailable" not in result.text
    assert state.approval_manager.is_pending(approval_id)
    client.assert_not_called()
    transport.assert_not_called()


def test_completion_audit_failure_never_replays_tool(approved_app):
    http, state, _, client, transport = approved_app
    pending = http.post(CALL, headers=HEADERS, json={"arguments": {}})
    assert pending.status_code == 202
    approval_id = pending.json()["approval_id"]
    state.audit_logger.log.side_effect = [None, OSError("audit unavailable")]

    path = f"/v1/security/approvals/{approval_id}/approve"
    result = http.post(path, headers=HEADERS)
    assert result.status_code == 200
    assert result.json()["status"] == "completed"
    assert state.audit_logger.log.call_count == 2
    assert state.audit_logger.log.call_args_list[0].args[0].action_taken == (
        "approval_execution_started"
    )
    assert http.post(path, headers=HEADERS).status_code == 409
    transport.return_value.permit_tool_call_once.assert_called_once()
    client.return_value.call_tool.assert_called_once()


def test_reviewed_arguments_stay_out_of_persistent_audit(approved_app):
    http, state, _, client, _ = approved_app
    state.audit_logger = MagicMock()
    secret = "AUDIT_SENTINEL_PRIVATE_ARGUMENT"
    pending = http.post(
        CALL, headers=HEADERS, json={"arguments": {"api_key": secret}},
    )
    assert pending.status_code == 202
    approval_id = pending.json()["approval_id"]
    review = http.get("/v1/security/approvals", headers=HEADERS)
    assert secret in review.json()["actions"][0]["reason"]
    approved = http.post(
        f"/v1/security/approvals/{approval_id}/approve", headers=HEADERS,
    )
    assert approved.status_code == 200
    client.return_value.call_tool.assert_called_once_with(
        "safe_tool", {"api_key": secret},
    )
    assert secret not in str(state.audit_logger.log.call_args_list)
    assert secret not in str(approved.json())


@pytest.mark.parametrize("change", ["config", "capability", "catalog", "arguments"])
def test_changed_scope_fails_before_network(approved_app, change):
    http, state, servers, client, transport = approved_app
    pending = http.post(CALL, headers=HEADERS,
                        json={"arguments": {"text": "original"}})
    assert pending.status_code == 202
    if change == "config":
        servers[0]["token"] = "rotated"
    elif change == "capability":
        state.capability_policy.check.return_value = False
    elif change == "catalog":
        state.mcp_discovery_catalog.clear()
    else:
        # A changed body cannot replace a registered continuation.
        assert http.post(CALL, headers=HEADERS,
                         json={"arguments": {"text": "changed"}}).status_code == 202
        state.capability_policy.check.return_value = False
    approved = http.post(
        f"/v1/security/approvals/{pending.json()['approval_id']}/approve",
        headers=HEADERS,
    )
    assert approved.status_code == 409
    transport.assert_not_called()
    client.assert_not_called()


def test_unlisted_tool_and_invalid_arguments_never_connect(approved_app):
    http, _, _, client, transport = approved_app
    assert http.post(
        CALL.replace("safe_tool", "other"), headers=HEADERS,
        json={"arguments": {}},
    ).status_code == 403
    assert http.post(
        CALL, headers=HEADERS, json={"arguments": []},
    ).status_code == 422
    client.assert_not_called()
    transport.assert_not_called()



@pytest.mark.parametrize("decision", ["deny", "cancel"])
def test_rejected_call_never_connects(approved_app, decision):
    http, _, _, client, transport = approved_app
    pending = http.post(CALL, headers=HEADERS, json={"arguments": {}})
    approval_id = pending.json()["approval_id"]
    assert http.post(
        f"/v1/security/approvals/{approval_id}/{decision}",
        headers=HEADERS,
    ).status_code == 200
    assert http.post(
        f"/v1/security/approvals/{approval_id}/approve",
        headers=HEADERS,
    ).status_code == 409
    transport.assert_not_called()
    client.assert_not_called()


def test_removed_live_tool_never_calls(approved_app):
    http, _, _, client, transport = approved_app
    pending = http.post(CALL, headers=HEADERS, json={"arguments": {}})
    client.return_value.list_tools.return_value = []
    result = http.post(
        f"/v1/security/approvals/{pending.json()['approval_id']}/approve",
        headers=HEADERS,
    )
    assert result.status_code == 409
    transport.return_value.permit_tool_call_once.assert_not_called()
    client.return_value.call_tool.assert_not_called()
    client.return_value.close.assert_called_once()



def test_capability_revoked_during_live_listing_blocks_call(approved_app):
    http, state, _, client, transport = approved_app
    pending = http.post(CALL, headers=HEADERS, json={"arguments": {}})

    def revoke_after_listing():
        state.capability_policy.check.return_value = False
        return [SimpleNamespace(name="safe_tool", parameters={})]

    client.return_value.list_tools.side_effect = revoke_after_listing
    result = http.post(
        f"/v1/security/approvals/{pending.json()['approval_id']}/approve",
        headers=HEADERS,
    )
    assert result.status_code == 409
    transport.return_value.permit_tool_call_once.assert_not_called()
    client.return_value.call_tool.assert_not_called()
    client.return_value.close.assert_called_once()


def test_mcp_tool_error_does_not_leak_result(approved_app):
    http, _, _, client, _ = approved_app
    client.return_value.call_tool.return_value = {
        "isError": True, "content": [{"text": "private error"}],
    }
    pending = http.post(CALL, headers=HEADERS, json={"arguments": {}})
    result = http.post(
        f"/v1/security/approvals/{pending.json()['approval_id']}/approve",
        headers=HEADERS,
    )
    assert result.status_code == 200
    assert result.json()["status"] == "failed"
    assert "private error" not in str(result.json())



def test_configured_exclusion_blocks_discovery_and_call(approved_app):
    http, state, servers, client, transport = approved_app
    servers[0]["exclude_tools"] = ["safe_tool"]
    from openjarvis.server.security_approval_routes import _configured_mcp_server

    _, _, fingerprint = _configured_mcp_server("remote")
    state.mcp_discovery_catalog.put(
        "desktop", "remote", fingerprint,
        [SimpleNamespace(name="safe_tool", parameters={})],
    )
    pending = http.post(CALL, headers=HEADERS, json={"arguments": {}})
    # Even a stale catalog entry must not bypass the current configured filter.
    assert pending.status_code == 403
    client.assert_not_called()
    transport.assert_not_called()


def test_transport_consumes_exact_call_grant_before_post():
    policy = MagicMock()
    policy.request.return_value = MagicMock(
        headers={}, text='{"jsonrpc":"2.0","id":0,"result":{}}'
    )
    transport = StreamableHTTPTransport(
        "https://mcp.example/api", network_policy=policy,
        allow_external=True, configured_host="mcp.example",
    )
    try:
        args, digest = canonical_tool_call("safe_tool", {"x": 1})
        with pytest.raises(PolicyDenied):
            transport.send(MCPRequest("tools/call", {
                "name": "safe_tool", "arguments": args,
            }))
        policy.request.assert_not_called()
        transport.permit_tool_call_once("safe_tool", digest)
        with pytest.raises(PolicyDenied):
            transport.send(MCPRequest("tools/call", {
                "name": "safe_tool", "arguments": {"x": 2},
            }))
        policy.request.assert_not_called()
        transport.permit_tool_call_once("safe_tool", digest)
        transport.send(MCPRequest("tools/call", {
            "name": "safe_tool", "arguments": args,
        }))
        assert policy.request.call_count == 1
        with pytest.raises(PolicyDenied):
            transport.send(MCPRequest("tools/call", {
                "name": "safe_tool", "arguments": args,
            }))
        assert policy.request.call_count == 1
    finally:
        transport.close()
