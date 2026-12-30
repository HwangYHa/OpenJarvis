"""Headless SystemBuilder must not bypass protected outbound boundaries."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest

from openjarvis.agents.tool_resolver import _SpecOverrideTool
from openjarvis.core.config import JarvisConfig
from openjarvis.security.personal import PolicyDenied
from openjarvis.system.builder import SystemBuilder
from openjarvis.tools.http_request import HttpRequestTool
from openjarvis.tools.web_search import WebSearchTool


def _wrapped(tool, alias):
    return _SpecOverrideTool(
        tool,
        {"type": "function", "function": {
            "name": alias, "description": alias,
            "parameters": {"type": "object", "properties": {}},
        }},
    )


def test_headless_tool_aliases_receive_protected_policy():
    policy = MagicMock()
    security = SimpleNamespace(
        network_policy=policy, capability_policy=MagicMock(),
        emergency_stop=MagicMock(), approvals=MagicMock(),
    )
    web = WebSearchTool(engine="youcom")
    http = HttpRequestTool()
    protected = SystemBuilder._protect_tool_instances(
        [_wrapped(web, "custom_search"), _wrapped(http, "custom_http")],
        security,
    )
    assert len(protected) == 2
    assert web._network_policy is policy
    assert web._approval_manager is security.approvals
    assert web._approval_registry is None
    assert http._protected_runtime is True


def test_headless_search_without_outbound_policy_is_not_exposed():
    security = SimpleNamespace(
        network_policy=None, capability_policy=None,
        emergency_stop=None, approvals=None,
    )
    web = WebSearchTool(engine="youcom")
    http = HttpRequestTool()
    protected = SystemBuilder._protect_tool_instances([web, http], security)
    assert protected == [http]
    assert http._protected_runtime is True


def test_protected_builder_requires_policy_before_mcp_client():
    builder = SystemBuilder(config=JarvisConfig())
    with (
        patch("openjarvis.mcp.transport.StreamableHTTPTransport") as transport,
        patch("openjarvis.mcp.client.MCPClient") as client,
        pytest.raises(PolicyDenied),
    ):
        builder._discover_external_mcp({
            "name": "remote", "url": "https://example.test/mcp",
        })
    transport.assert_not_called()
    client.assert_not_called()


def test_protected_builder_pins_mcp_to_policy_and_default_deny():
    builder = SystemBuilder(config=JarvisConfig())
    policy = MagicMock()
    builder._security_context = SimpleNamespace(network_policy=policy)
    with (
        patch("openjarvis.mcp.transport.StreamableHTTPTransport") as transport,
        patch("openjarvis.mcp.client.MCPClient") as client,
        patch("openjarvis.tools.mcp_adapter.MCPToolProvider") as provider,
    ):
        provider.return_value.discover.return_value = []
        result = builder._discover_external_mcp({
            "name": "remote", "url": "https://example.test/mcp",
            "token": "private",
        })
    assert result == []
    assert transport.call_args.kwargs["network_policy"] is policy
    assert transport.call_args.kwargs["allow_external"] is False
    client.return_value.initialize.assert_called_once()
