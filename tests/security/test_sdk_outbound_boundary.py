"""SDK tool construction and digest collection remain inside the protected boundary."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from openjarvis.agents._stubs import AgentResult
from openjarvis.core.config import JarvisConfig
from openjarvis.sdk import Jarvis
from openjarvis.tools.digest_collect import DigestCollectTool
from openjarvis.tools.http_request import HttpRequestTool
from openjarvis.tools.web_search import WebSearchTool


class _ProbeAgent:
    accepts_tools = True
    seen_tools = None

    def __init__(self, engine, model, *, tools, **kwargs):
        type(self).seen_tools = tools

    def run(self, query, context=None):
        return AgentResult(content="ok", turns=1)


def _invoke_sdk(security):
    config = JarvisConfig()
    config.security.enabled = True
    config.agent.context_from_memory = False
    jarvis = Jarvis(config=config, model="model")
    jarvis._engine = MagicMock()
    jarvis._security_context = security
    with (
        patch("openjarvis.core.registry.AgentRegistry.contains", return_value=True),
        patch("openjarvis.core.registry.AgentRegistry.get", return_value=_ProbeAgent),
        patch("openjarvis.cli.ask._build_tools",
              return_value=[WebSearchTool(engine="youcom"), HttpRequestTool()]),
        patch("openjarvis.security.runtime.agent_security_kwargs", return_value={}),
        patch("openjarvis.security.runtime.wire_agent_security"),
    ):
        result = jarvis._run_agent(
            "probe", "query", "model", tools=["web_search", "http_request"],
            temperature=0.2, max_tokens=100, context=False,
        )
    jarvis.close()
    return result


def test_sdk_with_policy_wires_both_outbound_tools():
    policy = MagicMock()
    security = SimpleNamespace(
        network_policy=policy, capability_policy=MagicMock(),
        emergency_stop=MagicMock(), approvals=MagicMock(),
    )
    assert _invoke_sdk(security)["content"] == "ok"
    web = next(t for t in _ProbeAgent.seen_tools if isinstance(t, WebSearchTool))
    http = next(t for t in _ProbeAgent.seen_tools if isinstance(t, HttpRequestTool))
    assert web._network_policy is policy
    assert web._approval_registry is None
    assert http._protected_runtime is True


def test_sdk_missing_policy_drops_search_and_keeps_http_guarded():
    assert _invoke_sdk(SimpleNamespace(
        network_policy=None, capability_policy=None,
        emergency_stop=None, approvals=None,
    ))["content"] == "ok"
    assert len(_ProbeAgent.seen_tools) == 1
    assert isinstance(_ProbeAgent.seen_tools[0], HttpRequestTool)
    assert _ProbeAgent.seen_tools[0]._protected_runtime is True


def test_protected_digest_never_instantiates_connectors():
    tool = DigestCollectTool()
    tool._protected_runtime = True
    with patch("openjarvis.core.registry.ConnectorRegistry.get") as get:
        result = tool.execute(sources=["gmail", "hackernews"])
    get.assert_not_called()
    assert result.metadata["sources_ok"] == []
    assert len(result.metadata["sources_failed"]) == 2


def test_builder_marks_digest_for_managed_sync():
    from openjarvis.system.builder import SystemBuilder

    tool = DigestCollectTool()
    assert SystemBuilder._protect_tool_instances(
        [tool], SimpleNamespace(network_policy=None)
    ) == [tool]
    assert tool._protected_runtime is True
