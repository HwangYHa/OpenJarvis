"""Personal-JARVIS enforcement primitives.

This module deliberately provides *explicit* brokers instead of monkey-patching
``httpx`` or ``subprocess``.  A process-wide patch is bypassable and would also
silently change unrelated application/library traffic.  Callers must receive a
runtime from :func:`openjarvis.security.setup_security` and use its broker.
"""

from __future__ import annotations

import hashlib
import http.client
import ipaddress
import json
import logging
import secrets
import socket
import sqlite3
import threading
import time
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Iterable
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

logger = logging.getLogger(__name__)


class PolicyDenied(PermissionError):
    """Raised before a policy-disallowed side effect is attempted."""


class _OutboundDenied(PolicyDenied):
    def __init__(self, reason: str, message: str) -> None:
        super().__init__(message)
        self.reason = reason


def _canonical(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), default=str)


def _is_loopback(host: str) -> bool:
    if host.lower() == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


class OutboundNetworkPolicy:
    """Validate HTTP(S) destinations before every request and redirect hop."""

    def __init__(
        self,
        *,
        local_only: bool = True,
        ollama_endpoint: str = "http://127.0.0.1:11434",
        search_allowlist: Iterable[str] = (),
        request_timeout: float = 20.0,
        max_retries: int = 1,
        audit_logger: Any = None,
    ) -> None:
        parsed = urlsplit(ollama_endpoint)
        self.local_only = local_only
        self.ollama_host = (parsed.hostname or "127.0.0.1").lower()
        self.ollama_port = parsed.port or (443 if parsed.scheme == "https" else 80)
        self.search_allowlist = frozenset(host.lower() for host in search_allowlist)
        self.request_timeout = request_timeout
        self.max_retries = max_retries
        self._audit_logger = audit_logger

    @classmethod
    def from_config(
        cls, security: Any, *, audit_logger: Any = None
    ) -> OutboundNetworkPolicy:
        return cls(
            local_only=getattr(security, "local_only", True),
            search_allowlist=getattr(security, "network_allowlist", ()),
            request_timeout=getattr(security, "network_timeout_seconds", 20.0),
            max_retries=getattr(security, "network_max_retries", 1),
            audit_logger=audit_logger,
        )

    def record_decision(
        self, source: str, capability: str, decision: str, reason: str
    ) -> None:
        from openjarvis.security.types import SecurityEvent, SecurityEventType

        details = json.dumps(
            {"source": source, "capability": capability, "reason": reason},
            sort_keys=True,
        )
        if self._audit_logger is not None:
            try:
                self._audit_logger.log(
                    SecurityEvent(
                        event_type=SecurityEventType.OUTBOUND_NETWORK_DECISION,
                        timestamp=time.time(),
                        content_preview=details,
                        action_taken=decision,
                    )
                )
                return
            except (OSError, sqlite3.Error):
                logger.warning("Could not persist an outbound network decision")
        logger.info("Outbound network decision %s %s", decision, details)

    def validate(
        self,
        url: str,
        *,
        capability: str,
        allow_external: bool = False,
        configured_host: str | None = None,
        audit_source: str = "",
    ) -> tuple[str, ...]:
        """Check policy and return addresses a pinned external transport may use."""
        try:
            addresses = self._validate(url, capability, allow_external, configured_host)
        except _OutboundDenied as exc:
            if audit_source:
                self.record_decision(audit_source, capability, "denied", exc.reason)
            raise
        if audit_source:
            self.record_decision(audit_source, capability, "allowed", "policy_allowed")
        return addresses

    def _validate(
        self,
        url: str,
        capability: str,
        allow_external: bool,
        configured_host: str | None,
    ) -> tuple[str, ...]:
        try:
            parsed = urlsplit(url)
            if parsed.scheme not in {"http", "https"} or not parsed.hostname:
                raise ValueError
            if any(char in url for char in "\r\n\t\\"):
                raise ValueError
            host = parsed.hostname.encode("idna").decode("ascii").lower()
            port = parsed.port or (443 if parsed.scheme == "https" else 80)
        except ValueError as exc:
            raise _OutboundDenied(
                "invalid_url", "Only valid absolute HTTP(S) URLs are permitted"
            ) from exc
        if parsed.username is not None or parsed.password is not None:
            raise _OutboundDenied(
                "url_credentials", "URLs containing credentials are not permitted"
            )
        if capability == "local:inference":
            if (
                host != self.ollama_host
                or port != self.ollama_port
                or not _is_loopback(host)
            ):
                raise _OutboundDenied(
                    "local_endpoint_required",
                    "Local inference is restricted to the configured "
                    "loopback Ollama endpoint"
                )
            return ()
        if capability not in {
            "internet:search",
            "web:read",
            "web:write",
            "external:api",
            "mcp:connect",
            "connector:oauth",
        }:
            raise _OutboundDenied("unknown_capability", "Unknown outbound capability")
        if self.local_only and capability == "external:api":
            raise _OutboundDenied(
                "local_only",
                "External API/inference is disabled by Local-Only policy"
            )
        if not allow_external:
            raise _OutboundDenied(
                "explicit_approval_required",
                f"External network requires explicit approval for {capability}"
            )
        allowlist = self.search_allowlist
        if not allowlist and configured_host is not None:
            allowlist = frozenset({configured_host})
        if not allowlist or host not in allowlist:
            raise _OutboundDenied("host_not_allowlisted", "Host is not allowlisted")
        return self._resolve_public_addresses(host, port)

    @staticmethod
    def _resolve_public_addresses(host: str, port: int) -> tuple[str, ...]:
        from openjarvis.security.ssrf import is_blocked_host, is_private_ip

        if is_blocked_host(host.rstrip(".")):
            raise _OutboundDenied("blocked_host", "Destination host is blocked")
        try:
            records = socket.getaddrinfo(
                host, port, socket.AF_UNSPEC, socket.SOCK_STREAM,
            )
        except socket.gaierror as exc:
            raise _OutboundDenied("dns_failure", "DNS resolution failed") from exc
        addresses: dict[str, None] = {}
        for row in records:
            try:
                ip = ipaddress.ip_address(row[4][0].split("%", 1)[0])
            except ValueError as exc:
                raise _OutboundDenied(
                    "invalid_ip", "DNS returned an invalid IP"
                ) from exc
            if not ip.is_global or is_private_ip(str(ip)):
                raise _OutboundDenied(
                    "non_public_ip", "Non-public destination is not allowed"
                )
            addresses[str(ip)] = None
        if not addresses:
            raise _OutboundDenied("dns_empty", "DNS returned no addresses")
        return tuple(addresses)

    def request(
        self,
        method: str,
        url: str,
        *,
        capability: str,
        allow_external: bool = False,
        configured_host: str | None = None,
        audit_source: str = "",
        **kwargs: Any,
    ) -> Any:
        """Connect to a policy-verified IP without proxy or a second DNS lookup.

        OAuth token endpoints should never redirect credentials. A redirect is
        rejected before its destination can receive headers or form fields.
        """
        import httpx

        params = kwargs.pop("params", None)
        if params:
            parsed_url = urlsplit(url)
            query = parse_qsl(parsed_url.query, keep_blank_values=True)
            query.extend(params.items() if isinstance(params, dict) else params)
            url = urlunsplit(parsed_url._replace(query=urlencode(query, doseq=True)))
        addresses = self.validate(
            url,
            capability=capability,
            allow_external=allow_external,
            configured_host=configured_host,
            audit_source=audit_source,
        )
        if not addresses:
            raise PolicyDenied(
                "Pinned outbound transport requires a public destination"
            )
        timeout = kwargs.pop("timeout", self.request_timeout)
        data = kwargs.pop("data", None)
        json_body = kwargs.pop("json", None)
        headers = dict(kwargs.pop("headers", {}) or {})
        if kwargs:
            raise TypeError(
                f"Unsupported outbound request options: {', '.join(kwargs)}"
            )
        if data is not None and json_body is not None:
            raise TypeError("data and json cannot be combined")
        if json_body is not None:
            body = json.dumps(json_body, separators=(",", ":")).encode("utf-8")
            headers.setdefault("Content-Type", "application/json")
        elif data is not None:
            body = urlencode(data).encode("utf-8") if isinstance(data, dict) else data
            headers.setdefault("Content-Type", "application/x-www-form-urlencoded")
        else:
            body = None
        parsed = urlsplit(url)
        host = parsed.hostname or ""
        port = parsed.port or (443 if parsed.scheme == "https" else 80)
        target = parsed.path or "/"
        if parsed.query:
            target += "?" + parsed.query
        request = httpx.Request(method, url)
        last_error: OSError | None = None
        for address in addresses:
            connection_cls = (
                _PinnedHTTPSConnection if parsed.scheme == "https"
                else _PinnedHTTPConnection
            )
            connection = connection_cls(host, port, pinned_ip=address, timeout=timeout)
            try:
                connection.request(method, target, body=body, headers=headers)
                response = connection.getresponse()
                content = response.read(10 * 1024 * 1024 + 1)
                if len(content) > 10 * 1024 * 1024:
                    raise PolicyDenied("Outbound response exceeded size limit")
                if response.status in {301, 302, 303, 307, 308}:
                    if audit_source:
                        self.record_decision(
                            audit_source, capability, "denied", "redirect_not_approved"
                        )
                    raise PolicyDenied("Outbound redirect is not approved")
                return httpx.Response(
                    response.status, headers=response.getheaders(),
                    content=content, request=request,
                )
            except PolicyDenied:
                raise
            except (OSError, http.client.HTTPException) as exc:
                last_error = exc
            finally:
                connection.close()
        raise httpx.RequestError(
            "Verified outbound connection failed", request=request
        ) from last_error


