"""Gmail connector — bulk email sync via the Gmail REST API.

Uses OAuth 2.0 tokens stored locally (see :mod:`openjarvis.connectors.oauth`).
All network calls are isolated in module-level functions (``_gmail_api_*``)
to make them trivially mockable in tests.
"""

from __future__ import annotations

import base64
import email.utils
import hashlib
import json
import logging
import random
import re
import time
from dataclasses import dataclass
from datetime import datetime
from html.parser import HTMLParser
from typing import Any, Dict, Iterator, List, Optional, Tuple
from urllib.parse import quote

import httpx

from openjarvis.connectors._stubs import BaseConnector, Document, SyncStatus
from openjarvis.connectors.google_auth import (
    GoogleAuthError,
    oauth_refresh_options,
)
from openjarvis.connectors.google_auth import (
    call_with_refresh as _call_with_refresh,
)
from openjarvis.connectors.oauth import (
    GOOGLE_ALL_SCOPES,
    build_google_auth_url,
    delete_tokens,
    load_tokens,
    refresh_google_token,
    resolve_google_credentials,
    save_tokens,
)
from openjarvis.core.config import DEFAULT_CONFIG_DIR
from openjarvis.core.registry import ConnectorRegistry
from openjarvis.security.personal import PolicyDenied
from openjarvis.tools._stubs import ToolSpec

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

_GMAIL_API_BASE = "https://gmail.googleapis.com/gmail/v1/users/me"
_GMAIL_SCOPE = "https://www.googleapis.com/auth/gmail.readonly"
_DEFAULT_CREDENTIALS_PATH = str(DEFAULT_CONFIG_DIR / "connectors" / "gmail.json")

# Token refresh is delegated to the shared google_auth helper so Calendar,
# Contacts, Drive, and Tasks get the same one-shot 401 retry. ``GmailAuthError``
# is preserved as a module-level alias for tests/callers that imported it
# under the historical name.
GmailAuthError = GoogleAuthError


def _is_rate_limited(response: httpx.Response) -> bool:
    """Distinguish Google's transient quotas from permission and daily limits."""
    if response.status_code == 429:
        return True
    if response.status_code != 403:
        return False
    try:
        payload = response.json()
    except ValueError:
        return False
    error = payload.get("error") if isinstance(payload, dict) else None
    details = error.get("errors", []) if isinstance(error, dict) else []
    return isinstance(details, list) and any(
        isinstance(item, dict)
        and item.get("reason") in {"rateLimitExceeded", "userRateLimitExceeded"}
        for item in details
    )


def _gmail_get(
    url: str, token: str, params: Dict[str, str], *,
    network_policy: Any = None, guard: Any = None,
) -> httpx.Response:
    """Retry idempotent Gmail reads with a bounded exponential quota backoff."""
    for attempt in range(6):
        if network_policy is None:
            response = httpx.get(
                url, headers={"Authorization": f"Bearer {token}"},
                params=params, timeout=30.0,
            )
        else:
            if guard is None:
                raise PolicyDenied("Gmail read approval is required")
            guard()
            response = network_policy.request(
                "GET", url, capability="web:read", allow_external=True,
                configured_host="gmail.googleapis.com", audit_source="gmail.read",
                headers={"Authorization": f"Bearer {token}"},
                params=params, timeout=30.0,
            )
        if not _is_rate_limited(response):
            return response
        if attempt == 5:
            raise httpx.HTTPStatusError(
                f"Gmail rate limited after 6 attempts (HTTP {response.status_code})",
                request=response.request,
                response=response,
            )
        delay = min(60.0, 2.0 ** (attempt + 1) + random.random())
        logger.info("Gmail rate limited; retrying in %.1fs", delay)
        time.sleep(delay)
    raise AssertionError("unreachable retry loop")


# ---------------------------------------------------------------------------
# Module-level API functions (easy to patch in tests)
# ---------------------------------------------------------------------------


