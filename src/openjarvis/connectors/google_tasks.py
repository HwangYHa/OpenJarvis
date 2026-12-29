"""Google Tasks connector — tasks due today, overdue, and recently completed.

Uses OAuth2 tokens via the shared Google OAuth helper module.
"""

from __future__ import annotations

import hashlib
import json
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterator, Optional
from urllib.parse import quote

import httpx

from openjarvis.connectors._stubs import BaseConnector, Document, SyncStatus
from openjarvis.connectors.google_auth import call_with_refresh, oauth_refresh_options
from openjarvis.connectors.oauth import load_tokens, resolve_google_credentials
from openjarvis.core.config import DEFAULT_CONFIG_DIR
from openjarvis.core.registry import ConnectorRegistry
from openjarvis.security.personal import PolicyDenied

_TASKS_API_BASE = "https://tasks.googleapis.com/tasks/v1"
_DEFAULT_CREDENTIALS_PATH = str(DEFAULT_CONFIG_DIR / "connectors" / "google_tasks.json")


def _tasks_api_get(
    token: str, endpoint: str, params: Optional[Dict[str, str]] = None,
    *, network_policy: Any = None,
) -> Dict[str, Any]:
    """Call a Google Tasks API v1 endpoint."""
    url = f"{_TASKS_API_BASE}/{endpoint}"
    if network_policy is None:
        resp = httpx.get(
            url, headers={"Authorization": f"Bearer {token}"},
            params=params or {}, timeout=30.0,
        )
    else:
        resp = network_policy.request(
            "GET", url, capability="web:read", allow_external=True,
            configured_host="tasks.googleapis.com", audit_source="google_tasks.read",
            headers={"Authorization": f"Bearer {token}"},
            params=params or {}, timeout=30.0,
        )
    resp.raise_for_status()
    return resp.json()


@dataclass(frozen=True)
class _ReadGrant:
    user_id: str
    credentials_hash: str
    expires_at: float


class _ApprovedTasksSync:
    """Bind one approved Tasks read to the background worker."""

    def __init__(self, connector: GoogleTasksConnector, grant: _ReadGrant) -> None:
        self._connector = connector
        self._grant = grant

    def __getattr__(self, name: str) -> Any:
        return getattr(self._connector, name)

    def sync(self, *, since=None, cursor=None) -> Iterator[Document]:
        yield from self._connector._sync_core(self._grant, since=since, cursor=cursor)