class _PinnedConnectionMixin:
    def __init__(self, host: str, port: int, *, pinned_ip: str, **kwargs: Any) -> None:
        self._pinned_ip = pinned_ip
        super().__init__(host, port, **kwargs)
        self._create_connection = self._create_pinned_connection

    def _create_pinned_connection(self, address, timeout, source_address):
        return socket.create_connection(
            (self._pinned_ip, address[1]), timeout, source_address
        )


class _PinnedHTTPConnection(_PinnedConnectionMixin, http.client.HTTPConnection):
    pass


class _PinnedHTTPSConnection(_PinnedConnectionMixin, http.client.HTTPSConnection):
    pass


@dataclass(frozen=True, slots=True)
class ApprovalRequest:
    id: str
    action: str
    reason: str
    target: str
    arguments_hash: str
    expires_at: float


class ApprovalManager:
    """One-shot approval bound to action and canonicalized arguments."""

    def __init__(self, *, ttl_seconds: float = 300.0) -> None:
        self.ttl_seconds = ttl_seconds
        self._pending: dict[str, ApprovalRequest] = {}
        self._approved: dict[str, ApprovalRequest] = {}
        self._lock = threading.Lock()

    def request(
        self,
        action: str,
        arguments: Any,
        *,
        reason: str,
        target: str = "",
        before_publish: Callable[[ApprovalRequest], None] | None = None,
    ) -> ApprovalRequest:
        token = uuid.uuid4().hex
        request = ApprovalRequest(
            token,
            action,
            reason,
            target,
            hashlib.sha256(_canonical(arguments).encode()).hexdigest(),
            time.monotonic() + self.ttl_seconds,
        )
        with self._lock:
            if request.expires_at <= time.monotonic():
                raise PolicyDenied("Approval request expired before registration")
            # Install the server continuation before the approval can be listed
            # or decided. The callback must not re-enter this manager.
            if before_publish is not None:
                before_publish(request)
            self._pending[token] = request
        return request

    def decide(self, request_id: str, approved: bool) -> None:
        with self._lock:
            request = self._pending.get(request_id)
            if request is None or request.expires_at <= time.monotonic():
                self._pending.pop(request_id, None)
                raise PolicyDenied("Approval request is expired or unknown")
            self._pending.pop(request_id)
            if approved:
                self._approved[request_id] = request

    def pending(self) -> list[ApprovalRequest]:
        """Return non-expired requests without exposing executable arguments."""
        now = time.monotonic()
        with self._lock:
            expired = [
                key
                for key, item in self._pending.items()
                if item.expires_at <= now
            ]
            for key in expired:
                self._pending.pop(key, None)
            return list(self._pending.values())

    def is_pending(self, request_id: str) -> bool:
        """Return whether *request_id* is still a live, listable request.

        This is the authority used by both the trusted approval-list route and
        the tool registration boundary.  It avoids reporting a pending action
        to chat when the request has already expired or belongs to another
        manager instance.
        """
        now = time.monotonic()
        with self._lock:
            request = self._pending.get(request_id)
            if request is None:
                return False
            if request.expires_at <= now:
                self._pending.pop(request_id, None)
                return False
            return True

    def cancel(self, request_id: str) -> None:
        """Invalidate a pending or approved request; cancellation is terminal."""
        with self._lock:
            self._pending.pop(request_id, None)
            self._approved.pop(request_id, None)

    def revoke_all(self) -> None:
        with self._lock:
            self._pending.clear()
            self._approved.clear()

    def consume(self, request_id: str, action: str, arguments: Any) -> None:
        digest = hashlib.sha256(_canonical(arguments).encode()).hexdigest()
        with self._lock:
            request = self._approved.get(request_id)
            if request is None or request.expires_at <= time.monotonic():
                self._approved.pop(request_id, None)
                raise PolicyDenied("Action has not received valid user approval")
            if request.action != action or request.arguments_hash != digest:
                self._approved.pop(request_id, None)
                raise PolicyDenied("Action arguments changed after approval")
            self._approved.pop(request_id)