def _gmail_api_list_messages(
    token: str,
    *,
    page_token: Optional[str] = None,
    query: str = "",
    network_policy: Any = None,
    guard: Any = None,
) -> Dict[str, Any]:
    """Call the Gmail ``messages.list`` endpoint.

    Parameters
    ----------
    token:
        OAuth access token.
    page_token:
        Pagination token from a previous response's ``nextPageToken``.
    query:
        Gmail search query string (e.g. ``"is:unread"``).

    Returns
    -------
    dict
        Raw API response containing ``messages`` list and optional
        ``nextPageToken``.
    """
    params: Dict[str, str] = {}
    if page_token:
        params["pageToken"] = page_token
    if query:
        params["q"] = query

    if network_policy is None:
        resp = _gmail_get(f"{_GMAIL_API_BASE}/messages", token, params)
    else:
        resp = _gmail_get(
            f"{_GMAIL_API_BASE}/messages", token, params,
            network_policy=network_policy, guard=guard,
        )
    resp.raise_for_status()
    return resp.json()


def _gmail_api_trash_message(
    token: str, msg_id: str, *, network_policy: Any = None,
) -> None:
    """Move a Gmail message to Trash via the ``messages.trash`` endpoint."""
    url = f"{_GMAIL_API_BASE}/messages/{quote(msg_id, safe='')}/trash"
    headers = {"Authorization": f"Bearer {token}"}
    if network_policy is None:
        resp = httpx.post(url, headers=headers, timeout=30.0)
    else:
        resp = network_policy.request(
            "POST", url, capability="web:write", allow_external=True,
            configured_host="gmail.googleapis.com", audit_source="gmail.write",
            headers=headers, timeout=30.0,
        )
    resp.raise_for_status()


def _gmail_api_modify_message(
    token: str,
    msg_id: str,
    *,
    add_labels: Optional[List[str]] = None,
    remove_labels: Optional[List[str]] = None,
    network_policy: Any = None,
) -> None:
    """Modify labels on a Gmail message via the ``messages.modify`` endpoint."""
    body: Dict[str, Any] = {}
    if add_labels:
        body["addLabelIds"] = add_labels
    if remove_labels:
        body["removeLabelIds"] = remove_labels
    url = f"{_GMAIL_API_BASE}/messages/{quote(msg_id, safe='')}/modify"
    headers = {"Authorization": f"Bearer {token}"}
    if network_policy is None:
        resp = httpx.post(url, headers=headers, json=body, timeout=30.0)
    else:
        resp = network_policy.request(
            "POST", url, capability="web:write", allow_external=True,
            configured_host="gmail.googleapis.com", audit_source="gmail.write",
            headers=headers, json=body, timeout=30.0,
        )
    resp.raise_for_status()


def _gmail_api_get_message(
    token: str, msg_id: str, *, network_policy: Any = None, guard: Any = None,
) -> Dict[str, Any]:
    """Fetch a single Gmail message by ID (``full`` format).

    Parameters
    ----------
    token:
        OAuth access token.
    msg_id:
        Gmail message ID string.

    Returns
    -------
    dict
        Raw API response for the message resource.
    """
    url = f"{_GMAIL_API_BASE}/messages/{quote(msg_id, safe='')}"
    if network_policy is None:
        resp = _gmail_get(url, token, {"format": "full"})
    else:
        resp = _gmail_get(
            url, token, {"format": "full"},
            network_policy=network_policy, guard=guard,
        )
    resp.raise_for_status()
    return resp.json()


# ---------------------------------------------------------------------------
# Helper functions
# ---------------------------------------------------------------------------


def _extract_header(headers: List[Dict[str, str]], name: str) -> str:
    """Return the value of the first header matching *name* (case-insensitive)."""
    name_lower = name.lower()
    for h in headers:
        if h.get("name", "").lower() == name_lower:
            return h.get("value", "")
    return ""


