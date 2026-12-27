"""News/RSS connector — aggregate headlines from RSS and Atom feeds.

Uses stdlib xml.etree.ElementTree for parsing (no extra dependencies).
Config file lists feeds to follow. All HTTP calls are in module-level
functions for easy mocking in tests.
"""

from __future__ import annotations

import http.client
import json
import logging
import socket
import sqlite3
import threading
import time
import xml.etree.ElementTree as ET
from collections.abc import Callable
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import datetime
from email.utils import parsedate_to_datetime
from pathlib import Path
from typing import Any, Dict, Iterator, List, NoReturn, Optional
from urllib.parse import urlparse

import httpx

from openjarvis.connectors._stubs import BaseConnector, Document, SyncStatus
from openjarvis.core.config import DEFAULT_CONFIG_DIR, load_config
from openjarvis.core.registry import ConnectorRegistry
from openjarvis.core.types import ToolResult
from openjarvis.security.audit import AuditLogger
from openjarvis.security.capabilities import Capability, CapabilityPolicy
from openjarvis.security.personal import (
    ApprovalExecutionRegistry,
    ApprovalManager,
    EmergencyStop,
    OutboundNetworkPolicy,
    PolicyDenied,
)

_DEFAULT_CONFIG_PATH = str(DEFAULT_CONFIG_DIR / "connectors" / "news_rss.json")
_MAX_FEED_BYTES = 10 * 1024 * 1024
_SCHEDULE_APPROVAL_SECONDS = 24 * 3600
_SCHEDULER_ID = "rss:scheduler"
_WEB_READ = Capability.WEB_READ.value
logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class _FeedTarget:
    """A validated URL plus the exact public addresses it may connect to."""

    scheme: str
    hostname: str
    port: int
    request_target: str
    host_header: str
    addresses: tuple[str, ...]


def _feed_hostname(url: str) -> str:
    try:
        return (urlparse(url).hostname or "").encode("idna").decode("ascii").lower()
    except ValueError:
        return ""  # The broker handles and audits malformed URLs.


def _validate_feed_url(
    url: str,
    policy: OutboundNetworkPolicy,
    *,
    configured_host: str,
    audit_source: str,
    allow_external: bool,
) -> _FeedTarget:
    """Use the broker's verified IPs for the actual connection."""
    try:
        addresses = policy.validate(
            url,
            capability=_WEB_READ,
            allow_external=allow_external,
            configured_host=configured_host,
            audit_source=audit_source,
        )
    except PolicyDenied as exc:
        raise ValueError(f"RSS feed URL is not allowed: {exc}") from exc
    parsed = urlparse(url)
    connection_hostname = _feed_hostname(url)
    default_port = 443 if parsed.scheme == "https" else 80
    port = parsed.port or default_port
    displayed_host = (
        f"[{connection_hostname}]"
        if ":" in connection_hostname
        else connection_hostname
    )
    host_header = displayed_host if port == default_port else f"{displayed_host}:{port}"
    request_target = parsed.path or "/"
    if parsed.query:
        request_target = f"{request_target}?{parsed.query}"

    return _FeedTarget(
        scheme=parsed.scheme,
        hostname=connection_hostname,
        port=port,
        request_target=request_target,
        host_header=host_header,
        addresses=addresses,
    )


class _PinnedConnectionMixin:
    """Connect to a verified IP while retaining the URL host for HTTP/TLS."""

    def __init__(self, host: str, port: int, *, pinned_ip: str, **kwargs: Any) -> None:
        self._pinned_ip = pinned_ip
        super().__init__(host, port, **kwargs)
        # HTTPConnection.__init__ deliberately installs socket.create_connection
        # as an instance attribute, so replace that hook after initialization.
        self._create_connection = self._create_pinned_connection

    def _create_pinned_connection(self, address, timeout, source_address):
        # Ignore ``address[0]`` so http.client never performs a second DNS
        # lookup. HTTPSConnection still uses ``self.host`` as TLS SNI and for
        # certificate hostname verification.
        return socket.create_connection(
            (self._pinned_ip, address[1]),
            timeout,
            source_address,
        )


