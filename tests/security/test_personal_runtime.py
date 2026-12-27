"""Focused tests for the Phase 2.1 personal security runtime."""

from __future__ import annotations

import socket
from pathlib import Path

import pytest

from openjarvis.security.personal import (
    ApprovalManager,
    EmergencyStop,
    FileAccessPolicy,
    OutboundNetworkPolicy,
    PolicyDenied,
)


def test_local_inference_is_loopback_ollama_only() -> None:
    policy = OutboundNetworkPolicy()
    policy.validate("http://127.0.0.1:11434/api/chat", capability="local:inference")
    with pytest.raises(PolicyDenied):
        policy.validate(
            "https://integrate.api.nvidia.com/v1/chat", capability="local:inference"
        )


def test_external_requires_explicit_capability_approval(monkeypatch) -> None:
    monkeypatch.setattr(
        socket,
        "getaddrinfo",
        lambda *_args, **_kwargs: [(None, None, None, None, ("8.8.8.8", 0))],
    )
    policy = OutboundNetworkPolicy(search_allowlist=["docs.example"])
    with pytest.raises(PolicyDenied, match="explicit approval"):
        policy.validate("https://docs.example/a", capability="web:read")
    policy.validate(
        "https://docs.example/a", capability="web:read", allow_external=True
    )
    with pytest.raises(PolicyDenied, match="allowlisted"):
        policy.validate(
            "https://elsewhere.example/a", capability="web:read", allow_external=True
        )


def test_ssrf_private_dns_and_external_ai_are_blocked(monkeypatch) -> None:
    monkeypatch.setattr(
        socket,
        "getaddrinfo",
        lambda *_args, **_kwargs: [(None, None, None, None, ("10.0.0.8", 0))],
    )
    policy = OutboundNetworkPolicy(search_allowlist=["public.example"])
    with pytest.raises(PolicyDenied, match="Non-public"):
        policy.validate(
            "https://public.example/redirect",
            capability="web:read",
            allow_external=True,
        )
    with pytest.raises(PolicyDenied, match="External API"):
        policy.validate(
            "https://api.openai.com/v1", capability="external:api", allow_external=True
        )


def test_approval_is_one_shot_and_argument_bound() -> None:
    approvals = ApprovalManager(ttl_seconds=10)
    req = approvals.request(
        "shell_exec", {"command": ["cmd", "/c", "dir"]}, reason="test"
    )
    approvals.decide(req.id, True)
    with pytest.raises(PolicyDenied, match="changed"):
        approvals.consume(req.id, "shell_exec", {"command": ["cmd", "/c", "del"]})
    # A changed request cannot be replayed, so make a fresh approval.
    req = approvals.request(
        "shell_exec", {"command": ["cmd", "/c", "dir"]}, reason="test"
    )
    approvals.decide(req.id, True)
    approvals.consume(req.id, "shell_exec", {"command": ["cmd", "/c", "dir"]})
    with pytest.raises(PolicyDenied):
        approvals.consume(req.id, "shell_exec", {"command": ["cmd", "/c", "dir"]})


def test_file_policy_rejects_escape_sensitive_and_ads(tmp_path: Path) -> None:
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    policy = FileAccessPolicy([workspace])
    assert policy.validate(workspace / "note.txt") == (workspace / "note.txt").resolve()
    for bad in (
        tmp_path / "outside.txt",
        workspace / ".env",
        workspace / "note.txt:secret",
    ):
        with pytest.raises(PolicyDenied):
            policy.validate(bad)


def test_emergency_stop_blocks_new_work() -> None:
    stop = EmergencyStop()
    stop.activate()
    with pytest.raises(PolicyDenied):
        stop.check()
    stop.clear()
    stop.check()
