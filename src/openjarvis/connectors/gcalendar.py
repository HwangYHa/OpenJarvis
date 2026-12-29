"""Google Calendar connector — event sync via the Calendar REST API v3.

Uses OAuth 2.0 tokens stored locally (see :mod:`openjarvis.connectors.oauth`).
All network calls are isolated in module-level functions (``_gcal_api_*``)
to make them trivially mockable in tests.
"""

from __future__ import annotations

import hashlib
import json
import time
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any, Dict, Iterator, List, Optional
from urllib.parse import quote

import httpx

from openjarvis.connectors._stubs import BaseConnector, Document, SyncStatus
from openjarvis.connectors.google_auth import call_with_refresh, oauth_refresh_options
from openjarvis.connectors.oauth import (
    GOOGLE_ALL_SCOPES,
    build_google_auth_url,
    delete_tokens,
    load_tokens,
    resolve_google_credentials,
    save_tokens,
)
from openjarvis.core.config import DEFAULT_CONFIG_DIR
from openjarvis.core.registry import ConnectorRegistry
from openjarvis.security.personal import PolicyDenied
from openjarvis.tools._stubs import ToolSpec

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

_GCAL_API_BASE = "https://www.googleapis.com/calendar/v3"
_GCAL_SCOPE = "https://www.googleapis.com/auth/calendar.readonly"
_DEFAULT_CREDENTIALS_PATH = str(DEFAULT_CONFIG_DIR / "connectors" / "gcalendar.json")

# ---------------------------------------------------------------------------
# Module-level API functions (easy to patch in tests)
# ---------------------------------------------------------------------------


def _gcal_api_user_email(token: str) -> str:
    """Return the authenticated user's email via the Google userinfo endpoint."""
    try:
        resp = httpx.get(
            "https://www.googleapis.com/oauth2/v2/userinfo",
            headers={"Authorization": f"Bearer {token}"},
            timeout=10.0,
        )
        resp.raise_for_status()
        return resp.json().get("email", "")
    except Exception:
        return ""


def _gcal_api_event_get(
    token: str, calendar_id: str, event_id: str, *, network_policy: Any = None,
) -> Dict[str, Any]:
    """Fetch a single calendar event resource."""
    url = (
        f"{_GCAL_API_BASE}/calendars/{quote(calendar_id, safe='')}/events/"
        f"{quote(event_id, safe='')}"
    )
    headers = {"Authorization": f"Bearer {token}"}
    if network_policy is None:
        resp = httpx.get(url, headers=headers, timeout=30.0)
    else:
        resp = network_policy.request(
            "GET", url, capability="web:read", allow_external=True,
            configured_host="www.googleapis.com", audit_source="gcalendar.event",
            headers=headers, timeout=30.0,
        )
    resp.raise_for_status()
    return resp.json()


def _gcal_api_event_patch(
    token: str,
    calendar_id: str,
    event_id: str,
    body: Dict[str, Any],
    *,
    network_policy: Any = None,
    etag: str = "",
) -> Dict[str, Any]:
    """Patch a calendar event with a partial update body."""
    url = (
        f"{_GCAL_API_BASE}/calendars/{quote(calendar_id, safe='')}/events/"
        f"{quote(event_id, safe='')}"
    )
    headers = {"Authorization": f"Bearer {token}"}
    if etag:
        headers["If-Match"] = etag
    if network_policy is None:
        resp = httpx.patch(url, headers=headers, json=body, timeout=30.0)
    else:
        resp = network_policy.request(
            "PATCH", url, capability="web:write", allow_external=True,
            configured_host="www.googleapis.com", audit_source="gcalendar.event",
            headers=headers, json=body, timeout=30.0,
        )
    resp.raise_for_status()
    return resp.json()


def _gcal_api_calendars_list(
    token: str, *, network_policy: Any = None,
) -> Dict[str, Any]:
    """Call the Calendar ``calendarList.list`` endpoint.

    Parameters
    ----------
    token:
        OAuth access token.

    Returns
    -------
    dict
        Raw API response containing an ``items`` list of calendar resources.
    """
    url = f"{_GCAL_API_BASE}/users/me/calendarList"
    headers = {"Authorization": f"Bearer {token}"}
    if network_policy is None:
        resp = httpx.get(url, headers=headers, timeout=30.0)
    else:
        resp = network_policy.request(
            "GET", url, capability="web:read", allow_external=True,
            configured_host="www.googleapis.com", audit_source="gcalendar.read",
            headers=headers, timeout=30.0,
        )
    resp.raise_for_status()
    return resp.json()