class _PinnedHTTPConnection(_PinnedConnectionMixin, http.client.HTTPConnection):
    pass


class _PinnedHTTPSConnection(_PinnedConnectionMixin, http.client.HTTPSConnection):
    pass


def _request_feed(url: str, target: _FeedTarget, *, timeout: float) -> httpx.Response:
    """GET *url* using only the already-validated addresses in *target*."""
    request = httpx.Request("GET", url)
    last_error: Exception | None = None

    for address in target.addresses:
        connection_cls = (
            _PinnedHTTPSConnection
            if target.scheme == "https"
            else _PinnedHTTPConnection
        )
        connection = connection_cls(
            target.hostname,
            target.port,
            pinned_ip=address,
            timeout=timeout,
        )
        try:
            connection.request(
                "GET",
                target.request_target,
                headers={
                    "Host": target.host_header,
                    "Accept": (
                        "application/rss+xml, application/atom+xml, "
                        "application/xml, text/xml;q=0.9, */*;q=0.1"
                    ),
                    "User-Agent": "OpenJarvis-RSS/1.0",
                    "Connection": "close",
                },
            )
            raw_response = connection.getresponse()
            body = raw_response.read(_MAX_FEED_BYTES + 1)
            if len(body) > _MAX_FEED_BYTES:
                raise ValueError(f"RSS feed exceeded {_MAX_FEED_BYTES} response bytes")
            return httpx.Response(
                raw_response.status,
                headers=raw_response.getheaders(),
                content=body,
                request=request,
            )
        except (OSError, http.client.HTTPException) as exc:
            last_error = exc
        finally:
            connection.close()

    raise httpx.RequestError(
        f"Unable to fetch RSS feed from its verified addresses: {last_error}",
        request=request,
    ) from last_error


def _fetch_feed(
    url: str, *, policy: OutboundNetworkPolicy, check_approval: Callable[[], None],
) -> str:
    """Download the exact approved URL using the policy's pinned addresses."""
    check_approval()
    target = _validate_feed_url(
        url, policy, configured_host=_feed_hostname(url),
        audit_source="news_rss.fetch", allow_external=True,
    )
    check_approval()
    resp = _request_feed(url, target, timeout=policy.request_timeout)
    if resp.status_code in {301, 302, 303, 307, 308}:
        policy.record_decision(
            "news_rss.fetch", _WEB_READ, "denied", "redirect_not_approved",
        )
        raise ValueError("Register and approve the final RSS URL before fetching it")
    resp.raise_for_status()
    return resp.text


def _parse_rss_items(xml_text: str, max_items: int = 5) -> List[Dict[str, str]]:
    """Parse RSS or Atom XML and return up to *max_items* entries."""
    root = ET.fromstring(xml_text)
    items: List[Dict[str, str]] = []

    # RSS 2.0: <rss><channel><item>
    for item_el in root.iter("item"):
        if len(items) >= max_items:
            break
        items.append(
            {
                "title": (item_el.findtext("title") or "").strip(),
                "description": (item_el.findtext("description") or "").strip()[:200],
                "link": (item_el.findtext("link") or "").strip(),
                "pubDate": (item_el.findtext("pubDate") or "").strip(),
            }
        )

    # Atom: <feed><entry>
    if not items:
        ns = {"atom": "http://www.w3.org/2005/Atom"}
        for entry_el in root.iter("{http://www.w3.org/2005/Atom}entry"):
            if len(items) >= max_items:
                break
            link_el = entry_el.find("atom:link", ns)
            link_href = link_el.get("href", "") if link_el is not None else ""
            summary = entry_el.findtext("{http://www.w3.org/2005/Atom}summary") or ""
            updated = entry_el.findtext("{http://www.w3.org/2005/Atom}updated") or ""
            items.append(
                {
                    "title": (
                        entry_el.findtext("{http://www.w3.org/2005/Atom}title") or ""
                    ).strip(),
                    "description": summary.strip()[:200],
                    "link": link_href.strip(),
                    "pubDate": updated.strip(),
                }
            )

    return items