@dataclass(slots=True)
class _PendingApprovalExecution:
    """Server-owned continuation with arguments fixed before publication."""

    resume: Callable[[str], Any]
    expires_at: float
    running: bool = False


class ApprovalExecutionRegistry:
    """Resume one immutable, server-registered operation after approval.

    This is intentionally not an HTTP tool-execution API.  A ToolExecutor
    registers the continuation only after parsing and enforcing its normal
    policy gates.  Approval routes can then consume that exact continuation;
    they cannot select a tool or provide replacement arguments.
    """

    def __init__(self) -> None:
        self._pending: dict[str, _PendingApprovalExecution] = {}
        self._lock = threading.Lock()

    def register(
        self,
        request_id: str,
        executor: Any,
        tool_call: Any,
        *,
        expires_at: float = float("inf"),
    ) -> None:
        from openjarvis.core.types import ToolCall

        call_id, name, arguments = tool_call.id, tool_call.name, tool_call.arguments

        def resume(_user_id: str) -> Any:
            return executor.execute(
                ToolCall(id=call_id, name=name, arguments=arguments),
                approval_id=request_id,
            )

        self.register_action(request_id, resume, expires_at=expires_at)

    def register_action(
        self, request_id: str, resume: Callable[[str], Any], *, expires_at: float,
    ) -> None:
        """Register a trusted continuation that receives the verified approver."""
        with self._lock:
            if request_id in self._pending:
                raise PolicyDenied("Approval continuation is already registered")
            self._pending[request_id] = _PendingApprovalExecution(resume, expires_at)

    def prune_expired(self) -> None:
        now = time.monotonic()
        with self._lock:
            for request_id, call in list(self._pending.items()):
                if call.expires_at <= now and not call.running:
                    self._pending.pop(request_id)

    def discard(self, request_id: str) -> None:
        with self._lock:
            self._pending.pop(request_id, None)

    def discard_all(self) -> None:
        with self._lock:
            self._pending.clear()

    def contains(self, request_id: str) -> bool:
        """Return whether an unconsumed continuation is registered."""
        with self._lock:
            return request_id in self._pending

    def execute(self, request_id: str, *, user_id: str = "") -> Any | None:
        """Consume and run a continuation at most once.

        The ToolExecutor performs a second emergency-stop/capability check and
        consumes the argument-bound approval before the tool side effect.
        """
        with self._lock:
            pending = self._pending.get(request_id)
            if pending is None:
                return None
            if pending.running:
                raise PolicyDenied("Approval continuation is already executing")
            pending.running = True
        try:
            return pending.resume(user_id)
        finally:
            with self._lock:
                self._pending.pop(request_id, None)