class _HTMLTextExtractor(HTMLParser):
    """Strip HTML tags and return readable text using stdlib only.

    Skips <script>, <style>, and <head> contents entirely so CSS rules and
    JS payloads don't pollute the text. Inserts a newline at each block-level
    tag boundary so the downstream chunker still has paragraph-ish breaks
    to split on; without this, a single <div>-wrapped marketing email
    becomes one giant unsplittable chunk.
    """

    _SKIP_TAGS = {"script", "style", "head", "title", "meta", "link"}
    _BLOCK_TAGS = {
        "p",
        "div",
        "br",
        "li",
        "ul",
        "ol",
        "tr",
        "td",
        "table",
        "h1",
        "h2",
        "h3",
        "h4",
        "h5",
        "h6",
        "blockquote",
        "hr",
        "article",
        "section",
        "header",
        "footer",
        "pre",
    }

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self._parts: List[str] = []
        self._skip_depth = 0

    def handle_starttag(self, tag: str, attrs: List[Tuple[str, Optional[str]]]) -> None:
        if tag in self._SKIP_TAGS:
            self._skip_depth += 1
        elif tag in self._BLOCK_TAGS and self._skip_depth == 0:
            self._parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        if tag in self._SKIP_TAGS:
            self._skip_depth = max(0, self._skip_depth - 1)

    def handle_data(self, data: str) -> None:
        if self._skip_depth == 0:
            self._parts.append(data)

    def get_text(self) -> str:
        text = "".join(self._parts)
        # Collapse runs of horizontal whitespace and excess blank lines so
        # the chunker sees clean paragraphs rather than walls of \n.
        text = re.sub(r"[ \t\r\f\v]+", " ", text)
        text = re.sub(r"\n[ \t]*", "\n", text)
        text = re.sub(r"\n{3,}", "\n\n", text)
        return text.strip()


def _html_to_text(html: str) -> str:
    """Convert HTML to plain text. Malformed input returns best-effort output."""
    extractor = _HTMLTextExtractor()
    try:
        extractor.feed(html)
        extractor.close()
    except Exception:  # noqa: BLE001
        # Parser exceptions still leave partial output in self._parts.
        pass
    return extractor.get_text()


def _decode_body(payload: Dict[str, Any]) -> str:
    """Decode the message body from a Gmail payload dict.

    Multipart messages prefer text/plain. When only text/html is available
    (common for marketing emails), the HTML is stripped to plain text so
    downstream chunkers and embeddings don't ingest raw markup.
    """
    mime_type: str = payload.get("mimeType", "")

    if mime_type.startswith("multipart/"):
        parts: List[Dict[str, Any]] = payload.get("parts", [])
        # Prefer text/plain when both alternatives are present.
        for part in parts:
            if part.get("mimeType", "").startswith("text/plain"):
                return _decode_body(part)
        # Fall back to text/html (which gets stripped at the leaf branch).
        for part in parts:
            if part.get("mimeType", "").startswith("text/html"):
                return _decode_body(part)
        # Last resort: recurse into the first part regardless of type.
        if parts:
            return _decode_body(parts[0])
        return ""

    body_data: str = payload.get("body", {}).get("data", "")
    if not body_data:
        return ""

    # Gmail uses URL-safe base64 without padding
    padded = body_data + "=" * (-len(body_data) % 4)
    try:
        decoded = base64.urlsafe_b64decode(padded).decode("utf-8", errors="replace")
    except Exception:  # noqa: BLE001
        return ""

    if mime_type.startswith("text/html"):
        return _html_to_text(decoded)
    return decoded


def _parse_date(date_str: str) -> datetime:
    """Parse an RFC 2822 email date string into a :class:`~datetime.datetime`.

    Falls back to :func:`datetime.now` if the string is unparseable.
    """
    if not date_str:
        return datetime.now()
    try:
        return email.utils.parsedate_to_datetime(date_str)
    except Exception:  # noqa: BLE001
        return datetime.now()


def _normalize_addresses(raw: str) -> List[str]:
    """Extract lowercase email addresses from a comma-separated header value.

    Uses :func:`email.utils.getaddresses` so multi-recipient ``To``/``Cc``
    headers are handled correctly. Addresses that fail to parse are dropped.
    """
    if not raw:
        return []
    return [addr.lower() for _, addr in email.utils.getaddresses([raw]) if addr]


# Order matters: a message tagged both SENT and INBOX (rare) reads as SENT,
# the more specific origin. INBOX is last so it acts as the default.
_PRIMARY_LABELS = ("SENT", "DRAFT", "SPAM", "TRASH", "INBOX")


def _select_channel(label_ids: List[str]) -> Optional[str]:
    """Pick the most specific Gmail system folder this message lives in."""
    label_set = set(label_ids)
    for label in _PRIMARY_LABELS:
        if label in label_set:
            return label
    return None


# ---------------------------------------------------------------------------
# GmailConnector
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class _ReadGrant:
    user_id: str
    credentials_hash: str
    expires_at: float