def _parse_pub_date(date_str: str) -> Optional[datetime]:
    """Best-effort parse of an RSS pubDate or Atom updated timestamp."""
    if not date_str:
        return None
    try:
        return parsedate_to_datetime(date_str)
    except (ValueError, TypeError):
        pass
    try:
        return datetime.fromisoformat(date_str.replace("Z", "+00:00"))
    except (ValueError, TypeError):
        return None


@dataclass(frozen=True)
class _RSSFeed:
    name: str
    url: str = field(repr=False)
    host: str


@dataclass(frozen=True)
class _RSSGrant:
    feeds: tuple[_RSSFeed, ...]
    user_id: str
    generation: int
    revision: bytes | None = field(repr=False)
    expires_at: float
    scheduled: bool


class _ApprovedRSSSync(BaseConnector):
    """Feed sync restricted to one approved grant or the scheduler's lease."""

    connector_id = "news_rss"
    display_name = "News / RSS"
    auth_type = "local"

    def __init__(
        self, connector: NewsRSSConnector, grant: _RSSGrant | None = None
    ) -> None:
        self._connector = connector
        self._grant = grant

    def is_connected(self) -> bool:
        return self._connector.is_connected()

    def disconnect(self) -> None:
        self._connector.disconnect()

    def sync_status(self) -> SyncStatus:
        return self._connector.sync_status()

    def sync(self, *, since=None, cursor=None) -> Iterator[Document]:
        grant = self._grant or self._connector._schedule_grant
        yield from self._connector._sync_approved(grant, since)

    def bind_run(self) -> _ApprovedRSSSync:
        grant = self._grant or self._connector._schedule_grant
        with self._connector._policy() as policy:
            return _ApprovedRSSSync(
                self._connector, self._connector._require_grant(grant, policy)
            )


