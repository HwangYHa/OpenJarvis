"""Argument-bound approval API for the trusted local UI.

It exposes metadata only; executable arguments and approval consumption stay in
the server-side ToolExecutor boundary.
"""

from __future__ import annotations

import time
from typing import Any

from fastapi import APIRouter, HTTPException, Request

from openjarvis.security.personal import TrustedUISessionDenied

router = APIRouter(prefix="/v1/security/approvals", tags=["security"])


def _manager(request: Request) -> Any:
    manager = getattr(request.app.state, "approval_manager", None)
    if manager is None:
        raise HTTPException(status_code=503, detail="Approval manager unavailable")
    return manager


def _require_trusted_ui(request: Request) -> str:
    """Require a desktop/session authenticator for approval mutations.

    Loopback alone is not user identity: another local process could otherwise
    approve arbitrary work.  The current web API therefore fails closed until
    the desktop UI injects a verified session callback.
    """
    sessions = getattr(request.app.state, "approval_ui_sessions", None)
    if sessions is None:
        raise HTTPException(
            status_code=503,
            detail="Trusted approval UI session is unavailable",
        )
    try:
        return sessions.authorize(
            session_id=request.headers.get("x-approval-session", ""),
            token=request.headers.get("x-approval-token", ""),
            csrf_token=request.headers.get("x-approval-csrf", ""),
        )
    except TrustedUISessionDenied as exc:
        raise HTTPException(
            status_code=403,
            detail={"code": exc.code, "message": str(exc)},
        ) from exc
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc


def _item(item: Any) -> dict[str, Any]:
    return {
        "id": item.id,
        "action": item.action,
        "reason": item.reason,
        "target": item.target,
        "arguments_hash": item.arguments_hash,
        "expires_in_seconds": max(0, int(item.expires_at - time.monotonic())),
    }


def _audit(request: Request, event: str, request_id: str, action: str = "") -> None:
    """Persist approval lifecycle metadata without executable arguments."""
    logger = getattr(request.app.state, "audit_logger", None)
    if logger is None:
        return
    try:
        from openjarvis.security.types import SecurityEvent, SecurityEventType

        logger.log(
            SecurityEvent(
                event_type=SecurityEventType.TOOL_EXECUTED,
                timestamp=time.time(),
                content_preview=(
                    "reason=rss_user_decision"
                    if action.startswith("rss_")
                    else f"approval_id={request_id}; action={action}"
                ),
                action_taken=event,
            )
        )
    except Exception:
        # Audit failures must not turn an approved operation into an
        # unaudited fail-open: the execution path remains policy-gated.
        return


@router.get("")
async def pending(request: Request) -> dict[str, Any]:
    """List only pending approval metadata for the local UI."""
    _require_trusted_ui(request)
    items = [_item(item) for item in _manager(request).pending()]
    registry = getattr(request.app.state, "approval_execution_registry", None)
    if registry is not None:
        registry.prune_expired()
    return {"actions": items, "count": len(items)}


@router.post("/{request_id}/approve")
async def approve(request_id: str, request: Request) -> dict[str, Any]:
    user_id = _require_trusted_ui(request)
    action = next(
        (item.action for item in _manager(request).pending() if item.id == request_id),
        "",
    )
    try:
        _manager(request).decide(request_id, True)
    except PermissionError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    registry = getattr(request.app.state, "approval_execution_registry", None)
    if registry is None:
        _audit(request, "approval_approved", request_id, action)
        return {"status": "approved", "id": request_id}
    try:
        result = registry.execute(request_id, user_id=user_id)
    except PermissionError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    if result is None:
        _audit(request, "approval_approved", request_id, action)
        return {"status": "approved", "id": request_id}
    if result.tool_name == "rss_sync_manual" and result.success:
        _audit(request, "rss_sync_queued", request_id, action)
        return {"status": "approved", "id": request_id, "tool": result.tool_name}
    _audit(
        request,
        "tool_completed" if result.success else "tool_failed",
        request_id,
        result.tool_name,
    )
    # Do not return raw ToolResult metadata: it can include path details or
    # tool output that must stay within the normal chat/result channel.
    return {
        "status": "completed" if result.success else "failed",
        "id": request_id,
        "tool": result.tool_name,
    }


@router.post("/{request_id}/deny")
async def deny(request_id: str, request: Request) -> dict[str, str]:
    _require_trusted_ui(request)
    action = next(
        (item.action for item in _manager(request).pending() if item.id == request_id),
        "",
    )
    _manager(request).cancel(request_id)
    registry = getattr(request.app.state, "approval_execution_registry", None)
    if registry is not None:
        registry.discard(request_id)
    _audit(request, "approval_denied", request_id, action)
    return {"status": "denied", "id": request_id}


@router.post("/{request_id}/cancel")
async def cancel(request_id: str, request: Request) -> dict[str, str]:
    _require_trusted_ui(request)
    action = next(
        (item.action for item in _manager(request).pending() if item.id == request_id),
        "",
    )
    _manager(request).cancel(request_id)
    registry = getattr(request.app.state, "approval_execution_registry", None)
    if registry is not None:
        registry.discard(request_id)
    _audit(request, "approval_cancelled", request_id, action)
    return {"status": "cancelled", "id": request_id}