def _gcal_api_events_list(
    token: str,
    calendar_id: str,
    *,
    page_token: Optional[str] = None,
    time_min: Optional[str] = None,
    network_policy: Any = None,
) -> Dict[str, Any]:
    """Call the Calendar ``events.list`` endpoint for a single calendar.

    Parameters
    ----------
    token:
        OAuth access token.
    calendar_id:
        Calendar identifier (e.g. ``"primary"``).
    page_token:
        Pagination token from a previous response's ``nextPageToken``.
    time_min:
        Lower bound (exclusive) for an event's end time (RFC3339 timestamp).
        When omitted the API returns all events.

    Returns
    -------
    dict
        Raw API response containing an ``items`` list and optional
        ``nextPageToken``.
    """
    params: Dict[str, Any] = {
        "singleEvents": "true",
        "orderBy": "startTime",
        "maxResults": 250,
    }
    if page_token:
        params["pageToken"] = page_token
    if time_min:
        params["timeMin"] = time_min

    url = f"{_GCAL_API_BASE}/calendars/{quote(calendar_id, safe='')}/events"
    headers = {"Authorization": f"Bearer {token}"}
    if network_policy is None:
        resp = httpx.get(url, headers=headers, params=params, timeout=30.0)
    else:
        resp = network_policy.request(
            "GET", url, capability="web:read", allow_external=True,
            configured_host="www.googleapis.com", audit_source="gcalendar.read",
            headers=headers, params=params, timeout=30.0,
        )
    resp.raise_for_status()
    return resp.json()


# ---------------------------------------------------------------------------
# Helper functions
# ---------------------------------------------------------------------------


def _format_event(event: Dict[str, Any]) -> str:
    """Return a human-readable text representation of a calendar event.

    Parameters
    ----------
    event:
        Raw event resource dict from the Calendar API.

    Returns
    -------
    str
        Multi-line formatted text suitable for indexing.
    """
    lines: List[str] = []

    summary = event.get("summary", "(No title)")
    lines.append(f"Title: {summary}")

    # When
    start = event.get("start", {})
    end = event.get("end", {})
    start_str = start.get("dateTime") or start.get("date", "")
    end_str = end.get("dateTime") or end.get("date", "")
    if start_str or end_str:
        lines.append(f"When: {start_str} – {end_str}")

    # Location
    location = event.get("location", "")
    if location:
        lines.append(f"Location: {location}")

    # Organizer
    organizer = event.get("organizer", {})
    organizer_name = organizer.get("displayName") or organizer.get("email", "")
    if organizer_name:
        lines.append(f"Organizer: {organizer_name}")

    # Attendees
    attendees: List[Dict[str, Any]] = event.get("attendees", [])
    if attendees:
        attendee_names = [a.get("displayName") or a.get("email", "") for a in attendees]
        lines.append(f"Attendees: {', '.join(attendee_names)}")

    # Description
    description = event.get("description", "")
    if description:
        lines.append(f"Description: {description}")

    return "\n".join(lines)


def _parse_event_timestamp(event: Dict[str, Any]) -> datetime:
    """Extract the start datetime from an event resource.

    Falls back to :func:`datetime.now` if the field is missing or unparseable.
    """
    start = event.get("start", {})
    date_time_str: str = start.get("dateTime", "")
    date_str: str = start.get("date", "")
    if not date_time_str and not date_str:
        return datetime.now()
    try:
        # RFC3339 — Python 3.11+ fromisoformat handles the trailing 'Z'.
        # For older versions we replace 'Z' with '+00:00'.
        normalized = (date_time_str or date_str).replace("Z", "+00:00")
        return datetime.fromisoformat(normalized)
    except (ValueError, TypeError):
        return datetime.now()


# ---------------------------------------------------------------------------
# GCalendarConnector
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class _ReadGrant:
    user_id: str
    credentials_hash: str
    expires_at: float


class _ApprovedCalendarSync:
    """Carry one approved account-bound read into the background worker."""

    def __init__(self, connector: GCalendarConnector, grant: _ReadGrant) -> None:
        self._connector = connector
        self._grant = grant

    def __getattr__(self, name: str) -> Any:
        return getattr(self._connector, name)

    def sync(self, *, since=None, cursor=None) -> Iterator[Document]:
        yield from self._connector._sync_core(self._grant, since=since, cursor=cursor)


