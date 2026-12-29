"""One-shot Desktop approval boundary for fixed-host OAuth connector reads."""

from __future__ import annotations

import hashlib
import hmac
import time
from dataclasses import dataclass
from typing import Any, Iterator

from openjarvis.security.personal import PolicyDenied


@dataclass(frozen=True)
class _ReadGrant:
    user_id: str
    credentials_hash: str
    expires_at: float


class _ApprovedSync:
    """Carry the approval identity into one background sync."""

    def __init__(self, connector: ApprovedOAuthRead, grant: _ReadGrant) -> None:
        self._connector = connector
        self._grant = grant
        self._used = False

    def __getattr__(self, name: str) -> Any:
        return getattr(self._connector, name)

    def sync(self, *, since=None, cursor=None) -> Iterator[Any]:
        if self._used:
            raise PolicyDenied("Connector read approval already used")
        self._used = True
        yield from self._connector._sync_core(self._grant, since=since, cursor=cursor)


class ApprovedOAuthRead:
    """Common authorization checks; connector parsing remains provider-specific."""

    connector_id: str
    read_host: str

    def _reject_legacy_oauth_exchange(self) -> None:
        """A protected instance exchanges codes through the state-bound REST flow."""
        policy = getattr(self, "_oauth_network_policy", None)
        if policy is not None:
            policy.record_decision(
                "oauth.exchange", "connector:oauth", "denied",
                "trusted_callback_required",
            )
            raise PolicyDenied("Use the approved OAuth callback flow")

    def _credentials_hash(self) -> str:
        tokens = self._load_tokens()
        token = tokens.get("access_token")
        if not isinstance(token, str) or not token.strip():
            raise PolicyDenied("Connector access token is unavailable")
        return hashlib.sha256(token.encode()).hexdigest()

    def _check_read_grant(self, grant: _ReadGrant) -> None:
        policy = getattr(self, "_oauth_network_policy", None)
        caps = getattr(self, "_oauth_capability_policy", None)
        stop = getattr(self, "_oauth_emergency_stop", None)
        if policy is None or caps is None or stop is None:
            raise PolicyDenied("Protected connector sync is unavailable")
        source = f"{self.connector_id}.read"
        try:
            stop.check()
        except PolicyDenied:
            policy.record_decision(source, "web:read", "denied", "emergency_stop")
            raise
        if grant.expires_at <= time.monotonic():
            policy.record_decision(source, "web:read", "denied", "approval_expired")
            raise PolicyDenied("Connector read approval expired")
        if not hmac.compare_digest(grant.credentials_hash, self._credentials_hash()):
            policy.record_decision(source, "web:read", "denied", "account_changed")
            raise PolicyDenied("Connector account changed after approval")
        if not caps.check(grant.user_id, "web:read", self.read_host):
            policy.record_decision(source, "web:read", "denied", "capability_denied")
            raise PolicyDenied("Connector web read capability is required")

    def _require_read_grant(self, grant: _ReadGrant | None) -> Any:
        policy = getattr(self, "_oauth_network_policy", None)
        if policy is None:
            return None
        if grant is None:
            policy.record_decision(
                f"{self.connector_id}.read", "web:read", "denied", "approval_required"
            )
            raise PolicyDenied("Connector sync requires trusted desktop approval")
        self._check_read_grant(grant)
        return policy

    def request_sync(self, manager: Any, registry: Any, start_sync: Any) -> str:
        if getattr(self, "_oauth_network_policy", None) is None:
            raise PolicyDenied("Protected connector sync has no network policy")
        identity = self._credentials_hash()
        action = f"{self.connector_id}_sync_manual"
        arguments = {"connector": self.connector_id, "credentials_hash": identity}

        def before_publish(approval: Any) -> None:
            grant_expiry = approval.expires_at

            def resume(user_id: str) -> Any:
                from openjarvis.core.types import ToolResult

                grant = _ReadGrant(user_id, identity, grant_expiry)
                self._check_read_grant(grant)
                manager.consume(approval.id, action, arguments)
                status = start_sync(_ApprovedSync(self, grant))
                return ToolResult(
                    tool_name=action,
                    content="Connector sync queued",
                    success=status == "started",
                )

            registry.register_action(
                approval.id, resume, expires_at=grant_expiry,
            )

        return manager.request(
            action, arguments,
            reason=f"Read {self.connector_id} account once.",
            target=f"https://{self.read_host}",
            before_publish=before_publish,
        ).id
