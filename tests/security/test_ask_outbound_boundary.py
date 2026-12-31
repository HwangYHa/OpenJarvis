"""Headless jarvis ask must use the same outbound boundary as serve."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from openjarvis.cli.ask import _run_agent
from openjarvis.core.config import JarvisConfig
from openjarvis.tools.http_request import HttpRequestTool
from openjarvis.tools.web_search import WebSearchTool


class _Agent:
    accepts_tools = True
    tools_seen = None

    def __init__(self, engine, model, *, tools, **kwargs):
        type(self).tools_seen = tools

    def run(self, query, *, context):
        return "complete"


def _config():
    config = JarvisConfig()
    config.security.enabled = True
    config.skills.enabled = False
    config.traces.enabled = False
    config.agent.context_from_memory = False
    return config


def _invoke(config, security):
    with (
        patch("openjarvis.core.registry.AgentRegistry.contains",
              return_value=True),
        patch("openjarvis.core.registry.AgentRegistry.get",
              return_value=_Agent),
        patch("openjarvis.cli.ask._build_tools",
              side_effect=lambda *_: [WebSearchTool(engine="youcom"),
                                       HttpRequestTool()]),
        patch("openjarvis.mcp.loader.load_mcp_tools_from_config",
              return_value=([], [])) as loader,
        patch("openjarvis.security.runtime.agent_security_kwargs",
              return_value={}),
        patch("openjarvis.security.runtime.wire_agent_security"),
    ):
        result = _run_agent(
            "orchestrator", "query", MagicMock(), "model",
            ["web_search", "http_request"], config, MagicMock(),
            0.2, 100, security_context=security, no_context=True,
        )
    return result, loader


def test_ask_without_broker_drops_search_and_never_loads_mcp():
    result, loader = _invoke(_config(), None)
    assert result == "complete"
    loader.assert_not_called()
    assert len(_Agent.tools_seen) == 1
    assert isinstance(_Agent.tools_seen[0], HttpRequestTool)
    assert _Agent.tools_seen[0]._protected_runtime is True


def test_ask_with_broker_pins_mcp_and_keeps_web_fail_closed():
    policy = MagicMock()
    security = SimpleNamespace(
        network_policy=policy, capability_policy=MagicMock(),
        emergency_stop=MagicMock(), approvals=MagicMock(),
    )
    result, loader = _invoke(_config(), security)
    assert result == "complete"
    assert loader.call_args.kwargs["network_policy"] is policy
    assert loader.call_args.kwargs["allow_external"] is False
    web = next(tool for tool in _Agent.tools_seen
               if isinstance(tool, WebSearchTool))
    assert web._network_policy is policy
    assert web._approval_registry is None
