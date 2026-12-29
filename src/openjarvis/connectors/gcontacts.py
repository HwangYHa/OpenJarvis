"""Google Contacts connector — bulk contact sync via the People REST API v1.

Uses OAuth 2.0 tokens stored locally (see :mod:`openjarvis.connectors.oauth`).
All network calls are isolated in module-level functions (``_gcontacts_api_*``)
to make them trivially mockable in tests.
"""

from __future__ import annotations

import hashlib
import json
import time
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Dict, Iterator, List, Optional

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

_GCONTACTS_API_BASE = "https://people.googleapis.com/v1"
_GCONTACTS_SCOPE = "https://www.googleapis.com/auth/contacts.readonly"
_DEFAULT_CREDENTIALS_PATH = str(DEFAULT_CONFIG_DIR / "connectors" / "gcontacts.json")

# ---------------------------------------------------------------------------
# Module-level API functions (easy to patch in tests)
# ---------------------------------------------------------------------------


def _gcontacts_api_list(
    token: str,
    *,
    page_token: Optional[str] = None,
    network_policy: Any = None,
) -> Dict[str, Any]:
    """Call the People API ``people/me/connections`` endpoint.

    Parameters
    ----------
    token:
        OAuth access token.
    page_token:
        Pagination token from a previous response's ``nextPageToken``.

    Returns
    -------
    dict
        Raw API response containing a ``connections`` list and optional
        ``nextPageToken``.
    """
    params: Dict[str, Any] = {
        "personFields": "names,emailAddresses,phoneNumbers,organizations",
        "pageSize": 100,
    }
    if page_token:
        params["pageToken"] = page_token

    url = f"{_GCONTACTS_API_BASE}/people/me/connections"
    headers = {"Authorization": f"Bearer {token}"}
    if network_policy is None:
        resp = httpx.get(url, headers=headers, params=params, timeout=30.0)
    else:
        resp = network_policy.request(
            "GET", url, capability="web:read", allow_external=True,
            configured_host="people.googleapis.com", audit_source="gcontacts.read",
            headers=headers, params=params, timeout=30.0,
        )
    resp.raise_for_status()
    return resp.json()


# ---------------------------------------------------------------------------
# Helper functions
# ---------------------------------------------------------------------------


def _format_contact(person: Dict[str, Any]) -> str:
    """Return a human-readable text representation of a contact.

    Parameters
    ----------
    person:
        Raw person resource dict from the People API.

    Returns
    -------
    str
        Multi-line formatted text suitable for indexing.
    """
    lines: List[str] = []

    # Name
    names: List[Dict[str, Any]] = person.get("names", [])
    display_name = names[0].get("displayName", "") if names else ""
    if display_name:
        lines.append(f"Name: {display_name}")

    # Email addresses
    email_addresses: List[Dict[str, Any]] = person.get("emailAddresses", [])
    for email_entry in email_addresses:
        value = email_entry.get("value", "")
        if value:
            lines.append(f"Email: {value}")

    # Phone numbers
    phone_numbers: List[Dict[str, Any]] = person.get("phoneNumbers", [])
    for phone_entry in phone_numbers:
        value = phone_entry.get("value", "")
        if value:
            lines.append(f"Phone: {value}")

    # Organizations
    organizations: List[Dict[str, Any]] = person.get("organizations", [])
    for org_entry in organizations:
        org_name = org_entry.get("name", "")
        title = org_entry.get("title", "")
        if org_name:
            lines.append(f"Organization: {org_name}")
        if title:
            lines.append(f"Title: {title}")

    return "\n".join(lines)


# ---------------------------------------------------------------------------
# GContactsConnector
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class _ReadGrant:
    user_id: str
    credentials_hash: str
    expires_at: float


class _ApprovedContactsSync:
    """Bind the trusted user and account to one background sync."""

    def __init__(self, connector: GContactsConnector, grant: _ReadGrant) -> None:
        self._connector = connector
        self._grant = grant

    def __getattr__(self, name: str) -> Any:
        return getattr(self._connector, name)

    def sync(self, *, since=None, cursor=None) -> Iterator[Document]:
        yield from self._connector._sync_core(self._grant, since=since, cursor=cursor)


