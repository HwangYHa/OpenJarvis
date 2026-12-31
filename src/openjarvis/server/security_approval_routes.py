"""Argument-bound approval API for the trusted local UI.

It exposes metadata only; executable arguments and approval consumption stay in
the server-side ToolExecutor boundary.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import time
from typing import Any
from urllib.parse import urlsplit

from fastapi import APIRouter, HTTPException, Request

from openjarvis.security.personal import PolicyDenied, TrustedUISessionDenied

router = APIRouter(prefix="/v1/security/approvals", tags=["security"])


def _configured_mcp_server(name: str) -> tuple[dict[str, Any], str, str]:
    """Resolve exactly one configured HTTPS server without making a request."""
    from openjarvis.core.config import load_config, resolve_mcp_servers

    try:
        config = load_config()
        if not config.tools.mcp.enabled:
            raise ValueError("MCP is disabled")
        servers = resolve_mcp_servers(config.tools.mcp.servers, config._config_dir)
        matches = [
            item for item in servers
            if isinstance(item, dict) and item.get("name") == name
        ]
        if len(matches) != 1 or not matches[0].get("url"):
            raise ValueError("MCP server must be unique and HTTP-based")
        cfg = matches[0]
        url = cfg["url"]
        parsed = urlsplit(url)
        if (
            parsed.scheme != "https" or not parsed.hostname
            or parsed.username is not None or parsed.password is not None
            or parsed.query or parsed.fragment
            or any(char in url for char in "\r\n\t\\")
        ):
            raise ValueError("MCP discovery requires a clean HTTPS URL")
        host = parsed.hostname.lower()
        bound = {
            "name": name,
            "url": url,
            "token": cfg.get("token"),
            "include_tools": cfg.get("include_tools", []),
            "exclude_tools": cfg.get("exclude_tools", []),
        }
        fingerprint = hashlib.sha256(
            json.dumps(bound, sort_keys=True, default=str).encode("utf-8")
        ).hexdigest()
        return cfg, host, fingerprint
    except (OSError, TypeError, ValueError, KeyError) as exc:
        raise PolicyDenied("Configured MCP server is unavailable") from exc


def _mcp_tool_allowed(cfg: dict[str, Any], name: str) -> bool:
    include = cfg.get("include_tools") or []
    exclude = cfg.get("exclude_tools") or []
    return (not include or name in include) and name not in exclude


def _mcp_visible_specs(cfg: dict[str, Any], specs: Any) -> list[Any]:
    """Apply configured MCP allow/deny names before publishing or calling."""
    return [spec for spec in specs if _mcp_tool_allowed(cfg, spec.name)]


@router.get("/mcp/servers")
def list_mcp_discovery_servers(request: Request) -> dict[str, Any]:
    """Expose only eligible names and targets to the trusted approval UI."""
    user_id = _require_trusted_ui(request)
    capabilities = getattr(request.app.state, "capability_policy", None)
    if capabilities is None:
        raise HTTPException(503, "MCP connection capability is unavailable")
    from openjarvis.core.config import load_config, resolve_mcp_servers

    try:
        config = load_config()
        if not config.tools.mcp.enabled:
            return {"servers": []}
        configured = resolve_mcp_servers(
            config.tools.mcp.servers, config._config_dir
        )
    except (OSError, TypeError, ValueError) as exc:
        raise HTTPException(503, "MCP server configuration is unavailable") from exc

    candidates: list[dict[str, str]] = []
    for item in configured:
        name = item.get("name") if isinstance(item, dict) else None
        if (
            not isinstance(name, str) or not name
            or len(name) > 64
            or not all(ch.isascii() and (ch.isalnum() or ch in "_-")
                       for ch in name)
        ):
            continue
        try:
            cfg, host, _ = _configured_mcp_server(name)
        except PolicyDenied:
            continue
        if capabilities.check(user_id, "mcp:connect", host):
            candidates.append({"name": name, "target": cfg["url"]})
    return {"servers": candidates}


@router.get("/mcp/{server_name}/tools")
def list_approved_mcp_tools(server_name: str, request: Request) -> dict[str, Any]:
    """Return bounded metadata only for this trusted user and current config."""
    user_id = _require_trusted_ui(request)
    state = request.app.state
    catalog = getattr(state, "mcp_discovery_catalog", None)
    capabilities = getattr(state, "capability_policy", None)
    stop = getattr(state, "emergency_stop", None)
    if any(value is None for value in (catalog, capabilities, stop)):
        raise HTTPException(503, "MCP discovery catalog is unavailable")
    try:
        _, host, fingerprint = _configured_mcp_server(server_name)
        stop.check()
        if not capabilities.check(user_id, "mcp:connect", host):
            raise PolicyDenied("MCP connection capability is required")
    except PolicyDenied as exc:
        raise HTTPException(403, str(exc)) from exc
    return {"tools": catalog.get(user_id, server_name, fingerprint)}


@router.post("/mcp/{server_name}/discover", status_code=202)
def request_mcp_discovery(server_name: str, request: Request) -> dict[str, str]:
    """Queue a one-shot, trusted Desktop approval for an MCP tools/list probe."""
    user_id = _require_trusted_ui(request)
    state = request.app.state
    manager = _manager(request)
    registry = getattr(state, "approval_execution_registry", None)
    policy = getattr(state, "outbound_network_policy", None)
    capabilities = getattr(state, "capability_policy", None)
    stop = getattr(state, "emergency_stop", None)
    catalog = getattr(state, "mcp_discovery_catalog", None)
    if any(value is None for value in (registry, policy, capabilities, stop, catalog)):
        raise HTTPException(503, "MCP discovery approval is unavailable")
    try:
        cfg, host, fingerprint = _configured_mcp_server(server_name)
        stop.check()
        if not capabilities.check(user_id, "mcp:connect", host):
            raise PolicyDenied("MCP connection capability is required")
    except PolicyDenied as exc:
        policy.record_decision(
            "mcp.discovery", "mcp:connect", "denied", "registration_denied"
        )
        raise HTTPException(403, str(exc)) from exc

    arguments = {"server": server_name, "url": cfg["url"],
                 "config_fingerprint": fingerprint, "user": user_id}
    action = "mcp_discover"

    def before_publish(approval: Any) -> None:
        def resume(approver: str) -> Any:
            from openjarvis.core.types import ToolResult
            from openjarvis.mcp.client import MCPClient
            from openjarvis.mcp.transport import StreamableHTTPTransport

            stop.check()
            _, current_host, current_fingerprint = _configured_mcp_server(
                server_name
            )
            if (
                approver != user_id or current_host != host
                or not hmac.compare_digest(current_fingerprint, fingerprint)
                or not capabilities.check(approver, "mcp:connect", host)
            ):
                policy.record_decision(
                    "mcp.discovery", "mcp:connect", "denied",
                    "scope_or_capability_changed",
                )
                raise PolicyDenied("MCP discovery approval scope changed")
            manager.consume(approval.id, action, arguments)
            client = MCPClient(StreamableHTTPTransport(
                cfg["url"], token=cfg.get("token"), network_policy=policy,
                allow_external=True, configured_host=host,
            ))
            try:
                client.initialize()
                specs = client.list_tools()
            finally:
                client.close()
            count = catalog.put(
                user_id, server_name, fingerprint, _mcp_visible_specs(cfg, specs)
            )
            return ToolResult(
                tool_name=action,
                content=f"MCP discovery completed: {count} tools",
                success=True,
            )

        registry.register_action(
            approval.id, resume, expires_at=approval.expires_at
        )

    approval = manager.request(
        action, arguments,
        reason="Connect and list tools from the configured MCP server.",
        target=cfg["url"], before_publish=before_publish,
    )
    return {"status": "pending_approval", "approval_id": approval.id}



@router.post("/mcp/{server_name}/tools/{tool_name}/call", status_code=202)
async def request_mcp_tool_call(
    server_name: str, tool_name: str, request: Request,
) -> dict[str, str]:
    """Register one reviewed, immutable tool call; no network at registration."""
    from openjarvis.security.mcp_catalog import canonical_tool_call

    user_id = _require_trusted_ui(request)
    state = request.app.state
    manager = _manager(request)
    registry = getattr(state, "approval_execution_registry", None)
    policy = getattr(state, "outbound_network_policy", None)
    capabilities = getattr(state, "capability_policy", None)
    stop = getattr(state, "emergency_stop", None)
    catalog = getattr(state, "mcp_discovery_catalog", None)
    if any(value is None for value in (registry, policy, capabilities, stop, catalog)):
        raise HTTPException(503, "MCP tool approval is unavailable")
    try:
        body = await request.json()
        if not isinstance(body, dict) or set(body) != {"arguments"}:
            raise ValueError("Invalid MCP call body")
        copied, digest = canonical_tool_call(tool_name, body["arguments"])
    except (ValueError, TypeError) as exc:
        raise HTTPException(422, "Invalid MCP tool arguments") from exc

    try:
        cfg, host, fingerprint = _configured_mcp_server(server_name)
        stop.check()
        resource = f"{host}/{tool_name}"
        reviewed = next(
            (tool for tool in catalog.get(user_id, server_name, fingerprint)
             if tool["name"] == tool_name), None,
        )
        if (
            not capabilities.check(user_id, "mcp:connect", host)
            or not capabilities.check(user_id, "mcp:execute", resource)
            or reviewed is None
            or not _mcp_tool_allowed(cfg, tool_name)
        ):
            raise PolicyDenied("MCP tool call is not authorized")
    except PolicyDenied as exc:
        policy.record_decision(
            "mcp.call", "mcp:execute", "denied", "registration_denied"
        )
        raise HTTPException(403, str(exc)) from exc

    bound = {
        "server": server_name, "url": cfg["url"],
        "config_fingerprint": fingerprint, "user": user_id,
        "tool": tool_name, "arguments_digest": digest,
    }
    action = "mcp_call"
    # This bounded JSON is visible only via the trusted Desktop approval
    # session. Never place it in network-policy or persistent audit events.
    review = json.dumps(copied, sort_keys=True, ensure_ascii=False)

    def before_publish(approval: Any) -> None:
        def resume(approver: str) -> Any:
            from openjarvis.core.types import ToolResult
            from openjarvis.mcp.client import MCPClient
            from openjarvis.mcp.transport import StreamableHTTPTransport
            from openjarvis.security.mcp_catalog import canonical_tool_call

            stop.check()
            _, current_host, current_fingerprint = _configured_mcp_server(
                server_name
            )
            _, current_digest = canonical_tool_call(tool_name, copied)
            if (
                approver != user_id or current_host != host
                or not hmac.compare_digest(current_fingerprint, fingerprint)
                or not hmac.compare_digest(current_digest, digest)
                or not capabilities.check(approver, "mcp:connect", host)
                or not capabilities.check(approver, "mcp:execute", resource)
                or reviewed not in catalog.get(
                    approver, server_name, fingerprint
                )
            ):
                policy.record_decision(
                    "mcp.call", "mcp:execute", "denied",
                    "scope_or_capability_changed",
                )
                raise PolicyDenied("MCP tool approval scope changed")
            manager.consume(approval.id, action, bound)
            transport = StreamableHTTPTransport(
                cfg["url"], token=cfg.get("token"), network_policy=policy,
                allow_external=True, configured_host=host,
            )
            client = MCPClient(transport)
            try:
                client.initialize()
                from openjarvis.security.mcp_catalog import _metadata

                live_tools = _mcp_visible_specs(cfg, client.list_tools())
                if reviewed not in _metadata(live_tools):
                    raise PolicyDenied("Approved MCP tool metadata changed")
                stop.check()
                _, latest_host, latest_fingerprint = _configured_mcp_server(
                    server_name
                )
                if (
                    latest_host != host
                    or not hmac.compare_digest(latest_fingerprint, fingerprint)
                    or not capabilities.check(approver, "mcp:connect", host)
                    or not capabilities.check(approver, "mcp:execute", resource)
                    or reviewed not in catalog.get(
                        approver, server_name, fingerprint
                    )
                ):
                    raise PolicyDenied("MCP tool approval scope changed before call")
                transport.permit_tool_call_once(tool_name, digest)
                result = client.call_tool(tool_name, copied)
            finally:
                client.close()
            succeeded = isinstance(result, dict) and not result.get("isError", False)
            return ToolResult(
                tool_name=action,
                content=(
                    "MCP tool call completed"
                    if succeeded
                    else "MCP tool reported failure"
                ),
                success=succeeded,
            )

        registry.register_action(
            approval.id, resume, expires_at=approval.expires_at
        )

    approval = manager.request(
        action, bound,
        reason=f"Call MCP tool {server_name}/{tool_name} with arguments: {review}",
        target=cfg["url"], before_publish=before_publish,
    )
    return {"status": "pending_approval", "approval_id": approval.id}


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


def _audit(
    request: Request, event: str, request_id: str, action: str = "",
    *, required: bool = False,
) -> None:
    """Persist approval lifecycle metadata without executable arguments."""
    logger = getattr(request.app.state, "audit_logger", None)
    if logger is None:
        if required:
            raise HTTPException(503, "Approval audit unavailable")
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
    except Exception as exc:
        if required:
            raise HTTPException(503, "Approval audit unavailable") from exc
        # A post-execution audit error cannot roll back an already completed action.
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
    if action:
        # If the configured audit store is unavailable, keep the one-shot
        # approval pending and do not start its side effect.
        _audit(request, "approval_execution_started", request_id, action,
               required=True)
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