@ConnectorRegistry.register("gcalendar")
class GCalendarConnector(BaseConnector):
    """Connector that syncs events from Google Calendar via the REST API v3.

    Authentication is handled through Google OAuth 2.0.  Tokens are stored
    locally in a JSON credentials file.

    Parameters
    ----------
    credentials_path:
        Path to the JSON file where OAuth tokens are stored.  Defaults to
        ``~/.openjarvis/connectors/gcalendar.json``.
    """

    connector_id = "gcalendar"
    display_name = "Google Calendar"
    auth_type = "oauth"

    def __init__(self, credentials_path: str = "") -> None:
        self._credentials_path = resolve_google_credentials(
            credentials_path or _DEFAULT_CREDENTIALS_PATH
        )
        self._items_synced: int = 0
        self._items_total: int = 0
        self._last_sync: Optional[datetime] = None
        self._last_cursor: Optional[str] = None

    # ------------------------------------------------------------------
    # BaseConnector interface
    # ------------------------------------------------------------------

    def is_connected(self) -> bool:
        """Return ``True`` if a credentials file with a valid access token exists."""
        tokens = load_tokens(self._credentials_path)
        if tokens is None:
            return False
        # Must have an actual access_token, not just a client_id
        return bool(tokens.get("access_token") or tokens.get("token"))

    def disconnect(self) -> None:
        """Delete the stored credentials file."""
        delete_tokens(self._credentials_path)

    def auth_url(self) -> str:
        """Return a Google OAuth consent URL requesting ``calendar.readonly`` scope."""
        tokens = load_tokens(self._credentials_path)
        client_id = ""
        if tokens:
            client_id = tokens.get("client_id", "")
        if not client_id:
            return "https://console.cloud.google.com/apis/credentials"
        return build_google_auth_url(
            client_id=client_id,
            scopes=GOOGLE_ALL_SCOPES,
        )

    def handle_callback(self, code: str) -> None:
        """Handle the OAuth callback.

        If *code* looks like a ``client_id:client_secret`` pair (containing
        ``.apps.googleusercontent.com``), persist the client credentials only.
        The browser consent + code→token exchange is owned by the in-process
        server flow (``/v1/connectors/{id}/oauth/start`` → ``/oauth/callback``),
        which writes the real ``access_token`` to every Google credential file.

        The previous daemon-thread browser flow (its own ``localhost:8789``
        callback server) failed silently in the bundled desktop context and is
        intentionally removed here (issue #512).

        Any other *code* is treated as a raw token / auth code.
        """
        code = code.strip()
        if ":" in code and ".apps.googleusercontent.com" in code:
            client_id, client_secret = code.split(":", 1)
            save_tokens(
                self._credentials_path,
                {
                    "client_id": client_id.strip(),
                    "client_secret": client_secret.strip(),
                },
            )
        else:
            # Raw token or auth code
            save_tokens(self._credentials_path, {"token": code})

    def _credentials_hash(self) -> str:
        tokens = load_tokens(self._credentials_path) or {}
        if not tokens.get("client_id") or not tokens.get("refresh_token"):
            raise PolicyDenied("Calendar account requires approved OAuth credentials")
        bound = json.dumps(
            [tokens["client_id"], tokens["refresh_token"]], separators=(",", ":"),
        )
        return hashlib.sha256(bound.encode()).hexdigest()

    def request_sync(self, manager: Any, registry: Any, start_sync: Any) -> str:
        """Publish a trusted read only after its continuation is registered."""
        if getattr(self, "_oauth_network_policy", None) is None:
            raise PolicyDenied("Protected Calendar sync has no network policy")
        identity = self._credentials_hash()
        action = "gcalendar_sync_manual"
        arguments = {"connector": self.connector_id, "credentials_hash": identity}

        def before_publish(approval):
            def resume(user_id: str):
                from openjarvis.core.types import ToolResult

                grant = _ReadGrant(user_id, identity, approval.expires_at)
                self._check_read_grant(grant)
                manager.consume(approval.id, action, arguments)
                status = start_sync(_ApprovedCalendarSync(self, grant))
                return ToolResult(
                    tool_name=action, content="Calendar sync queued",
                    success=status == "started",
                )

            registry.register_action(
                approval.id, resume, expires_at=approval.expires_at,
            )

        return manager.request(
            action, arguments, reason="Read Google Calendar events once.",
            target="https://www.googleapis.com/calendar/v3",
            before_publish=before_publish,
        ).id

    def _check_read_grant(self, grant: _ReadGrant) -> None:
        policy = getattr(self, "_oauth_network_policy", None)
        caps = getattr(self, "_oauth_capability_policy", None)
        stop = getattr(self, "_oauth_emergency_stop", None)
        if policy is None or caps is None or stop is None:
            raise PolicyDenied("Protected Calendar sync is unavailable")
        try:
            stop.check()
        except PolicyDenied:
            policy.record_decision(
                "gcalendar.read", "web:read", "denied", "emergency_stop",
            )
            raise
        if grant.expires_at <= time.monotonic():
            policy.record_decision(
                "gcalendar.read", "web:read", "denied", "approval_expired",
            )
            raise PolicyDenied("Calendar read approval expired")
        if grant.credentials_hash != self._credentials_hash():
            policy.record_decision(
                "gcalendar.read", "web:read", "denied", "account_changed",
            )
            raise PolicyDenied("Calendar account changed after approval")
        if not caps.check(grant.user_id, "web:read", "www.googleapis.com"):
            policy.record_decision(
                "gcalendar.read", "web:read", "denied", "capability_denied",
            )
            raise PolicyDenied("Calendar web read capability is required")

    def _check_event_grant(self, grant: _ReadGrant) -> None:
        self._check_read_grant(grant)
        caps = self._oauth_capability_policy
        if not caps.check(grant.user_id, "web:write", "www.googleapis.com"):
            self._oauth_network_policy.record_decision(
                "gcalendar.event", "web:write", "denied", "capability_denied",
            )
            raise PolicyDenied("Calendar web write capability is required")

    def request_event_response(
        self, manager: Any, registry: Any, *, decision: str,
        event_id: str, calendar_id: str = "primary",
    ) -> str:
        """Register one exact event change behind the trusted Desktop approval."""
        if getattr(self, "_oauth_network_policy", None) is None:
            raise PolicyDenied("Protected Calendar event update is unavailable")
        if not isinstance(decision, str) or decision not in {"accept", "decline"}:
            raise PolicyDenied("Unknown Calendar event decision")
        if not all(
            isinstance(value, str) and 0 < len(value) <= 512
            and not any(char in value for char in "\r\n\\")
            for value in (calendar_id, event_id)
        ):
            raise PolicyDenied("Invalid Calendar event identifier")

        identity = self._credentials_hash()
        action = f"gcalendar_event_{decision}"
        arguments = {
            "calendar_id": calendar_id, "event_id": event_id,
            "decision": decision, "credentials_hash": identity,
        }
        target = (
            f"{_GCAL_API_BASE}/calendars/{quote(calendar_id, safe='')}/events/"
            f"{quote(event_id, safe='')}"
        )

        def before_publish(approval):
            def resume(user_id: str):
                from openjarvis.core.types import ToolResult

                grant = _ReadGrant(user_id, identity, approval.expires_at)
                self._check_event_grant(grant)
                manager.consume(approval.id, action, arguments)

                def get_event(token, cal_id, evt_id):
                    self._check_event_grant(grant)
                    return _gcal_api_event_get(
                        token, cal_id, evt_id,
                        network_policy=self._oauth_network_policy,
                    )

                event = call_with_refresh(
                    get_event, self._credentials_path, calendar_id, event_id,
                    **oauth_refresh_options(self),
                )
                etag = event.get("etag", "")
                attendees = event.get("attendees")
                if (
                    not isinstance(etag, str) or not etag
                    or not isinstance(attendees, list)
                    or not all(isinstance(att, dict) for att in attendees)
                    or sum(att.get("self") is True for att in attendees) != 1
                ):
                    raise PolicyDenied("Calendar event has no verifiable self attendee")
                status = "accepted" if decision == "accept" else "declined"
                updated = [
                    {**att, "responseStatus": status} if att.get("self") is True
                    else att for att in attendees
                ]

                def patch_event(token, cal_id, evt_id):
                    self._check_event_grant(grant)
                    return _gcal_api_event_patch(
                        token, cal_id, evt_id, {"attendees": updated},
                        network_policy=self._oauth_network_policy, etag=etag,
                    )

                call_with_refresh(
                    patch_event, self._credentials_path, calendar_id, event_id,
                    **oauth_refresh_options(self),
                )
                return ToolResult(
                    tool_name=action, content="Calendar event response saved",
                    success=True,
                )

            registry.register_action(
                approval.id, resume, expires_at=approval.expires_at,
            )

        return manager.request(
            action, arguments, reason=f"{decision.title()} one calendar invitation.",
            target=target, before_publish=before_publish,
        ).id

    def sync(
        self,
        *,
        since: Optional[datetime] = None,
        cursor: Optional[str] = None,
    ) -> Iterator[Document]:
        """Yield :class:`Document` objects for Google Calendar events.

        Fetches all calendars from the calendarList endpoint, then paginates
        through each calendar's events.

        Parameters
        ----------
        since:
            Only return events starting after this datetime.  Defaults to
            24 hours ago when ``None``.
        cursor:
            ``nextPageToken`` from a previous sync to resume pagination.
        """
        yield from self._sync_core(None, since=since, cursor=cursor)

    def _sync_core(
        self, grant: _ReadGrant | None, *, since: Optional[datetime] = None,
        cursor: Optional[str] = None,
    ) -> Iterator[Document]:
        policy = getattr(self, "_oauth_network_policy", None)
        if policy is not None and grant is None:
            policy.record_decision(
                "gcalendar.read", "web:read", "denied", "approval_required",
            )
            raise PolicyDenied("Calendar sync requires trusted desktop approval")

        def list_calendars(token):
            if policy is None:
                return _gcal_api_calendars_list(token)
            self._check_read_grant(grant)
            return _gcal_api_calendars_list(token, network_policy=policy)

        def list_events(token, calendar_id, *, page_token=None, time_min=None):
            if policy is None:
                return _gcal_api_events_list(
                    token, calendar_id, page_token=page_token, time_min=time_min,
                )
            self._check_read_grant(grant)
            return _gcal_api_events_list(
                token, calendar_id, page_token=page_token, time_min=time_min,
                network_policy=policy,
            )

        tokens = load_tokens(self._credentials_path)
        if not tokens:
            return
        if not tokens.get("access_token") and not tokens.get("token"):
            return

        # Fetch list of calendars. call_with_refresh wraps the token read so
        # an expired access_token triggers a one-shot refresh + retry instead
        # of bubbling up a 401.
        calendars_resp = call_with_refresh(
            list_calendars, self._credentials_path,
            **oauth_refresh_options(self),
        )
        calendars: List[Dict[str, Any]] = calendars_resp.get("items", [])

        # Default to 24 hours ago so we don't dump the entire calendar history
        if since is None:
            since = datetime.now() - timedelta(days=1)
        time_min = since.strftime("%Y-%m-%dT%H:%M:%SZ")

        synced = 0

        for calendar in calendars:
            calendar_id: str = calendar.get("id", "")
            if not calendar_id:
                continue

            page_token: Optional[str] = cursor

            while True:
                try:
                    events_resp = call_with_refresh(
                        list_events,
                        self._credentials_path,
                        calendar_id,
                        page_token=page_token,
                        time_min=time_min,
                        **oauth_refresh_options(self),
                    )
                except httpx.HTTPStatusError:
                    break
                events: List[Dict[str, Any]] = events_resp.get("items", [])

                for event in events:
                    evt_id: str = event.get("id", "")
                    if not evt_id:
                        continue

                    summary: str = event.get("summary", "")
                    organizer: Dict[str, Any] = event.get("organizer", {})
                    organizer_email: str = organizer.get("email", "")
                    attendees: List[Dict[str, Any]] = event.get("attendees", [])
                    participant_emails: List[str] = [
                        a.get("email", "") for a in attendees if a.get("email")
                    ]
                    timestamp = _parse_event_timestamp(event)
                    html_link: Optional[str] = event.get("htmlLink")

                    content = _format_event(event)

                    # Find the self-attendee's response status
                    self_status = ""
                    for att in attendees:
                        if att.get("self"):
                            self_status = att.get("responseStatus", "")
                            break

                    doc = Document(
                        doc_id=f"gcalendar:{evt_id}",
                        source="gcalendar",
                        doc_type="event",
                        content=content,
                        title=summary,
                        author=organizer_email,
                        participants=participant_emails,
                        timestamp=timestamp,
                        url=html_link,
                        metadata={
                            "calendar_id": calendar_id,
                            "event_id": evt_id,
                            "response_status": self_status,
                        },
                    )
                    synced += 1
                    yield doc

                next_page: Optional[str] = events_resp.get("nextPageToken")
                if not next_page:
                    self._last_cursor = None
                    break
                page_token = next_page
                self._last_cursor = next_page

        self._items_synced = synced
        self._last_sync = datetime.now()

    def _get_token(self) -> str:
        tokens = load_tokens(self._credentials_path)
        if not tokens:
            raise RuntimeError("Google Calendar not authenticated")
        token = tokens.get("access_token", tokens.get("token", ""))
        if not token:
            raise RuntimeError("Google Calendar token missing")
        return token

    def accept_event(self, event_id: str, calendar_id: str = "primary") -> None:
        """Accept a calendar invite by setting responseStatus to 'accepted'."""
        self._deny_unapproved_write()
        token = self._get_token()
        user_email = _gcal_api_user_email(token)
        event = _gcal_api_event_get(token, calendar_id, event_id)
        attendees = event.get("attendees", [])
        updated = []
        found = False
        for att in attendees:
            if att.get("self") or (user_email and att.get("email") == user_email):
                att = {**att, "responseStatus": "accepted"}
                found = True
            updated.append(att)
        if not found and user_email:
            updated.append({"email": user_email, "responseStatus": "accepted"})
        _gcal_api_event_patch(token, calendar_id, event_id, {"attendees": updated})

    def decline_event(self, event_id: str, calendar_id: str = "primary") -> None:
        """Decline a calendar invite by setting responseStatus to 'declined'."""
        self._deny_unapproved_write()
        token = self._get_token()
        user_email = _gcal_api_user_email(token)
        event = _gcal_api_event_get(token, calendar_id, event_id)
        attendees = event.get("attendees", [])
        updated = []
        found = False
        for att in attendees:
            if att.get("self") or (user_email and att.get("email") == user_email):
                att = {**att, "responseStatus": "declined"}
                found = True
            updated.append(att)
        if not found and user_email:
            updated.append({"email": user_email, "responseStatus": "declined"})
        _gcal_api_event_patch(token, calendar_id, event_id, {"attendees": updated})

    def _deny_unapproved_write(self) -> None:
        policy = getattr(self, "_oauth_network_policy", None)
        if policy is not None:
            policy.record_decision(
                "gcalendar.write", "web:write", "denied", "approval_required",
            )
            raise PolicyDenied("Calendar event update requires a dedicated approval")

    def sync_status(self) -> SyncStatus:
        """Return sync progress from the most recent :meth:`sync` call."""
        return SyncStatus(
            state="idle",
            items_synced=self._items_synced,
            last_sync=self._last_sync,
            cursor=self._last_cursor,
        )

    # ------------------------------------------------------------------
    # MCP tools
    # ------------------------------------------------------------------

    def mcp_tools(self) -> List[ToolSpec]:
        """Expose three MCP tool specs for real-time Google Calendar queries."""
        return [
            ToolSpec(
                name="calendar_get_events_today",
                description=(
                    "Retrieve all Google Calendar events scheduled for today. "
                    "Returns a list of events with title, time, location, "
                    "and attendees."
                ),
                parameters={
                    "type": "object",
                    "properties": {
                        "calendar_id": {
                            "type": "string",
                            "description": (
                                "Calendar ID to query. Defaults to 'primary'."
                            ),
                            "default": "primary",
                        },
                    },
                    "required": [],
                },
                category="productivity",
            ),
            ToolSpec(
                name="calendar_search_events",
                description=(
                    "Search Google Calendar events by keyword. "
                    "Matches against event titles, descriptions, and locations."
                ),
                parameters={
                    "type": "object",
                    "properties": {
                        "query": {
                            "type": "string",
                            "description": "Search term to match against event fields",
                        },
                        "max_results": {
                            "type": "integer",
                            "description": "Maximum number of events to return",
                            "default": 20,
                        },
                        "calendar_id": {
                            "type": "string",
                            "description": (
                                "Calendar ID to search. Defaults to 'primary'."
                            ),
                            "default": "primary",
                        },
                    },
                    "required": ["query"],
                },
                category="productivity",
            ),
            ToolSpec(
                name="calendar_next_meeting",
                description=(
                    "Find the next upcoming meeting on the user's Google Calendar. "
                    "Returns title, start time, location, and attendees."
                ),
                parameters={
                    "type": "object",
                    "properties": {
                        "calendar_id": {
                            "type": "string",
                            "description": (
                                "Calendar ID to query. Defaults to 'primary'."
                            ),
                            "default": "primary",
                        },
                    },
                    "required": [],
                },
                category="productivity",
            ),
        ]