@ConnectorRegistry.register("gcontacts")
class GContactsConnector(BaseConnector):
    """Connector that syncs contacts from Google Contacts via the People API v1.

    Authentication is handled through Google OAuth 2.0.  Tokens are stored
    locally in a JSON credentials file.

    Parameters
    ----------
    credentials_path:
        Path to the JSON file where OAuth tokens are stored.  Defaults to
        ``~/.openjarvis/connectors/gcontacts.json``.
    """

    connector_id = "gcontacts"
    display_name = "Google Contacts"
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
        """Return a Google OAuth consent URL requesting ``contacts.readonly`` scope."""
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
            raise PolicyDenied("Contacts account requires approved OAuth credentials")
        bound = json.dumps(
            [tokens["client_id"], tokens["refresh_token"]], separators=(",", ":"),
        )
        return hashlib.sha256(bound.encode()).hexdigest()

    def request_sync(self, manager: Any, registry: Any, start_sync: Any) -> str:
        """Publish the exact account read only after its continuation exists."""
        if getattr(self, "_oauth_network_policy", None) is None:
            raise PolicyDenied("Protected Contacts sync has no network policy")
        identity = self._credentials_hash()
        action = "gcontacts_sync_manual"
        arguments = {"connector": self.connector_id, "credentials_hash": identity}

        def before_publish(approval):
            def resume(user_id: str):
                from openjarvis.core.types import ToolResult

                grant = _ReadGrant(user_id, identity, approval.expires_at)
                self._check_read_grant(grant)
                manager.consume(approval.id, action, arguments)
                status = start_sync(_ApprovedContactsSync(self, grant))
                return ToolResult(
                    tool_name=action, content="Contacts sync queued",
                    success=status == "started",
                )

            registry.register_action(
                approval.id, resume, expires_at=approval.expires_at,
            )

        return manager.request(
            action, arguments, reason="Read Google Contacts once.",
            target="https://people.googleapis.com/v1/people/me/connections",
            before_publish=before_publish,
        ).id

    def _check_read_grant(self, grant: _ReadGrant) -> None:
        policy = getattr(self, "_oauth_network_policy", None)
        caps = getattr(self, "_oauth_capability_policy", None)
        stop = getattr(self, "_oauth_emergency_stop", None)
        if policy is None or caps is None or stop is None:
            raise PolicyDenied("Protected Contacts sync is unavailable")
        try:
            stop.check()
        except PolicyDenied:
            policy.record_decision(
                "gcontacts.read", "web:read", "denied", "emergency_stop",
            )
            raise
        if grant.expires_at <= time.monotonic():
            policy.record_decision(
                "gcontacts.read", "web:read", "denied", "approval_expired",
            )
            raise PolicyDenied("Contacts read approval expired")
        if grant.credentials_hash != self._credentials_hash():
            policy.record_decision(
                "gcontacts.read", "web:read", "denied", "account_changed",
            )
            raise PolicyDenied("Contacts account changed after approval")
        if not caps.check(grant.user_id, "web:read", "people.googleapis.com"):
            policy.record_decision(
                "gcontacts.read", "web:read", "denied", "capability_denied",
            )
            raise PolicyDenied("Contacts web read capability is required")

    def sync(
        self,
        *,
        since: Optional[datetime] = None,  # noqa: ARG002 — reserved for future use
        cursor: Optional[str] = None,
    ) -> Iterator[Document]:
        """Yield :class:`Document` objects for Google Contacts.

        Paginates through the people/me/connections endpoint and converts
        each person resource into a Document.

        Parameters
        ----------
        since:
            Not yet used (People API does not support server-side date filtering
            for connections).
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
                "gcontacts.read", "web:read", "denied", "approval_required",
            )
            raise PolicyDenied("Contacts sync requires trusted desktop approval")
        tokens = load_tokens(self._credentials_path)
        if not tokens:
            return
        if not tokens.get("access_token") and not tokens.get("token"):
            return

        page_token: Optional[str] = cursor
        synced = 0

        def list_contacts(token, *, page_token=None):
            if policy is None:
                return _gcontacts_api_list(token, page_token=page_token)
            self._check_read_grant(grant)
            return _gcontacts_api_list(
                token, page_token=page_token, network_policy=policy,
            )

        while True:
            list_resp = call_with_refresh(
                list_contacts, self._credentials_path, page_token=page_token,
                **oauth_refresh_options(self),
            )
            connections: List[Dict[str, Any]] = list_resp.get("connections", [])

            for person in connections:
                resource_name: str = person.get("resourceName", "")
                if not resource_name:
                    continue

                names: List[Dict[str, Any]] = person.get("names", [])
                display_name = names[0].get("displayName", "") if names else ""

                email_addresses: List[Dict[str, Any]] = person.get("emailAddresses", [])
                primary_email = (
                    email_addresses[0].get("value", "") if email_addresses else ""
                )

                content = _format_contact(person)

                doc = Document(
                    doc_id=f"gcontacts:{resource_name}",
                    source="gcontacts",
                    doc_type="contact",
                    content=content,
                    title=display_name,
                    author=primary_email,
                    metadata={
                        "resource_name": resource_name,
                    },
                )
                synced += 1
                yield doc

            next_page: Optional[str] = list_resp.get("nextPageToken")
            if not next_page:
                self._last_cursor = None
                break
            page_token = next_page
            self._last_cursor = next_page

        self._items_synced = synced
        self._last_sync = datetime.now()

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
        """Expose two MCP tool specs for real-time Google Contacts queries."""
        return [
            ToolSpec(
                name="contacts_find",
                description=(
                    "Search Google Contacts by name, email, or organization. "
                    "Returns matching contacts with their email addresses, "
                    "phone numbers, and organization details."
                ),
                parameters={
                    "type": "object",
                    "properties": {
                        "query": {
                            "type": "string",
                            "description": (
                                "Search term to match against contact name, "
                                "email address, or organization"
                            ),
                        },
                        "max_results": {
                            "type": "integer",
                            "description": "Maximum number of contacts to return",
                            "default": 20,
                        },
                    },
                    "required": ["query"],
                },
                category="communication",
            ),
            ToolSpec(
                name="contacts_get_info",
                description=(
                    "Retrieve full details for a specific Google Contact by "
                    "their resource name or email address. Returns all available "
                    "fields including phone numbers, organization, and title."
                ),
                parameters={
                    "type": "object",
                    "properties": {
                        "identifier": {
                            "type": "string",
                            "description": (
                                "Contact resource name (e.g. 'people/c123') "
                                "or email address"
                            ),
                        },
                    },
                    "required": ["identifier"],
                },
                category="communication",
            ),
        ]