class _ApprovedGmailSync:
    """Carry one approved mailbox read into its background worker."""

    def __init__(self, connector: GmailConnector, grant: _ReadGrant) -> None:
        self._connector = connector
        self._grant = grant

    def __getattr__(self, name: str) -> Any:
        return getattr(self._connector, name)

    def sync(self, *, since=None, cursor=None) -> Iterator[Document]:
        yield from self._connector._sync_core(self._grant, since=since, cursor=cursor)


@ConnectorRegistry.register("gmail")
class GmailConnector(BaseConnector):
    """Connector that syncs emails from Gmail via the REST API.

    Authentication is handled through Google OAuth 2.0.  Tokens are stored
    locally in a JSON credentials file.

    Parameters
    ----------
    credentials_path:
        Path to the JSON file where OAuth tokens are stored.  Defaults to
        ``~/.openjarvis/connectors/gmail.json``.
    """

    connector_id = "gmail"
    display_name = "Gmail"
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
        """Return ``True`` if a credentials file with a valid access token exists.

        The previous "any non-empty dict counts" check returned True for
        files containing only client_id/client_secret (no actual OAuth
        token), which made `jarvis connect gmail` short-circuit with
        "already connected" before any OAuth flow ran.
        """
        tokens = load_tokens(self._credentials_path)
        if tokens is None:
            return False
        return bool(tokens.get("access_token") or tokens.get("token"))

    def disconnect(self) -> None:
        """Delete the stored credentials file."""
        delete_tokens(self._credentials_path)

    def auth_url(self) -> str:
        """Return a Google OAuth consent URL for the shared Google scopes."""
        return build_google_auth_url(
            client_id="",  # placeholder — real client_id from config
            scopes=GOOGLE_ALL_SCOPES,
        )

    def handle_callback(self, code: str) -> None:
        """Handle the OAuth callback by persisting the authorization code.

        In a full implementation this would exchange the code for tokens.
        For now the code is saved directly as the token value.
        """
        save_tokens(self._credentials_path, {"token": code})

    def _credentials_hash(self) -> str:
        tokens = load_tokens(self._credentials_path) or {}
        if not tokens.get("client_id") or not tokens.get("refresh_token"):
            raise PolicyDenied("Gmail account requires approved OAuth credentials")
        bound = json.dumps(
            [tokens["client_id"], tokens["refresh_token"]], separators=(",", ":"),
        )
        return hashlib.sha256(bound.encode()).hexdigest()

    def request_sync(self, manager: Any, registry: Any, start_sync: Any) -> str:
        """Publish mailbox read only after its trusted continuation exists."""
        if getattr(self, "_oauth_network_policy", None) is None:
            raise PolicyDenied("Protected Gmail sync has no network policy")
        identity = self._credentials_hash()
        action = "gmail_sync_manual"
        arguments = {"connector": self.connector_id, "credentials_hash": identity}

        def before_publish(approval):
            def resume(user_id: str):
                from openjarvis.core.types import ToolResult

                grant = _ReadGrant(user_id, identity, approval.expires_at)
                self._check_read_grant(grant)
                manager.consume(approval.id, action, arguments)
                status = start_sync(_ApprovedGmailSync(self, grant))
                return ToolResult(
                    tool_name=action, content="Gmail sync queued",
                    success=status == "started",
                )

            registry.register_action(
                approval.id, resume, expires_at=approval.expires_at,
            )

        return manager.request(
            action, arguments, reason="Read Gmail messages once.",
            target="https://gmail.googleapis.com/gmail/v1/users/me/messages",
            before_publish=before_publish,
        ).id

    def _check_read_grant(self, grant: _ReadGrant) -> None:
        policy = getattr(self, "_oauth_network_policy", None)
        caps = getattr(self, "_oauth_capability_policy", None)
        stop = getattr(self, "_oauth_emergency_stop", None)
        if policy is None or caps is None or stop is None:
            raise PolicyDenied("Protected Gmail sync is unavailable")
        try:
            stop.check()
        except PolicyDenied:
            policy.record_decision(
                "gmail.read", "web:read", "denied", "emergency_stop",
            )
            raise
        if grant.expires_at <= time.monotonic():
            policy.record_decision(
                "gmail.read", "web:read", "denied", "approval_expired",
            )
            raise PolicyDenied("Gmail read approval expired")
        if grant.credentials_hash != self._credentials_hash():
            policy.record_decision(
                "gmail.read", "web:read", "denied", "account_changed",
            )
            raise PolicyDenied("Gmail account changed after approval")
        if not caps.check(grant.user_id, "web:read", "gmail.googleapis.com"):
            policy.record_decision(
                "gmail.read", "web:read", "denied", "capability_denied",
            )
            raise PolicyDenied("Gmail web read capability is required")

    def _check_write_grant(self, grant: _ReadGrant) -> None:
        policy = getattr(self, "_oauth_network_policy", None)
        caps = getattr(self, "_oauth_capability_policy", None)
        stop = getattr(self, "_oauth_emergency_stop", None)
        if policy is None or caps is None or stop is None:
            raise PolicyDenied("Protected Gmail update is unavailable")
        try:
            stop.check()
        except PolicyDenied:
            policy.record_decision(
                "gmail.write", "web:write", "denied", "emergency_stop",
            )
            raise
        if grant.expires_at <= time.monotonic():
            policy.record_decision(
                "gmail.write", "web:write", "denied", "approval_expired",
            )
            raise PolicyDenied("Gmail update approval expired")
        if grant.credentials_hash != self._credentials_hash():
            policy.record_decision(
                "gmail.write", "web:write", "denied", "account_changed",
            )
            raise PolicyDenied("Gmail account changed after approval")
        if not caps.check(grant.user_id, "web:write", "gmail.googleapis.com"):
            policy.record_decision(
                "gmail.write", "web:write", "denied", "capability_denied",
            )
            raise PolicyDenied("Gmail web write capability is required")

    def request_message_action(
        self, manager: Any, registry: Any, *, action: str, msg_id: str,
    ) -> str:
        """Bind one archive/trash mutation to trusted Desktop approval."""
        if getattr(self, "_oauth_network_policy", None) is None:
            raise PolicyDenied("Protected Gmail update is unavailable")
        if not isinstance(action, str) or action not in {"archive", "trash"}:
            raise PolicyDenied("Unknown Gmail message action")
        if not isinstance(msg_id, str) or re.fullmatch(
            r"[A-Za-z0-9_-]{1,256}", msg_id,
        ) is None:
            raise PolicyDenied("Invalid Gmail message identifier")
        identity = self._credentials_hash()
        operation = f"gmail_message_{action}"
        arguments = {
            "action": action, "message_id": msg_id,
            "credentials_hash": identity,
        }
        endpoint = "modify" if action == "archive" else "trash"
        target = f"{_GMAIL_API_BASE}/messages/{quote(msg_id, safe='')}/{endpoint}"

        def before_publish(approval):
            def resume(user_id: str):
                from openjarvis.core.types import ToolResult

                grant = _ReadGrant(user_id, identity, approval.expires_at)
                self._check_write_grant(grant)
                manager.consume(approval.id, operation, arguments)

                def send(token, message_id):
                    self._check_write_grant(grant)
                    if action == "archive":
                        return _gmail_api_modify_message(
                            token, message_id, remove_labels=["INBOX"],
                            network_policy=self._oauth_network_policy,
                        )
                    return _gmail_api_trash_message(
                        token, message_id, network_policy=self._oauth_network_policy,
                    )

                self._call_with_refresh(send, msg_id)
                return ToolResult(
                    tool_name=operation, content="Gmail message updated",
                    success=True,
                )

            registry.register_action(
                approval.id, resume, expires_at=approval.expires_at,
            )

        return manager.request(
            operation, arguments,
            reason=f"{action.title()} one Gmail message.",
            target=target, before_publish=before_publish,
        ).id

    def sync(
        self,
        *,
        since: Optional[datetime] = None,
        cursor: Optional[str] = None,
        query_extra: str = "",
    ) -> Iterator[Document]:
        """Yield :class:`Document` objects for Gmail messages.

        Paginates through the messages.list API and fetches each message's
        full payload to extract headers and body.

        Parameters
        ----------
        since:
            When provided, only messages received after this timestamp are
            returned.  Translated to a Gmail ``after:<epoch>`` search query.
        cursor:
            ``nextPageToken`` from a previous sync to resume pagination.
        query_extra:
            Additional Gmail search operators appended to the base query,
            e.g. ``"is:unread"`` to restrict to unread messages only.
        """
        yield from self._sync_core(
            None, since=since, cursor=cursor, query_extra=query_extra,
        )

    def _sync_core(
        self, grant: _ReadGrant | None, *, since: Optional[datetime] = None,
        cursor: Optional[str] = None, query_extra: str = "",
    ) -> Iterator[Document]:
        policy = getattr(self, "_oauth_network_policy", None)
        if policy is not None and grant is None:
            policy.record_decision(
                "gmail.read", "web:read", "denied", "approval_required",
            )
            raise PolicyDenied("Gmail sync requires trusted desktop approval")

        # Existence check only — the actual access token is reloaded on every
        # API call by _call_with_refresh so a mid-sync refresh is picked up
        # transparently.
        tokens = load_tokens(self._credentials_path)
        if not tokens or not (tokens.get("token") or tokens.get("access_token")):
            return

        # Default to no filter so SENT, labeled, and category-tabbed mail
        # all flow in. The previous "category:primary" default excluded
        # ~95% of a typical mailbox (sent mail, Promotions, Updates, etc.)
        # which made any C2-style "what did I say to X" query impossible.
        query_parts: List[str] = []
        if since is not None:
            # Gmail's after: operator accepts Unix epoch seconds.
            query_parts.append(f"after:{int(since.timestamp())}")
        if query_extra:
            query_parts.append(query_extra)
        query = " ".join(query_parts)

        page_token: Optional[str] = cursor
        synced = 0

        def list_messages(token, *, page_token=None, query=""):
            if policy is None:
                return _gmail_api_list_messages(
                    token, page_token=page_token, query=query,
                )
            self._check_read_grant(grant)
            return _gmail_api_list_messages(
                token, page_token=page_token, query=query,
                network_policy=policy, guard=lambda: self._check_read_grant(grant),
            )

        def get_message(token, msg_id):
            if policy is None:
                return _gmail_api_get_message(token, msg_id)
            self._check_read_grant(grant)
            return _gmail_api_get_message(
                token, msg_id, network_policy=policy,
                guard=lambda: self._check_read_grant(grant),
            )

        while True:
            list_resp = _call_with_refresh(
                list_messages,
                self._credentials_path,
                page_token=page_token,
                query=query,
                **oauth_refresh_options(self),
            )
            messages: List[Dict[str, Any]] = list_resp.get("messages", [])

            for msg_stub in messages:
                msg_id: str = msg_stub.get("id", "")
                if not msg_id:
                    continue

                msg = _call_with_refresh(
                    get_message,
                    self._credentials_path,
                    msg_id,
                    **oauth_refresh_options(self),
                )
                payload: Dict[str, Any] = msg.get("payload", {})
                headers: List[Dict[str, str]] = payload.get("headers", [])

                from_header = _extract_header(headers, "From")
                to_header = _extract_header(headers, "To")
                cc_header = _extract_header(headers, "Cc")
                subject = _extract_header(headers, "Subject")
                date_str = _extract_header(headers, "Date")
                rfc_message_id = _extract_header(headers, "Message-ID")

                body = _decode_body(payload)
                timestamp = _parse_date(date_str)

                # Raw header values, exactly as Gmail returned them — preserved
                # so re-normalisation against an updated alias map doesn't need
                # a re-fetch from the API.
                participants_raw: List[str] = [
                    h for h in (from_header, to_header, cc_header) if h
                ]
                # Lowercase email addresses, multi-recipient-aware.
                participants: List[str] = []
                for header in (from_header, to_header, cc_header):
                    participants.extend(_normalize_addresses(header))

                label_ids: List[str] = msg.get("labelIds", [])
                channel = _select_channel(label_ids)
                thread_id: Optional[str] = msg.get("threadId")

                doc = Document(
                    doc_id=f"gmail:{msg_id}",
                    source="gmail",
                    source_id=msg_id,
                    doc_type="email",
                    content=body,
                    title=subject,
                    author=from_header,
                    participants=participants,
                    participants_raw=participants_raw,
                    timestamp=timestamp,
                    thread_id=thread_id,
                    channel=channel,
                    # Deep-link straight to the message. ``msg_id`` is Gmail's
                    # internal hex id, which the ``#all/<id>`` permalink
                    # resolves directly — so citations have a working URL
                    # without relying on _hit_url reconstruction at query time.
                    url=f"https://mail.google.com/mail/u/0/#all/{msg_id}",
                    metadata={
                        "message_id": msg_id,
                        "rfc_message_id": rfc_message_id,
                        "labels": label_ids,
                        "snippet": msg.get("snippet", ""),
                        "history_id": msg.get("historyId", ""),
                        "size_estimate": msg.get("sizeEstimate", 0),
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

    def _current_token(self) -> str:
        """Return the cached access token (may be expired)."""
        tokens = load_tokens(self._credentials_path)
        if not tokens:
            raise RuntimeError("Gmail not authenticated")
        return tokens.get("token") or tokens.get("access_token") or ""

    def _refresh_token(self) -> str:
        """Refresh the access token using the stored refresh token.

        Raises ``RuntimeError`` if refresh fails (typically because the
        refresh token has been revoked — user must re-authorise).
        """
        network_policy = getattr(self, "_oauth_network_policy", None)
        if network_policy is None:
            new = refresh_google_token(self._credentials_path)
        else:
            new = refresh_google_token(
                self._credentials_path,
                network_policy=network_policy,
                refresh_leases=getattr(self, "_oauth_refresh_leases", None),
                capability_policy=getattr(self, "_oauth_capability_policy", None),
                emergency_stop=getattr(self, "_oauth_emergency_stop", None),
            )
        if not new:
            raise RuntimeError(
                "Gmail token refresh failed — re-run `jarvis connect gmail`"
            )
        return new

    def _call_with_refresh(self, fn: Any, *args: Any, **kwargs: Any) -> Any:
        """Invoke a ``_gmail_api_*`` function with auto-refresh on 401.

        Tries with the cached token first.  If the call raises an
        ``httpx.HTTPStatusError`` with a 401, refresh the access token
        once and retry.  Any other failure propagates unchanged.
        """
        import httpx

        token = self._current_token()
        try:
            return fn(token, *args, **kwargs)
        except httpx.HTTPStatusError as exc:
            if exc.response.status_code != 401:
                raise
            token = self._refresh_token()
            return fn(token, *args, **kwargs)

    def delete_message(self, msg_id: str) -> None:
        """Move a message to Trash (recoverable for 30 days)."""
        self._deny_unapproved_write()
        self._call_with_refresh(_gmail_api_trash_message, msg_id)

    def archive_message(self, msg_id: str) -> None:
        """Archive a message by removing the INBOX label."""
        self._deny_unapproved_write()
        self._call_with_refresh(
            _gmail_api_modify_message, msg_id, remove_labels=["INBOX"]
        )

    def _deny_unapproved_write(self) -> None:
        policy = getattr(self, "_oauth_network_policy", None)
        if policy is not None:
            policy.record_decision(
                "gmail.write", "web:write", "denied", "approval_required",
            )
            raise PolicyDenied("Gmail message update requires a dedicated approval")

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
        """Expose three MCP tool specs for real-time Gmail queries."""
        return [
            ToolSpec(
                name="gmail_search_emails",
                description=(
                    "Search Gmail messages using a query string. "
                    "Supports the same syntax as the Gmail search box "
                    "(e.g. 'from:alice subject:report is:unread')."
                ),
                parameters={
                    "type": "object",
                    "properties": {
                        "query": {
                            "type": "string",
                            "description": "Gmail search query",
                        },
                        "max_results": {
                            "type": "integer",
                            "description": "Maximum number of emails to return",
                            "default": 20,
                        },
                    },
                    "required": ["query"],
                },
                category="communication",
            ),
            ToolSpec(
                name="gmail_get_thread",
                description=("Retrieve all messages in a Gmail thread by thread ID."),
                parameters={
                    "type": "object",
                    "properties": {
                        "thread_id": {
                            "type": "string",
                            "description": "Gmail thread ID",
                        },
                    },
                    "required": ["thread_id"],
                },
                category="communication",
            ),
            ToolSpec(
                name="gmail_list_unread",
                description=(
                    "List unread Gmail messages, optionally filtered by label."
                ),
                parameters={
                    "type": "object",
                    "properties": {
                        "label": {
                            "type": "string",
                            "description": "Gmail label to filter by (e.g. 'INBOX')",
                            "default": "INBOX",
                        },
                        "max_results": {
                            "type": "integer",
                            "description": "Maximum number of messages to return",
                            "default": 20,
                        },
                    },
                    "required": [],
                },
                category="communication",
            ),
        ]
