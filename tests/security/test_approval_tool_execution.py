"""Isolated execution tests for argument-bound approval consumption."""

from __future__ import annotations

import json
from pathlib import Path

from openjarvis.core.types import ToolCall, ToolResult
from openjarvis.security.audit import AuditLogger
from openjarvis.security.personal import (
    ApprovalExecutionRegistry,
    ApprovalManager,
    EmergencyStop,
)
from openjarvis.tools._stubs import BaseTool, ToolExecutor, ToolSpec


class _WorkspaceWriteTool(BaseTool):
    tool_id = "workspace_write_probe"

    @property
    def spec(self) -> ToolSpec:
        return ToolSpec(
            name=self.tool_id,
            description="Write only a harmless test file.",
            requires_confirmation=True,
        )

    def execute(self, *, path: str, content: str) -> ToolResult:
        Path(path).write_text(content, encoding="utf-8")
        return ToolResult(tool_name=self.tool_id, content="written")


def _call(arguments: dict[str, str]) -> ToolCall:
    return ToolCall("test-call", "workspace_write_probe", json.dumps(arguments))


def test_approved_tool_executes_once_in_isolated_workspace(tmp_path: Path) -> None:
    target = tmp_path / "approved.txt"
    arguments = {"path": str(target), "content": "safe test"}
    approvals = ApprovalManager()
    request = approvals.request(
        "workspace_write_probe", arguments, reason="test write", target=str(target)
    )
    approvals.decide(request.id, True)
    executor = ToolExecutor([_WorkspaceWriteTool()], approval_manager=approvals)

    result = executor.execute(_call({**arguments, "_approval_id": request.id}))
    assert result.success
    assert target.read_text(encoding="utf-8") == "safe test"

    replay = executor.execute(_call({**arguments, "_approval_id": request.id}))
    assert not replay.success
    assert "approval required" in replay.content.lower()


def test_denied_changed_and_emergency_stopped_work_do_not_write(tmp_path: Path) -> None:
    executor_stop = EmergencyStop()
    approvals = ApprovalManager()
    executor = ToolExecutor(
        [_WorkspaceWriteTool()],
        approval_manager=approvals,
        emergency_stop=executor_stop,
    )

    denied_target = tmp_path / "denied.txt"
    denied = {"path": str(denied_target), "content": "denied"}
    request = approvals.request(
        "workspace_write_probe", denied, reason="test write", target=str(denied_target)
    )
    approvals.cancel(request.id)
    assert not executor.execute(_call({**denied, "_approval_id": request.id})).success
    assert not denied_target.exists()

    changed_target = tmp_path / "changed.txt"
    original = {"path": str(changed_target), "content": "original"}
    request = approvals.request(
        "workspace_write_probe",
        original,
        reason="test write",
        target=str(changed_target),
    )
    approvals.decide(request.id, True)
    changed = {
        "path": str(changed_target),
        "content": "changed",
        "_approval_id": request.id,
    }
    assert not executor.execute(_call(changed)).success
    assert not changed_target.exists()

    stopped_target = tmp_path / "stopped.txt"
    stopped = {"path": str(stopped_target), "content": "stopped"}
    request = approvals.request(
        "workspace_write_probe",
        stopped,
        reason="test write",
        target=str(stopped_target),
    )
    approvals.decide(request.id, True)
    executor_stop.activate()
    assert not executor.execute(_call({**stopped, "_approval_id": request.id})).success
    assert not stopped_target.exists()


def test_formal_tool_request_is_queued_then_resumed_exactly_once(
    tmp_path: Path,
) -> None:
    """The approval route resumes only a server-held canonical ToolCall."""
    target = tmp_path / "approval-test.txt"
    arguments = {"path": str(target), "content": "OpenJarvis approval E2E success"}
    approvals = ApprovalManager()
    registry = ApprovalExecutionRegistry()
    executor: ToolExecutor

    def register(approval, call: ToolCall) -> None:
        registry.register(approval.id, executor, call)

    executor = ToolExecutor(
        [_WorkspaceWriteTool()],
        approval_manager=approvals,
        approval_requested_callback=register,
    )
    initial = executor.execute(_call(arguments))
    assert not initial.success
    assert initial.metadata["pending"] is True
    assert not target.exists()

    approval_id = initial.metadata["approval_id"]
    approvals.decide(approval_id, True)
    resumed = registry.execute(approval_id)
    assert resumed is not None and resumed.success
    assert target.read_text(encoding="utf-8") == arguments["content"]

    # The registry is one-shot even if a caller retains the old approval id.
    assert registry.execute(approval_id) is None
    replay = executor.execute(_call({**arguments, "_approval_id": approval_id}))
    assert not replay.success


def test_emergency_stop_blocks_queued_request_before_side_effect(
    tmp_path: Path,
) -> None:
    target = tmp_path / "stopped-pending.txt"
    approvals = ApprovalManager()
    stopped = EmergencyStop()
    registry = ApprovalExecutionRegistry()
    executor: ToolExecutor

    def register(approval, call: ToolCall) -> None:
        registry.register(approval.id, executor, call)

    executor = ToolExecutor(
        [_WorkspaceWriteTool()],
        approval_manager=approvals,
        approval_requested_callback=register,
        emergency_stop=stopped,
    )
    pending = executor.execute(_call({"path": str(target), "content": "blocked"}))
    approval_id = pending.metadata["approval_id"]
    approvals.decide(approval_id, True)
    stopped.activate()
    result = registry.execute(approval_id)
    assert result is not None and not result.success
    assert not target.exists()


def test_approval_lifecycle_audit_omits_tool_arguments(tmp_path: Path) -> None:
    arguments = {"path": str(tmp_path / "audit.txt"), "content": "private content"}
    approvals = ApprovalManager()
    registry = ApprovalExecutionRegistry()
    audit = AuditLogger(db_path=tmp_path / "audit.db")
    executor: ToolExecutor

    def register(approval, call: ToolCall) -> None:
        registry.register(approval.id, executor, call)

    executor = ToolExecutor(
        [_WorkspaceWriteTool()],
        approval_manager=approvals,
        approval_requested_callback=register,
        audit_logger=audit,
    )
    try:
        pending = executor.execute(_call(arguments))
        approval_id = pending.metadata["approval_id"]
        approvals.decide(approval_id, True)
        result = registry.execute(approval_id)
        assert result is not None and result.success
        audit_entries = audit.query()
        assert {entry.action_taken for entry in audit_entries} >= {
            "approval_requested",
            "approval_consumed",
        }
        assert "private content" not in "\n".join(
            entry.content_preview for entry in audit_entries
        )
    finally:
        audit.close()