@dataclass(frozen=True, slots=True)
class TrustedUISession:
    """Opaque, server-side tracked desktop approval session."""

    id: str
    user_id: str
    token: str
    csrf_token: str
    expires_at: float


class TrustedUISessionDenied(PolicyDenied):
    def __init__(self, code: str) -> None:
        self.code = code
        super().__init__(
            "Trusted approval session expired"
            if code == "approval_session_expired"
            else "Trusted approval session verification failed"
        )


class TrustedUISessionManager:
    """Issue short-lived approval sessions only to an in-process desktop bridge.

    There is deliberately no HTTP issuance endpoint: a browser header, Origin,
    or loopback source alone cannot establish a human approval identity.
    """

    def __init__(self, *, ttl_seconds: float = 900.0) -> None:
        self.ttl_seconds = ttl_seconds
        self._sessions: dict[str, TrustedUISession] = {}
        self._lock = threading.Lock()

    def issue_for_desktop(self, user_id: str) -> TrustedUISession:
        if not user_id or not user_id.strip():
            raise PolicyDenied("A non-empty desktop user identity is required")
        session = TrustedUISession(
            id=uuid.uuid4().hex,
            user_id=user_id,
            token=secrets.token_urlsafe(32),
            csrf_token=secrets.token_urlsafe(24),
            expires_at=time.monotonic() + self.ttl_seconds,
        )
        with self._lock:
            self._sessions[session.id] = session
        return session

    def revoke(self, session_id: str) -> None:
        with self._lock:
            self._sessions.pop(session_id, None)

    def authorize(self, *, session_id: str, token: str, csrf_token: str) -> str:
        with self._lock:
            session = self._sessions.get(session_id)
            if session is None or not (
                token.isascii()
                and csrf_token.isascii()
                and secrets.compare_digest(session.token, token)
                and secrets.compare_digest(session.csrf_token, csrf_token)
            ):
                raise TrustedUISessionDenied("approval_session_invalid")
            if session.expires_at <= time.monotonic():
                self._sessions.pop(session_id, None)
                raise TrustedUISessionDenied("approval_session_expired")
            return session.user_id