@ConnectorRegistry.register("google_tasks")
class GoogleTasksConnector(BaseConnector):
    """Sync tasks from Google Tasks."""

    connector_id = "google_tasks"
    display_name = "Google Tasks"
    auth_type = "oauth"

    def __init__(self, *, credentials_path: str = "") -> None:
        self._credentials_path = Path(
            resolve_google_credentials(credentials_path or _DEFAULT_CREDENTIALS_PATH)
        )
        self._status = SyncStatus()

    def _get_access_token(self) -> str:
        tokens = load_tokens(str(self._credentials_path))
        return tokens.get("access_token") or tokens.get("token", "")

    def is_connected(self) -> bool:
        """Return ``True`` if the credentials file has a real access token.

        File existence alone is not enough — the shared ``google.json``
        may contain only client_id/client_secret without OAuth tokens.
        """
        tokens = load_tokens(str(self._credentials_path))
        if tokens is None:
            return False
        return bool(tokens.get("access_token") or tokens.get("token"))

    def disconnect(self) -> None:
        if self._credentials_path.exists():
            self._credentials_path.unlink()

    def _credentials_hash(self) -> str:
        tokens = load_tokens(str(self._credentials_path)) or {}
        if not tokens.get("client_id") or not tokens.get("refresh_token"):
            raise PolicyDenied("Tasks account requires approved OAuth credentials")
        bound = json.dumps(
            [tokens["client_id"], tokens["refresh_token"]], separators=(",", ":"),
        )
        return hashlib.sha256(bound.encode()).hexdigest()

    def request_sync(self, manager: Any, registry: Any, start_sync: Any) -> str:
        """Register a server-side continuation before listing the approval."""
        if getattr(self, "_oauth_network_policy", None) is None:
            raise PolicyDenied("Protected Tasks sync has no network policy")
        identity = self._credentials_hash()
        action = "tasks_sync_manual"
        arguments = {"connector": self.connector_id, "credentials_hash": identity}

        def before_publish(approval):
            def resume(user_id: str):
                from openjarvis.core.types import ToolResult

                self._check_read_grant(
                    _ReadGrant(user_id, identity, approval.expires_at)
                )
                manager.consume(approval.id, action, arguments)
                grant = _ReadGrant(user_id, identity, approval.expires_at)
                status = start_sync(_ApprovedTasksSync(self, grant))
                return ToolResult(
                    tool_name=action, content="Tasks sync queued",
                    success=status == "started",
                )

            registry.register_action(
                approval.id, resume, expires_at=approval.expires_at,
            )

        return manager.request(
            action, arguments, reason="Read Google Tasks once.",
            target="https://tasks.googleapis.com",
            before_publish=before_publish,
        ).id

    def _check_read_grant(self, grant: _ReadGrant) -> None:
        policy = getattr(self, "_oauth_network_policy", None)
        caps = getattr(self, "_oauth_capability_policy", None)
        stop = getattr(self, "_oauth_emergency_stop", None)
        if policy is None or caps is None or stop is None:
            raise PolicyDenied("Protected Tasks sync is unavailable")
        try:
            stop.check()
        except PolicyDenied:
            policy.record_decision(
                "google_tasks.read", "web:read", "denied", "emergency_stop",
            )
            raise
        if grant.expires_at <= time.monotonic():
            policy.record_decision(
                "google_tasks.read", "web:read", "denied", "approval_expired",
            )
            raise PolicyDenied("Tasks read approval expired")
        if grant.credentials_hash != self._credentials_hash():
            policy.record_decision(
                "google_tasks.read", "web:read", "denied", "account_changed",
            )
            raise PolicyDenied("Tasks account changed after approval")
        if not caps.check(grant.user_id, "web:read", "tasks.googleapis.com"):
            policy.record_decision(
                "google_tasks.read", "web:read", "denied", "capability_denied",
            )
            raise PolicyDenied("Tasks web read capability is required")

    def sync(
        self, *, since: Optional[datetime] = None, cursor: Optional[str] = None
    ) -> Iterator[Document]:
        yield from self._sync_core(None, since=since, cursor=cursor)

    def _sync_core(
        self, grant: _ReadGrant | None, *, since: Optional[datetime] = None,
        cursor: Optional[str] = None,
    ) -> Iterator[Document]:
        policy = getattr(self, "_oauth_network_policy", None)
        if policy is not None and grant is None:
            policy.record_decision(
                "google_tasks.read", "web:read", "denied", "approval_required",
            )
            raise PolicyDenied("Tasks sync requires trusted desktop approval")

        def fetch(token, endpoint, params=None):
            if policy is None:
                return _tasks_api_get(token, endpoint, params=params)
            self._check_read_grant(grant)
            return _tasks_api_get(
                token, endpoint, params=params, network_policy=policy,
            )

        # call_with_refresh handles the access-token read + one-shot 401 retry.
        task_lists = call_with_refresh(
            fetch, str(self._credentials_path), "users/@me/lists",
            **oauth_refresh_options(self),
        )

        for tl in task_lists.get("items", []):
            tl_id = tl["id"]
            tl_title = tl.get("title", "My Tasks")

            # Get tasks from this list, updated since cutoff
            params: Dict[str, str] = {
                "showCompleted": "true",
                "showHidden": "false",
            }
            if since:
                cutoff = since
                if cutoff.tzinfo is not None:
                    cutoff = cutoff.astimezone(timezone.utc).replace(tzinfo=None)
                params["updatedMin"] = cutoff.isoformat() + "Z"

            tasks = call_with_refresh(
                fetch,
                str(self._credentials_path),
                f"lists/{quote(str(tl_id), safe='')}/tasks",
                params=params,
                **oauth_refresh_options(self),
            )

            for task in tasks.get("items", []):
                due = task.get("due", "")
                status = task.get("status", "needsAction")

                ts = (
                    datetime.fromisoformat(
                        task.get("updated", "").replace("Z", "+00:00")
                    )
                    if task.get("updated")
                    else datetime.now()
                )

                yield Document(
                    doc_id=f"gtasks-{task['id']}",
                    source="google_tasks",
                    doc_type="task",
                    content=task.get("notes", ""),
                    title=task.get("title", "Untitled Task"),
                    timestamp=ts,
                    url=task.get("selfLink", ""),
                    metadata={
                        "task_list": tl_title,
                        "status": status,
                        "due": due,
                        "completed": task.get("completed", ""),
                    },
                )

        self._status.state = "idle"
        self._status.last_sync = datetime.now()

    def sync_status(self) -> SyncStatus:
        return self._status