@ConnectorRegistry.register("news_rss")
class NewsRSSConnector(BaseConnector):
    """Aggregate headlines from configured RSS/Atom feeds."""

    connector_id = "news_rss"
    display_name = "News / RSS"
    auth_type = "local"

    def __init__(
        self,
        *,
        config_path: str = _DEFAULT_CONFIG_PATH,
        network_policy: OutboundNetworkPolicy | None = None,
        capability_policy: CapabilityPolicy | None = None,
        emergency_stop: EmergencyStop | None = None,
    ) -> None:
        self._config_path = Path(config_path)
        self._status = SyncStatus()
        self._network_policy = network_policy
        self._capability_policy = capability_policy
        self._emergency_stop = emergency_stop
        self._lock = threading.RLock()
        self._generation = 0
        self._schedule_grant: _RSSGrant | None = None
        if emergency_stop is not None:
            emergency_stop.on_stop(self.revoke_access)

    @contextmanager
    def _policy(self) -> Iterator[OutboundNetworkPolicy]:
        if self._network_policy is not None:
            yield self._network_policy
            return
        security = load_config().security
        try:
            audit = AuditLogger(db_path=security.audit_log_path)
        except (OSError, sqlite3.Error):
            logger.warning("RSS outbound audit database is unavailable")
            audit = None
        try:
            yield OutboundNetworkPolicy.from_config(security, audit_logger=audit)
        finally:
            if audit is not None:
                audit.close()

    def _load_config(self) -> List[Dict[str, str]]:
        """Load feed list from disk."""
        data = json.loads(self._config_path.read_text(encoding="utf-8"))
        return data.get("feeds", [])

    @staticmethod
    def _normalize(feeds: List[Dict[str, Any]]) -> tuple[_RSSFeed, ...]:
        normalized = []
        for feed in feeds:
            if not isinstance(feed, dict):
                raise ValueError("Each RSS feed must have a URL")
            url = str(feed.get("url", "")).strip()
            try:
                parsed = urlparse(url)
                host = _feed_hostname(url)
                if (
                    parsed.scheme not in {"http", "https"} or not host
                    or parsed.username is not None or parsed.password is not None
                    or parsed.port == 0 or parsed.fragment
                    or any(char in url for char in "\r\n\t\\")
                ):
                    raise ValueError
            except ValueError:
                raise ValueError(
                    "Use a valid HTTP(S) RSS URL without credentials or a fragment"
                ) from None
            name = str(feed.get("name", "")).strip() or host
            normalized.append(_RSSFeed(name, url, host))
        if not normalized:
            raise ValueError("At least one RSS feed URL is required")
        return tuple(normalized)

    def _revision(self) -> bytes | None:
        try:
            return self._config_path.read_bytes()
        except FileNotFoundError:
            return None

    def revoke_access(self) -> None:
        with self._lock:
            self._generation += 1
            self._schedule_grant = None

    @staticmethod
    def _deny(policy: OutboundNetworkPolicy, source: str, reason: str) -> NoReturn:
        policy.record_decision(source, _WEB_READ, "denied", reason)
        raise PolicyDenied(f"RSS access denied ({reason})")

    def _check_caller(
        self, policy: OutboundNetworkPolicy, source: str, user_id: str,
        feeds: tuple[_RSSFeed, ...], *, scheduled: bool = False,
    ) -> None:
        if self._emergency_stop is not None:
            try:
                self._emergency_stop.check()
            except PolicyDenied:
                self._deny(policy, source, "emergency_stop")
        actors = (user_id, _SCHEDULER_ID) if scheduled else (user_id,)
        if self._capability_policy is None or not user_id or not all(
            self._capability_policy.check(actor, _WEB_READ, feed.host)
            for actor in actors
            for feed in feeds
        ):
            self._deny(policy, source, "web_read_denied")

    def request_access(
        self,
        manager: ApprovalManager,
        registry: ApprovalExecutionRegistry,
        *,
        feeds: List[Dict[str, Any]] | None = None,
        scheduled: bool = False,
        start_sync: Callable[[BaseConnector], None],
        start_scheduler: Callable[[BaseConnector], None],
    ) -> str:
        """Publish a proposal without DNS, writes, or network authorization."""
        registering = feeds is not None
        scheduled = scheduled and registering
        if registering:
            action = "rss_register_scheduled" if scheduled else "rss_register"
            reason = (
                "Register these feed URLs and allow hourly sync for 24 hours."
                if scheduled else "Register these feed URLs."
            )
        else:
            action = "rss_sync_manual"
            reason = "Read the currently configured feeds once."
        with self._lock:
            revision = self._revision()
            snapshot = self._normalize(feeds if registering else self._load_config())
            generation = self._generation
        arguments = {
            "feeds": [
                {"url": feed.url, "host": feed.host, "name": feed.name}
                for feed in snapshot
            ],
            "scheduled": scheduled,
        }
        origins = (urlparse(feed.url) for feed in snapshot)
        target = ", ".join(dict.fromkeys(
            f"{origin.scheme}://{origin.netloc}" for origin in origins
        ))

        def before_publish(approval) -> None:
            def resume(user_id: str) -> ToolResult:
                manager.consume(approval.id, action, arguments)
                grant = _RSSGrant(
                    snapshot, user_id, generation, revision, approval.expires_at, False,
                )
                if registering:
                    self._save_approved(grant, scheduled=scheduled)
                    if scheduled:
                        start_scheduler(_ApprovedRSSSync(self))
                else:
                    with self._policy() as policy:
                        self._check_grant(grant, policy, "news_rss.manual")
                    start_sync(_ApprovedRSSSync(self, grant))
                return ToolResult(tool_name=action, content="RSS request accepted")

            registry.prune_expired()
            registry.register_action(
                approval.id, resume, expires_at=approval.expires_at,
            )

        return manager.request(
            action, arguments, reason=reason, target=target,
            before_publish=before_publish,
        ).id

    def _check_grant(
        self, grant: _RSSGrant, policy: OutboundNetworkPolicy, source: str,
    ) -> None:
        with self._lock:
            if grant.expires_at <= time.monotonic():
                self._deny(policy, source, "approval_expired")
            if (
                grant.generation != self._generation
                or grant.revision != self._revision()
            ):
                self._deny(policy, source, "feed_configuration_changed")
            self._check_caller(
                policy, source, grant.user_id, grant.feeds, scheduled=grant.scheduled,
            )

    def _save_approved(self, grant: _RSSGrant, *, scheduled: bool) -> None:
        from openjarvis.security.file_utils import secure_write_json

        with self._lock, self._policy() as policy:
            source = "news_rss.configure"
            self._check_grant(grant, policy, source)
            if scheduled:
                self._check_caller(
                    policy, source, grant.user_id, grant.feeds, scheduled=True,
                )
            try:
                for feed in grant.feeds:
                    _validate_feed_url(
                        feed.url, policy, configured_host=feed.host,
                        audit_source=source, allow_external=True,
                    )
            except ValueError as exc:
                raise PolicyDenied(str(exc)) from exc
            self._check_grant(grant, policy, source)
            secure_write_json(self._config_path, {"feeds": [
                {"name": feed.name, "url": feed.url} for feed in grant.feeds
            ]})
            self.revoke_access()
            if scheduled:
                self._schedule_grant = _RSSGrant(
                    grant.feeds, grant.user_id, self._generation, self._revision(),
                    time.monotonic() + _SCHEDULE_APPROVAL_SECONDS, True,
                )

    def is_connected(self) -> bool:
        if not self._config_path.exists():
            return False
        try:
            feeds = self._load_config()
            return len(feeds) > 0
        except (json.JSONDecodeError, OSError):
            return False

    def disconnect(self) -> None:
        with self._lock:
            self.revoke_access()
            self._config_path.unlink(missing_ok=True)

    def sync(
        self, *, since: Optional[datetime] = None, cursor: Optional[str] = None
    ) -> Iterator[Document]:
        """Direct and legacy scheduler calls have no approval authority."""
        with self._policy() as policy:
            self._deny(policy, "news_rss.fetch", "approval_required")

    def _sync_approved(
        self, grant: _RSSGrant | None, since: Optional[datetime],
    ) -> Iterator[Document]:
        with self._policy() as policy:
            grant = self._require_grant(grant, policy)
            source = "news_rss.scheduled" if grant.scheduled else "news_rss.manual"

            def check() -> None:
                self._check_grant(grant, policy, source)

            yield from self._sync_feeds(grant.feeds, since, policy, check)

    def _require_grant(
        self, grant: _RSSGrant | None, policy: OutboundNetworkPolicy,
    ) -> _RSSGrant:
        if grant is None:
            self._deny(policy, "news_rss.scheduled", "approval_required")
        source = "news_rss.scheduled" if grant.scheduled else "news_rss.manual"
        self._check_grant(grant, policy, source)
        return grant

    def _sync_feeds(
        self, feeds: tuple[_RSSFeed, ...], since: Optional[datetime],
        policy: OutboundNetworkPolicy, check: Callable[[], None],
    ) -> Iterator[Document]:
        for feed in feeds:
            feed_name = feed.name
            try:
                xml_text = _fetch_feed(feed.url, policy=policy, check_approval=check)
            except (httpx.HTTPError, ValueError):
                continue

            items = _parse_rss_items(xml_text)
            for item in items:
                pub_dt = _parse_pub_date(item["pubDate"])

                # Filter by since if the date is parseable
                if since and pub_dt and pub_dt.replace(tzinfo=None) < since:
                    continue

                title = item["title"] or "Untitled"
                doc_id = f"rss-{feed_name}-{title[:40]}"

                yield Document(
                    doc_id=doc_id,
                    source="news_rss",
                    doc_type="article",
                    content=item["description"],
                    title=title,
                    timestamp=pub_dt or datetime.now(),
                    url=item["link"] or None,
                    metadata={"feed_name": feed_name},
                )

        self._status.state = "idle"
        self._status.last_sync = datetime.now()

    def sync_status(self) -> SyncStatus:
        return self._status