class FileAccessPolicy:
    """Resolve file paths under explicitly allowed roots, fail closed."""

    def __init__(self, roots: Iterable[str | Path]) -> None:
        self.roots = tuple(Path(root).resolve(strict=False) for root in roots)

    def validate(self, value: str | Path) -> Path:
        raw = str(value)
        if raw.startswith("\\\\") or raw.startswith("//"):
            raise PolicyDenied("UNC paths are not permitted")
        name = Path(raw).name
        if ":" in name:  # NTFS alternate data streams (drive colon is not a name)
            raise PolicyDenied("NTFS alternate data streams are not permitted")
        from openjarvis.security.file_policy import is_sensitive_file

        candidate = Path(raw).expanduser().resolve(strict=False)
        if is_sensitive_file(candidate):
            raise PolicyDenied("Sensitive files are not available to agents")
        if not self.roots or not any(
            candidate == root or candidate.is_relative_to(root) for root in self.roots
        ):
            raise PolicyDenied("Path is outside the approved workspace")
        return candidate


class EmergencyStop:
    """Cooperative kill switch for future tool/agent subprocess registries."""

    def __init__(self) -> None:
        self._stopped = threading.Event()
        self._processes: set[Any] = set()
        self._lock = threading.Lock()
        self._stop_callbacks: list[Callable[[], None]] = []

    def on_stop(self, callback: Callable[[], None]) -> None:
        with self._lock:
            self._stop_callbacks.append(callback)
            if self._stopped.is_set():
                callback()

    def check(self) -> None:
        if self._stopped.is_set():
            raise PolicyDenied("Emergency stop is active; new tool work is blocked")

    def activate(self) -> None:
        with self._lock:
            self._stopped.set()
            for callback in self._stop_callbacks:
                callback()
            processes = list(self._processes)
        for process in processes:
            try:
                process.terminate()
            except Exception:
                pass

    def clear(self) -> None:
        with self._lock:
            self._stopped.clear()

    def register_process(self, process: Any) -> None:
        self.check()
        with self._lock:
            self._processes.add(process)

    def unregister_process(self, process: Any) -> None:
        with self._lock:
            self._processes.discard(process)
