from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import MagicMock

from fastapi.testclient import TestClient

from openjarvis.core.config import JarvisConfig
from openjarvis.core.types import ToolCall, ToolResult
from openjarvis.security import personal
from openjarvis.server.app import create_app


def _app():
    engine = MagicMock()
    engine.engine_id = "ollama"
    engine.is_cloud = False
    engine.health.return_value = True
    engine.list_models.return_value = ["qwen3.5:9b"]
    cfg = JarvisConfig()
    cfg.security.local_only = False
    return create_app(engine, "qwen3.5:9b", config=cfg)


def _headers(app):
    session = app.state.approval_ui_sessions.issue_for_desktop("test-user")
    return {
        "x-approval-session": session.id,
        "x-approval-token": session.token,
        "x-approval-csrf": session.csrf_token,
    }


def test_approval_route_exposes_metadata_and_binds_consumption() -> None:
    app = _app()
    manager = app.state.approval_manager
    action = manager.request(
        "shell_exec", {"argv": ["cmd", "/c", "dir"]}, reason="test"
    )
    client = TestClient(app)
    listed = client.get("/v1/security/approvals", headers=_headers(app))
    assert listed.status_code == 200
    assert listed.json()["actions"][0]["id"] == action.id
    assert "argv" not in str(listed.json())
    assert client.post(
        f"/v1/security/approvals/{action.id}/approve", headers=_headers(app)
    ).status_code == 200
    manager.consume(action.id, "shell_exec", {"argv": ["cmd", "/c", "dir"]})


def test_cancelled_approval_cannot_be_consumed() -> None:
    app = _app()
    manager = app.state.approval_manager
    action = manager.request("file_write", {"path": "x"}, reason="test")
    client = TestClient(app)
    assert client.post(
        f"/v1/security/approvals/{action.id}/deny", headers=_headers(app)
    ).status_code == 200
    try:
        manager.consume(action.id, "file_write", {"path": "x"})
    except PermissionError:
        pass
    else:
        raise AssertionError("cancelled approval must fail closed")


def test_mutation_fails_closed_without_trusted_ui_session() -> None:
    app = _app()
    action = app.state.approval_manager.request(
        "file_write", {"path": "x"}, reason="test"
    )
    response = TestClient(app).post(
        f"/v1/security/approvals/{action.id}/approve"
    )
    assert response.status_code == 403


def test_forged_session_is_denied() -> None:
    app = _app()
    action = app.state.approval_manager.request(
        "file_write", {"path": "x"}, reason="test"
    )
    response = TestClient(app).post(
        f"/v1/security/approvals/{action.id}/approve",
        headers={"x-approval-session": "forged", "x-approval-token": "x"},
    )
    assert response.status_code == 403


def test_expired_session_reports_403_to_the_authenticated_holder(monkeypatch) -> None:
    now = 100.0
    monkeypatch.setattr(personal, "time", SimpleNamespace(monotonic=lambda: now))
    app = _app()
    app.state.approval_ui_sessions.ttl_seconds = 2
    headers = _headers(app)
    path = "/v1/security/approvals"
    client = TestClient(app)
    assert client.get(path, headers=headers).status_code == 200

    now += 2
    wrong_csrf = dict(headers, **{"x-approval-csrf": "incorrect"})
    assert client.get(path, headers=wrong_csrf).json()["detail"]["code"] == (
        "approval_session_invalid"
    )
    expired = client.get(path, headers=headers)
    assert expired.status_code == 403
    assert expired.json()["detail"]["code"] == "approval_session_expired"
    assert all(value not in expired.text for value in headers.values())
    assert client.post(f"{path}/{'a' * 32}/approve", headers=headers).status_code == 403


def test_approved_route_resumes_only_registered_server_continuation() -> None:
    app = _app()
    manager = app.state.approval_manager
    action = manager.request("file_write", {"path": "safe.txt"}, reason="test")
    executor = MagicMock()
    executor.execute.return_value = ToolResult(
        tool_name="file_write", content="written", success=True
    )
    app.state.approval_execution_registry.register(
        action.id,
        executor,
        ToolCall("server-tool-call", "file_write", '{"path":"safe.txt"}'),
    )

    response = TestClient(app).post(
        f"/v1/security/approvals/{action.id}/approve", headers=_headers(app)
    )
    assert response.status_code == 200
    assert response.json() == {
        "status": "completed",
        "id": action.id,
        "tool": "file_write",
    }
    executor.execute.assert_called_once()
