"""Adversarial security wiring tests for the programmatic app factory."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

pytest.importorskip("fastapi")

from openjarvis.core.config import JarvisConfig
from openjarvis.core.events import EventBus, EventType
from openjarvis.security import SecurityContext
from openjarvis.security.capabilities import CapabilityPolicy
from openjarvis.server.app import create_app


def _config() -> JarvisConfig:
    config = JarvisConfig()
    config.analytics.enabled = False
    config.traces.enabled = False
    config.security.enabled = True
    return config


def _runtime_config() -> JarvisConfig:
    """Factory config without external analytics or derived security."""
    config = JarvisConfig()
    config.analytics.enabled = False
    config.traces.enabled = False
    config.security.enabled = False
    return config


def test_research_route_receives_app_owned_outbound_policy(monkeypatch) -> None:
    from fastapi.testclient import TestClient

    from openjarvis.server import research_router

    policy = object()
    context = SimpleNamespace(
        network_policy=policy, capability_policy=None, rate_limiter=None,
        audit_logger=None, approvals=None, emergency_stop=None, ui_sessions=None,
    )
    app = create_app(
        MagicMock(), "model", config=_runtime_config(), security_context=context,
    )
    received = []

    async def fake_stream(query, **kwargs):
        received.append((query, kwargs["network_policy"]))
        yield 'data: {"type": "done"}\n\n'

    monkeypatch.setattr(research_router, "_stream_research", fake_stream)
    with TestClient(app) as client:
        response = client.post("/api/research", json={"query": "local notes"})

    assert response.status_code == 200
    assert app.state.outbound_network_policy is policy
    assert received == [("local notes", policy)]


def test_factory_derives_missing_security_and_secures_prebuilt_agent(
    monkeypatch,
) -> None:
    engine = MagicMock(name="raw-engine")
    wrapped = MagicMock(name="wrapped-engine")
    policy = object()
    limiter = object()
    audit = object()
    setup = MagicMock(
        return_value=SecurityContext(
            engine=wrapped,
            capability_policy=policy,
            rate_limiter=limiter,
            audit_logger=audit,
        )
    )
    monkeypatch.setattr("openjarvis.security.setup_security", setup)
    agent = SimpleNamespace(
        agent_id="tool-agent",
        _engine=engine,
        _executor=SimpleNamespace(
            _capability_policy=None,
            _rate_limiter=None,
            _agent_id="",
        ),
    )

    app = create_app(engine, "model", agent=agent, config=_config())

    setup.assert_called_once()
    assert app.state.engine is wrapped
    assert app.state.bus is not None
    assert app.state.capability_policy is policy
    assert app.state.rate_limiter is limiter
    assert app.state.audit_logger is audit
    assert agent._engine is wrapped
    assert agent._bus is app.state.bus
    assert agent._executor._bus is app.state.bus
    assert agent._executor._capability_policy is policy
    assert agent._executor._rate_limiter is limiter
    assert agent._executor._agent_id == "tool-agent"


def test_factory_preserves_explicit_security_primitives(monkeypatch) -> None:
    derived_policy = object()
    derived_limiter = object()
    derived_audit = object()
    explicit_policy = object()
    explicit_limiter = object()
    setup = MagicMock(
        return_value=SecurityContext(
            engine="wrapped",
            capability_policy=derived_policy,
            rate_limiter=derived_limiter,
            audit_logger=derived_audit,
        )
    )
    monkeypatch.setattr("openjarvis.security.setup_security", setup)

    app = create_app(
        "raw",
        "model",
        config=_config(),
        capability_policy=explicit_policy,
        rate_limiter=explicit_limiter,
    )

    assert app.state.engine == "wrapped"
    assert app.state.capability_policy is explicit_policy
    assert app.state.rate_limiter is explicit_limiter
    assert app.state.audit_logger is derived_audit


def test_factory_propagates_strict_security_setup_failure(monkeypatch) -> None:
    monkeypatch.setattr(
        "openjarvis.security.setup_security",
        MagicMock(side_effect=RuntimeError("policy failed")),
    )

    with pytest.raises(RuntimeError, match="policy failed"):
        create_app("raw", "model", config=_config())


def test_factory_synchronizes_prebuilt_rlm_lazy_executor_runtime(monkeypatch) -> None:
    from openjarvis.agents.rlm import RLMAgent
    from openjarvis.agents.rlm_repl import RLMRepl

    engine = MagicMock()
    engine.generate.side_effect = [
        {"content": "```python\nsentinel = 42\n```", "finish_reason": "stop"},
        {"content": "finished", "finish_reason": "stop"},
    ]
    bus = EventBus(record_history=True)
    policy = CapabilityPolicy(default_deny=True)
    # Permit the top-level agent gate, but not the lazily-created REPL tool.
    policy.grant("server-rlm", "code:execute", "agent_run")

    class _Limiter:
        def __init__(self):
            self.keys = []

        def check(self, key):
            self.keys.append(key)
            return True, 0.0

    limiter = _Limiter()
    agent = RLMAgent(engine, "model")
    repl_execute = MagicMock(return_value="should not execute")
    monkeypatch.setattr(RLMRepl, "execute", repl_execute)

    app = create_app(
        engine,
        "model",
        agent=agent,
        agent_name="server-rlm",
        bus=bus,
        capability_policy=policy,
        rate_limiter=limiter,
        config=_runtime_config(),
    )
    result = app.state.agent.run("execute generated code")

    assert result.content == "finished"
    repl_execute.assert_not_called()
    assert agent._runtime_bus is bus
    assert agent._runtime_capability_policy is policy
    assert agent._runtime_rate_limiter is limiter
    assert agent._runtime_agent_id == "server-rlm"
    assert limiter.keys == [
        "server-rlm:agent_run",
        "server-rlm:rlm_repl",
    ]
    assert any(
        event.event_type == EventType.CAPABILITY_DENIED
        and event.data
        == {
            "agent_id": "server-rlm",
            "capability": "code:execute",
            "tool": "rlm_repl",
        }
        for event in bus.history
    )


def test_factory_preserves_prebuilt_rlm_policy_and_limiter_while_reidentifying() -> (
    None
):
    from openjarvis.agents.rlm import RLMAgent

    engine = MagicMock()
    agent_policy = CapabilityPolicy(default_deny=True)
    server_policy = CapabilityPolicy(default_deny=True)
    agent_limiter = object()
    server_limiter = object()
    agent = RLMAgent(
        engine,
        "model",
        capability_policy=agent_policy,
        rate_limiter=agent_limiter,
        agent_id="prebuilt-id",
    )

    create_app(
        engine,
        "model",
        agent=agent,
        agent_name="server-id",
        capability_policy=server_policy,
        rate_limiter=server_limiter,
        config=_runtime_config(),
    )

    assert agent._capability_policy is agent_policy
    assert agent._runtime_capability_policy is agent_policy
    assert agent._rate_limiter is agent_limiter
    assert agent._runtime_rate_limiter is agent_limiter
    assert agent._runtime_agent_id == "server-id"


def test_factory_overrides_prebuilt_executor_identity_at_server_boundary() -> None:
    from openjarvis.agents.orchestrator import OrchestratorAgent
    from openjarvis.core.types import ToolCall, ToolResult
    from openjarvis.tools._stubs import BaseTool, ToolSpec

    class _AdminTool(BaseTool):
        @property
        def spec(self) -> ToolSpec:
            return ToolSpec(
                name="tenant_admin_probe",
                description="Identity regression probe.",
                required_capabilities=["system:admin"],
            )

        def execute(self, **params) -> ToolResult:
            return ToolResult(tool_name=self.spec.name, content="executed")

    engine = MagicMock()
    bus = EventBus(record_history=True)
    policy = CapabilityPolicy(default_deny=True)
    # This grant demonstrates the bypass: the prebuilt class-default identity
    # is privileged, while the identity assigned by the server is not.
    policy.grant("orchestrator", "system:admin", "tenant_admin_probe")
    agent = OrchestratorAgent(engine, "model", tools=[_AdminTool()])
    assert agent._executor._agent_id == "orchestrator"

    create_app(
        engine,
        "model",
        agent=agent,
        agent_name="tenant-denied",
        bus=bus,
        capability_policy=policy,
        config=_runtime_config(),
    )
    result = agent._executor.execute(
        ToolCall(id="identity-probe", name="tenant_admin_probe", arguments="{}")
    )

    assert not result.success
    assert "system:admin" in result.content
    assert agent._runtime_agent_id == "tenant-denied"
    assert agent._executor._agent_id == "tenant-denied"
    assert any(
        event.event_type == EventType.CAPABILITY_DENIED
        and event.data
        == {
            "agent_id": "tenant-denied",
            "capability": "system:admin",
            "tool": "tenant_admin_probe",
        }
        for event in bus.history
    )


def test_factory_wires_primary_chat_executor_to_approval_registry() -> None:
    from openjarvis.agents.orchestrator import OrchestratorAgent
    from openjarvis.core.types import ToolCall
    from openjarvis.security.personal import ApprovalManager, EmergencyStop
    from openjarvis.tools._stubs import BaseTool, ToolSpec

    class _WriteTool(BaseTool):
        @property
        def spec(self) -> ToolSpec:
            return ToolSpec(
                name="primary_chat_write_probe",
                description="Approval wiring probe.",
                requires_confirmation=True,
            )

        def execute(self, **params):
            raise AssertionError("Approval must be required before execution")

    approvals = ApprovalManager()
    stop = EmergencyStop()
    agent = OrchestratorAgent(MagicMock(), "model", tools=[_WriteTool()])
    app = create_app(
        MagicMock(),
        "model",
        agent=agent,
        approval_manager=approvals,
        emergency_stop=stop,
        config=_runtime_config(),
    )

    executor = agent._executor
    assert executor._approval_manager is approvals
    assert executor._emergency_stop is stop
    pending = executor.execute(
        ToolCall("primary-chat", "primary_chat_write_probe", "{}")
    )
    assert pending.metadata["pending"] is True
    pending_id = pending.metadata["approval_id"]
    assert app.state.approval_manager.is_pending(pending_id)
    assert app.state.approval_execution_registry.contains(pending_id)


def test_factory_wires_web_search_to_app_owned_approval_registry() -> None:
    from openjarvis.agents.orchestrator import OrchestratorAgent
    from openjarvis.security.personal import (
        ApprovalManager,
        EmergencyStop,
        OutboundNetworkPolicy,
    )
    from openjarvis.tools.web_search import WebSearchTool

    approvals = ApprovalManager()
    stop = EmergencyStop()
    caps = CapabilityPolicy(default_deny=True)
    policy = OutboundNetworkPolicy(search_allowlist=["api.you.com"])
    web = WebSearchTool(engine="youcom", network_policy=policy)
    agent = OrchestratorAgent(MagicMock(), "model", tools=[web])
    app = create_app(
        MagicMock(), "model", agent=agent, config=_runtime_config(),
        security_context=SecurityContext(engine=MagicMock(), network_policy=policy),
        approval_manager=approvals, emergency_stop=stop, capability_policy=caps,
    )
    assert web._approval_manager is approvals
    assert agent._network_policy is policy
    assert web._approval_registry is app.state.approval_execution_registry
    pending = web.execute(query="test query")
    assert pending.metadata["pending"] is True
    assert approvals.is_pending(pending.metadata["approval_id"])


@pytest.mark.parametrize(
    "outcome", ["approve", "deny", "cancel", "expired", "stopped", "restart", "failed"]
)
def test_chat_pending_approval_is_listed_and_resumed_by_the_same_app(
    tmp_path, monkeypatch, outcome
) -> None:
    """Exercise the production SSE, trusted API and file tool in one app."""
    import json
    import time

    from fastapi.testclient import TestClient

    from openjarvis.agents.orchestrator import OrchestratorAgent
    from openjarvis.security import personal
    from openjarvis.security.personal import (
        ApprovalManager,
        EmergencyStop,
        TrustedUISessionManager,
    )
    from openjarvis.tools.file_write import FileWriteTool

    target = tmp_path / "approved-by-chat.txt"
    arguments = json.dumps({"path": target.name, "content": "safe", "mode": "append"})
    engine = MagicMock()
    engine.engine_id = "mock"
    engine.generate.return_value = {
        "content": "",
        "tool_calls": [
            {"id": "chat-call", "name": "file_write", "arguments": arguments}
        ],
        "usage": {},
        "finish_reason": "tool_calls",
    }
    approvals = ApprovalManager(ttl_seconds=60)
    tool = FileWriteTool(allowed_dirs=[str(tmp_path)])
    execute = MagicMock(wraps=tool.execute)
    monkeypatch.setattr(tool, "execute", execute)
    agent = OrchestratorAgent(
        engine, "qwen3.5:9b", tools=[tool]
    )
    config = _config()
    config.security.local_only = False
    context = SecurityContext(
        engine=engine,
        approvals=approvals,
        emergency_stop=EmergencyStop(),
        ui_sessions=TrustedUISessionManager(),
        audit_logger=MagicMock(),
    )
    setup = MagicMock(side_effect=AssertionError("CLI security context was rebuilt"))
    monkeypatch.setattr("openjarvis.security.setup_security", setup)
    app = create_app(
        engine,
        "qwen3.5:9b",
        agent=agent,
        security_context=context,
        config=config,
    )
    setup.assert_not_called()
    assert agent._executor._approval_manager is context.approvals
    assert app.state.approval_manager is context.approvals
    assert app.state.approval_ui_sessions is context.ui_sessions
    execute_call = MagicMock(wraps=agent._executor.execute)
    monkeypatch.setattr(agent._executor, "execute", execute_call)

    def trusted_headers(app):
        session = app.state.approval_ui_sessions.issue_for_desktop("test-user")
        return {
            "x-approval-session": session.id,
            "x-approval-token": session.token,
            "x-approval-csrf": session.csrf_token,
        }

    headers = trusted_headers(app)
    if outcome == "failed":
        monkeypatch.setattr(
            app.state.approval_execution_registry,
            "register",
            MagicMock(side_effect=RuntimeError("registration failed")),
        )

    list_url = "/v1/security/approvals"
    with TestClient(app) as client:
        response = client.post(
            "/v1/chat/completions",
            json={
                "model": "qwen3.5:9b",
                "messages": [{"role": "user", "content": "create the test file"}],
                "stream": True,
            },
        )
        assert response.status_code == 200
        assert response.text.endswith("data: [DONE]\n\n")
        status, = (
            json.loads(event.split("\ndata: ", 1)[1])
            for event in response.text.split("\n\n")
            if event.startswith("event: execution_status\n")
        )
        assert not target.exists()
        execute.assert_not_called()
        execute_call.assert_called_once()
        execute_call.reset_mock()
        assert client.get(list_url).status_code == 403
        listed = client.get(list_url, headers=headers)
        assert listed.status_code == 200
        if outcome == "failed":
            assert status == {"state": "failed"}
            assert listed.json()["actions"] == []
            engine.generate.assert_called_once()
            return

        assert status["state"] == "pending_approval"
        approval_id = status["approval_id"]
        assert [item["id"] for item in listed.json()["actions"]] == [approval_id]
        assert approvals.is_pending(approval_id)
        assert app.state.approval_execution_registry.contains(approval_id)
        path = f"{list_url}/{approval_id}"

        if outcome == "restart":
            restarted = create_app(
                engine,
                "qwen3.5:9b",
                config=_runtime_config(),
                approval_manager=ApprovalManager(),
                approval_ui_sessions=TrustedUISessionManager(),
            )
            with TestClient(restarted) as new_client:
                assert new_client.get(list_url, headers=headers).status_code == 403
                new_headers = trusted_headers(restarted)
                assert new_client.get(list_url, headers=new_headers).json() == {
                    "actions": [], "count": 0
                }
                old_approval = new_client.post(f"{path}/approve", headers=new_headers)
                assert old_approval.status_code == 409
            assert not target.exists()
            execute.assert_not_called()
            return

        if outcome == "expired":
            now = time.monotonic()
            monkeypatch.setattr(
                personal, "time", SimpleNamespace(monotonic=lambda: now + 61)
            )
            assert client.get(list_url, headers=headers).json()["count"] == 0
            assert not app.state.approval_execution_registry.contains(approval_id)
        elif outcome == "stopped":
            app.state.emergency_stop.activate()
            assert client.get(list_url, headers=headers).json()["count"] == 0
            assert not app.state.approval_execution_registry.contains(approval_id)
            app.state.emergency_stop.clear()

        decision = outcome if outcome in {"deny", "cancel"} else "approve"
        decided = client.post(f"{path}/{decision}", headers=headers)
        if outcome in {"expired", "stopped"}:
            assert decided.status_code == 409
        else:
            assert decided.status_code == 200
            assert decided.json()["status"] == {
                "approve": "completed", "deny": "denied", "cancel": "cancelled"
            }[outcome]
        assert client.get(list_url, headers=headers).json()["count"] == 0
        assert client.post(f"{path}/approve", headers=headers).status_code == 409
        if outcome == "approve":
            assert target.read_text(encoding="utf-8") == "safe"
            execute.assert_called_once()
            execute_call.assert_called_once()
        else:
            assert not target.exists()
            execute.assert_not_called()
            execute_call.assert_not_called()


@pytest.mark.parametrize("profile", ["", "personal", "shared", "server"])
def test_factory_rejects_invalid_enabled_policy_in_every_profile(tmp_path, profile):
    config = _config()
    config.security.profile = profile
    config.security.capabilities.enabled = True
    path = tmp_path / "invalid-policy.json"
    path.write_text("{invalid}")
    config.security.capabilities.policy_path = str(path)
    with pytest.raises(RuntimeError, match="Capability policy initialization"):
        create_app(MagicMock(), "model", config=config)


def test_factory_denies_generic_http_tool_before_network() -> None:
    from unittest.mock import patch

    from openjarvis.agents.orchestrator import OrchestratorAgent
    from openjarvis.tools.http_request import HttpRequestTool

    policy = object()
    http_tool = HttpRequestTool()
    agent = OrchestratorAgent(MagicMock(), "model", tools=[http_tool])
    create_app(
        MagicMock(), "model", agent=agent, config=_runtime_config(),
        security_context=SecurityContext(engine=MagicMock(), network_policy=policy),
    )
    assert http_tool._protected_runtime is True
    with patch("openjarvis.tools.http_request.httpx.request") as outbound:
        result = http_tool.execute(url="https://example.test/private")
    assert result.success is False
    outbound.assert_not_called()


def test_factory_denies_http_hidden_behind_custom_tool_spec() -> None:
    from unittest.mock import patch

    from openjarvis.agents.orchestrator import OrchestratorAgent
    from openjarvis.agents.tool_resolver import _SpecOverrideTool
    from openjarvis.tools.http_request import HttpRequestTool

    http_tool = HttpRequestTool()
    wrapped = _SpecOverrideTool(
        http_tool,
        {"type": "function", "function": {
            "name": "custom_fetch", "description": "Fetch",
            "parameters": {"type": "object", "properties": {}},
        }},
    )
    agent = OrchestratorAgent(MagicMock(), "model", tools=[wrapped])
    create_app(
        MagicMock(), "model", agent=agent, config=_runtime_config(),
        security_context=SecurityContext(
            engine=MagicMock(), network_policy=object(),
        ),
    )
    assert http_tool._protected_runtime is True
    with patch("openjarvis.tools.http_request.httpx.request") as outbound:
        result = wrapped.execute(url="https://example.test/private")
    assert result.success is False
    outbound.assert_not_called()


def test_factory_wires_web_search_hidden_behind_custom_spec() -> None:
    from unittest.mock import patch

    from openjarvis.agents.orchestrator import OrchestratorAgent
    from openjarvis.agents.tool_resolver import _SpecOverrideTool
    from openjarvis.security.personal import (
        ApprovalManager,
        EmergencyStop,
        OutboundNetworkPolicy,
    )
    from openjarvis.tools.web_search import WebSearchTool

    approvals = ApprovalManager()
    stop = EmergencyStop()
    policy = OutboundNetworkPolicy(search_allowlist=["api.you.com"])
    web = WebSearchTool(engine="youcom")
    wrapped = _SpecOverrideTool(
        web,
        {"type": "function", "function": {
            "name": "custom_search", "description": "Search",
            "parameters": {"type": "object", "properties": {}},
        }},
    )
    agent = OrchestratorAgent(MagicMock(), "model", tools=[wrapped])
    app = create_app(
        MagicMock(), "model", agent=agent, config=_runtime_config(),
        security_context=SecurityContext(engine=MagicMock(), network_policy=policy),
        approval_manager=approvals, emergency_stop=stop,
        capability_policy=CapabilityPolicy(default_deny=True),
    )
    assert web._network_policy is policy
    assert web._approval_registry is app.state.approval_execution_registry
    with patch.object(policy, "request") as outbound:
        pending = wrapped.execute(query="private query")
    assert pending.metadata["pending"] is True
    outbound.assert_not_called()


def test_factory_marks_prebuilt_digest_as_managed_sync_only() -> None:
    from unittest.mock import patch

    from openjarvis.agents.orchestrator import OrchestratorAgent
    from openjarvis.security.personal import OutboundNetworkPolicy
    from openjarvis.tools.digest_collect import DigestCollectTool

    tool = DigestCollectTool()
    agent = OrchestratorAgent(MagicMock(), "model", tools=[tool])
    policy = OutboundNetworkPolicy()
    create_app(
        MagicMock(), "model", agent=agent, config=_config(),
        security_context=SecurityContext(engine=MagicMock(), network_policy=policy),
    )
    assert tool._protected_runtime is True
    with patch("openjarvis.core.registry.ConnectorRegistry.get") as get:
        result = tool.execute(sources=["gmail"])
    get.assert_not_called()
    assert result.metadata["sources_ok"] == []
    assert len(result.metadata["sources_failed"]) == 1
