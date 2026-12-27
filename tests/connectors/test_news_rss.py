"""Tests for NewsRSSConnector — RSS/Atom feed aggregator."""

from __future__ import annotations

import json
import os
import socket
import stat
import time
from datetime import datetime
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest

from openjarvis.connectors._stubs import Document
from openjarvis.core.registry import ConnectorRegistry
from openjarvis.security.audit import AuditLogger
from openjarvis.security.capabilities import CapabilityPolicy
from openjarvis.security.personal import (
    ApprovalExecutionRegistry,
    ApprovalManager,
    OutboundNetworkPolicy,
    PolicyDenied,
)


def _dns_answer(ip="93.184.216.34", port=443):
    return (socket.AF_INET, socket.SOCK_STREAM, 6, "", (ip, port))


def _capability(*hosts, scheduler=False):
    policy = CapabilityPolicy(default_deny=True)
    for host in hosts:
        policy.grant("desktop", "web:read", host)
        if scheduler:
            policy.grant("rss:scheduler", "web:read", host)
    return policy


def _propose(connector, **kwargs):
    manager = ApprovalManager()
    registry = ApprovalExecutionRegistry()
    runs = []
    schedules = []
    request_id = connector.request_access(
        manager, registry, start_sync=runs.append, start_scheduler=schedules.append,
        **kwargs,
    )
    return manager, registry, request_id, runs, schedules


def _approve(proposal):
    manager, registry, request_id, runs, schedules = proposal
    manager.decide(request_id, True)
    result = registry.execute(request_id, user_id="desktop")
    assert result.success
    return runs, schedules


def test_news_rss_registered():
    """NewsRSSConnector is discoverable via ConnectorRegistry."""
    from openjarvis.connectors.news_rss import NewsRSSConnector

    ConnectorRegistry.register_value("news_rss", NewsRSSConnector)
    assert ConnectorRegistry.contains("news_rss")
    cls = ConnectorRegistry.get("news_rss")
    assert cls.connector_id == "news_rss"
    assert cls.auth_type == "local"


_SAMPLE_RSS = """\
<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0">
  <channel>
    <title>Test Feed</title>
    <item>
      <title>Article One</title>
      <description>First article about AI advancements in 2026.</description>
      <link>https://example.com/article-one</link>
      <pubDate>Wed, 01 Apr 2026 10:00:00 GMT</pubDate>
    </item>
    <item>
      <title>Article Two</title>
      <description>Second article about quantum computing breakthroughs.</description>
      <link>https://example.com/article-two</link>
      <pubDate>Wed, 01 Apr 2026 12:00:00 GMT</pubDate>
    </item>
    <item>
      <title>Article Three</title>
      <description>Third article about open source projects.</description>
      <link>https://example.com/article-three</link>
      <pubDate>Wed, 01 Apr 2026 14:00:00 GMT</pubDate>
    </item>
  </channel>
</rss>
"""

_SAMPLE_ATOM = """\
<?xml version="1.0" encoding="UTF-8"?>
<feed xmlns="http://www.w3.org/2005/Atom">
  <title>Atom Feed</title>
  <entry>
    <title>Atom Entry</title>
    <summary>An atom feed entry about distributed systems.</summary>
    <link href="https://example.com/atom-entry" />
    <updated>2026-04-01T15:00:00Z</updated>
  </entry>
</feed>
"""


@pytest.fixture()
def connector(tmp_path):
    """NewsRSSConnector with fake config file."""
    import json

    from openjarvis.connectors.news_rss import NewsRSSConnector

    config_path = tmp_path / "news_rss.json"
    config_path.write_text(
        json.dumps(
            {
                "feeds": [
                    {"name": "Test Feed", "url": "https://example.com/rss.xml"},
                ]
            }
        ),
        encoding="utf-8",
    )
    return NewsRSSConnector(
        config_path=str(config_path), capability_policy=_capability("example.com"),
        network_policy=OutboundNetworkPolicy(),
    )


def test_is_connected(connector):
    assert connector.is_connected() is True


def test_is_connected_no_file(tmp_path):
    from openjarvis.connectors.news_rss import NewsRSSConnector

    c = NewsRSSConnector(config_path=str(tmp_path / "missing.json"))
    assert c.is_connected() is False


def test_is_connected_empty_feeds(tmp_path):
    from openjarvis.connectors.news_rss import NewsRSSConnector

    config_path = tmp_path / "news_rss.json"
    config_path.write_text('{"feeds": []}', encoding="utf-8")
    c = NewsRSSConnector(config_path=str(config_path))
    assert c.is_connected() is False


def test_sync_rss_feed(connector):
    """Sync parses RSS XML and returns Documents."""
    with patch(
        "openjarvis.connectors.news_rss._fetch_feed",
        return_value=_SAMPLE_RSS,
    ):
        runs, _ = _approve(_propose(connector))
        docs = list(runs[0].sync())

    assert len(docs) == 3
    assert all(isinstance(d, Document) for d in docs)

    first = docs[0]
    assert first.source == "news_rss"
    assert first.doc_type == "article"
    assert first.title == "Article One"
    assert "AI advancements" in first.content
    assert first.url == "https://example.com/article-one"
    assert first.metadata["feed_name"] == "Test Feed"


def test_sync_atom_feed(tmp_path):
    """Sync parses Atom XML and returns Documents."""
    import json

    from openjarvis.connectors.news_rss import NewsRSSConnector

    config_path = tmp_path / "news_rss.json"
    config_path.write_text(
        json.dumps(
            {
                "feeds": [
                    {"name": "Atom Feed", "url": "https://example.com/atom.xml"},
                ]
            }
        ),
        encoding="utf-8",
    )
    c = NewsRSSConnector(
        config_path=str(config_path), capability_policy=_capability("example.com"),
        network_policy=OutboundNetworkPolicy(),
    )

    with patch(
        "openjarvis.connectors.news_rss._fetch_feed",
        return_value=_SAMPLE_ATOM,
    ):
        runs, _ = _approve(_propose(c))
        docs = list(runs[0].sync())

    assert len(docs) == 1
    assert docs[0].title == "Atom Entry"
    assert "distributed systems" in docs[0].content


def test_sync_filters_by_since(connector):
    """Items older than `since` are excluded when date is parseable."""
    with patch(
        "openjarvis.connectors.news_rss._fetch_feed",
        return_value=_SAMPLE_RSS,
    ):
        # Only items after April 1 12:00 should come through
        runs, _ = _approve(_propose(connector))
        docs = list(runs[0].sync(since=datetime(2026, 4, 1, 11, 0, 0)))

    assert len(docs) == 2
    assert docs[0].title == "Article Two"
    assert docs[1].title == "Article Three"


def test_disconnect(connector):
    connector.disconnect()
    assert connector.is_connected() is False


def test_legacy_feed_cannot_sync_automatically(connector):
    from openjarvis.connectors.scheduler import SyncScheduler

    engine = MagicMock()
    engine.sync.side_effect = lambda source: list(source.sync())
    scheduler = SyncScheduler(engine)
    scheduler.add(connector)
    with patch("socket.getaddrinfo") as dns, patch(
        "openjarvis.connectors.news_rss._request_feed",
    ) as send:
        assert scheduler.run_once() == {}
    dns.assert_not_called()
    send.assert_not_called()


@pytest.mark.parametrize("outcome", ["denied", "expired", "changed", "capability"])
def test_manual_access_requires_current_exact_approval(
    connector, tmp_path, monkeypatch, outcome,
):
    now = time.monotonic()
    monkeypatch.setattr(
        "openjarvis.security.personal.time",
        SimpleNamespace(monotonic=lambda: now, time=time.time),
    )
    manager, registry, request_id, runs, _ = _propose(connector)
    if outcome == "denied":
        manager.cancel(request_id)
        registry.discard(request_id)
    elif outcome == "expired":
        now += manager.ttl_seconds + 1
    elif outcome == "changed":
        (tmp_path / "news_rss.json").write_text(
            '{"feeds":[{"url":"https://example.com/other"}]}', encoding="utf-8",
        )
    else:
        connector._capability_policy.deny("desktop", "web:read")

    with (
        patch("socket.getaddrinfo") as dns,
        patch("openjarvis.connectors.news_rss._request_feed") as send,
        pytest.raises(PolicyDenied),
    ):
        manager.decide(request_id, True)
        registry.execute(request_id, user_id="desktop")
    assert runs == []
    dns.assert_not_called()
    send.assert_not_called()


@pytest.mark.parametrize("reason", ["expiry", "scheduler_denied", "url_changed"])
def test_scheduled_grant_checks_lease_caller_and_exact_url(
    tmp_path, monkeypatch, reason,
):
    from openjarvis.connectors.news_rss import NewsRSSConnector
    from openjarvis.connectors.scheduler import SyncScheduler

    path = tmp_path / "feeds.json"
    capability = _capability("feeds.example", scheduler=True)
    connector = NewsRSSConnector(
        config_path=str(path), capability_policy=capability,
        network_policy=OutboundNetworkPolicy(),
    )
    with patch("socket.getaddrinfo", return_value=[_dns_answer()]):
        _, schedules = _approve(_propose(
            connector, feeds=[{"url": "https://feeds.example/rss?edition=one"}],
            scheduled=True,
        ))
    engine = MagicMock()
    engine.sync.side_effect = lambda source: len(list(source.sync()))
    scheduler = SyncScheduler(engine)
    scheduler.add(schedules[0])
    with patch("openjarvis.connectors.news_rss._fetch_feed", return_value=_SAMPLE_RSS):
        assert scheduler.run_once() == {"news_rss": 3}

    if reason == "expiry":
        now = time.monotonic() + 25 * 3600
        monkeypatch.setattr(
            "openjarvis.connectors.news_rss.time",
            SimpleNamespace(monotonic=lambda: now),
        )
    elif reason == "scheduler_denied":
        capability.deny("rss:scheduler", "web:read")
    else:
        path.write_text(
            '{"feeds":[{"url":"https://feeds.example/rss?edition=two"}]}',
            encoding="utf-8",
        )
    with patch("socket.getaddrinfo") as dns, patch(
        "openjarvis.connectors.news_rss._request_feed",
    ) as send:
        assert scheduler.run_once() == {}
    dns.assert_not_called()
    send.assert_not_called()


def test_schedule_without_scheduler_capability_stops_before_dns(tmp_path):
    from openjarvis.connectors.news_rss import NewsRSSConnector

    path = tmp_path / "feeds.json"
    connector = NewsRSSConnector(
        config_path=str(path), capability_policy=_capability("feeds.example"),
        network_policy=OutboundNetworkPolicy(),
    )
    proposal = _propose(
        connector, feeds=[{"url": "https://feeds.example/rss"}], scheduled=True,
    )
    with (
        patch("socket.getaddrinfo") as dns,
        pytest.raises(PolicyDenied, match="web_read_denied"),
    ):
        _approve(proposal)
    dns.assert_not_called()
    assert not path.exists()
    assert proposal[-1] == []


def test_configure_rejects_private_network_feed(tmp_path):
    from openjarvis.connectors.news_rss import NewsRSSConnector

    connector = NewsRSSConnector(
        config_path=str(tmp_path / "feeds.json"),
        capability_policy=_capability("127.0.0.1"),
    )
    with (
        patch("socket.getaddrinfo", return_value=[_dns_answer("127.0.0.1")]),
        pytest.raises(PolicyDenied, match="not allowed"),
    ):
        _approve(_propose(connector, feeds=[{"url": "http://127.0.0.1:8080/private.xml"}]))
    assert not (tmp_path / "feeds.json").exists()


def test_fetch_feed_rechecks_redirect_target():
    from openjarvis.connectors.news_rss import _fetch_feed

    redirect = MagicMock()
    redirect.status_code = 302
    redirect.headers = {"location": "http://169.254.169.254/latest/meta-data"}

    with (
        patch("socket.getaddrinfo", return_value=[_dns_answer()]) as resolve,
        patch(
            "openjarvis.connectors.news_rss._request_feed",
            return_value=redirect,
        ) as request_feed,
        pytest.raises(ValueError, match="final RSS URL"),
    ):
        _fetch_feed(
            "https://example.com/feed.xml", policy=OutboundNetworkPolicy(),
            check_approval=lambda: None,
        )

    request_feed.assert_called_once()
    resolve.assert_called_once()


def test_fetch_feed_pins_the_verified_address_and_ignores_proxies(monkeypatch):
    from openjarvis.connectors.news_rss import _fetch_feed

    public_answer = [
        (
            socket.AF_INET,
            socket.SOCK_STREAM,
            6,
            "",
            ("93.184.216.34", 80),
        )
    ]
    rebound_private_answer = [
        (
            socket.AF_INET,
            socket.SOCK_STREAM,
            6,
            "",
            ("127.0.0.1", 80),
        )
    ]
    calls: list[dict[str, object]] = []

    class _Response:
        status = 200

        def read(self, _limit):
            return _SAMPLE_RSS.encode()

        def getheaders(self):
            return [("Content-Type", "application/rss+xml; charset=utf-8")]

    class _Connection:
        def __init__(self, host, port, *, pinned_ip, timeout):
            calls.append(
                {
                    "host": host,
                    "port": port,
                    "pinned_ip": pinned_ip,
                    "timeout": timeout,
                }
            )

        def request(self, method, target, *, headers):
            calls[-1].update(method=method, target=target, headers=headers)

        def getresponse(self):
            return _Response()

        def close(self):
            pass

    for name in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "http_proxy"):
        monkeypatch.setenv(name, "http://proxy.example:8000")
    monkeypatch.setenv("NO_PROXY", "")
    with (
        patch(
            "openjarvis.connectors.news_rss.socket.getaddrinfo",
            side_effect=[public_answer, rebound_private_answer],
        ) as resolve,
        patch(
            "openjarvis.connectors.news_rss._PinnedHTTPConnection",
            _Connection,
        ),
    ):
        xml = _fetch_feed(
            "http://feeds.example/rss.xml",
            policy=OutboundNetworkPolicy(request_timeout=7),
            check_approval=lambda: None,
        )

    assert "Test Feed" in xml
    assert resolve.call_count == 1
    assert calls[0]["host"] == "feeds.example"
    assert calls[0]["pinned_ip"] == "93.184.216.34"
    assert calls[0]["timeout"] == 7
    assert calls[0]["headers"]["Host"] == "feeds.example"


def test_fetch_feed_rejects_private_dns_answer():
    from openjarvis.connectors.news_rss import _fetch_feed

    private_answer = [
        (
            socket.AF_INET,
            socket.SOCK_STREAM,
            6,
            "",
            ("127.0.0.1", 80),
        )
    ]
    with (
        patch(
            "openjarvis.connectors.news_rss.socket.getaddrinfo",
            return_value=private_answer,
        ),
        patch("openjarvis.connectors.news_rss._PinnedHTTPConnection") as connection,
        pytest.raises(ValueError, match="Non-public destination"),
    ):
        _fetch_feed(
            "http://feeds.example/rss.xml", policy=OutboundNetworkPolicy(),
            check_approval=lambda: None,
        )

    connection.assert_not_called()


@pytest.mark.parametrize(
    ("url", "answers", "reason", "dns_calls"),
    [
        ("https://user:secrettest@feeds.example/rss", [], "url_credentials", 0),
        ("https://@feeds.example/rss", [], "url_credentials", 0),
        ("https://other.example/rss?key=secrettest", [], "host_not_allowlisted", 0),
        (
            "https://feeds.example/rss?key=secrettest",
            [_dns_answer(), _dns_answer("10.0.0.1")],
            "non_public_ip",
            1,
        ),
    ],
)
def test_fetch_policy_records_denial_before_http(
    tmp_path, url, answers, reason, dns_calls,
):
    from openjarvis.connectors.news_rss import _fetch_feed
    db = tmp_path / "audit.db"
    audit = AuditLogger(db_path=db)
    try:
        policy = OutboundNetworkPolicy(
            search_allowlist=["feeds.example"], audit_logger=audit,
        )
        with (
            patch("socket.getaddrinfo", return_value=answers) as resolve,
            patch("openjarvis.connectors.news_rss._PinnedHTTPSConnection") as connect,
            pytest.raises(ValueError, match="not allowed"),
        ):
            _fetch_feed(url, policy=policy, check_approval=lambda: None)
        assert resolve.call_count == dns_calls
        connect.assert_not_called()
        events = audit.query(event_type="outbound_network_decision")
        assert len(events) == 1
        assert events[0].action_taken == "denied"
        assert json.loads(events[0].content_preview) == {
            "source": "news_rss.fetch", "capability": "web:read", "reason": reason,
        }
    finally:
        audit.close()
    assert b"secrettest" not in db.read_bytes()


def test_configure_and_sync_use_process_policy_and_audit_web_read(
    tmp_path, monkeypatch,
):
    from httpx import Response

    from openjarvis.connectors.news_rss import NewsRSSConnector
    from openjarvis.core.config import JarvisConfig

    config = JarvisConfig()
    db = tmp_path / "audit.db"
    config.security.audit_log_path = str(db)
    config.security.network_allowlist = ["feeds.example"]
    config.security.network_timeout_seconds = 7
    monkeypatch.setattr("openjarvis.connectors.news_rss.load_config", lambda: config)
    path = tmp_path / "feeds.json"
    url = "https://feeds.example/rss?key=secrettest"
    connector = NewsRSSConnector(
        config_path=str(path), capability_policy=_capability("feeds.example"),
    )
    with (
        patch("socket.getaddrinfo", return_value=[_dns_answer()]),
        patch.object(
            OutboundNetworkPolicy, "validate", autospec=True,
            side_effect=OutboundNetworkPolicy.validate,
        ) as validate,
        patch(
            "openjarvis.connectors.news_rss._request_feed",
            return_value=Response(200, text=_SAMPLE_RSS, request=MagicMock()),
        ) as request,
    ):
        _approve(_propose(connector, feeds=[{"url": url}]))
        request.assert_not_called()
        runs, _ = _approve(_propose(connector))
        assert [doc.title for doc in runs[0].sync()][0] == "Article One"

    assert validate.call_count == 2
    for call in validate.call_args_list:
        assert call.kwargs["capability"] == "web:read"
        assert call.kwargs["configured_host"] == "feeds.example"
        assert call.kwargs["allow_external"] is True
    request.assert_called_once()
    assert request.call_args.kwargs["timeout"] == 7
    assert request.call_args.args[1].addresses == ("93.184.216.34",)
    audit = AuditLogger(db_path=db)
    try:
        events = audit.query(event_type="outbound_network_decision")
        assert len(events) == 2
        assert all(event.action_taken == "allowed" for event in events)
        decisions = [json.loads(event.content_preview) for event in events]
        assert {
            (item["source"], item["capability"], item["reason"]) for item in decisions
        } == {
            ("news_rss.configure", "web:read", "policy_allowed"),
            ("news_rss.fetch", "web:read", "policy_allowed"),
        }
        assert audit.verify_chain() == (True, None)
    finally:
        audit.close()
    log_bytes = db.read_bytes()
    assert b"secrettest" not in log_bytes
    assert b"Article One" not in log_bytes


@pytest.mark.parametrize("redirect_host", ["outside.example", "feeds.example"])
def test_redirect_is_denied_before_second_http_and_audited(tmp_path, redirect_host):
    from openjarvis.connectors.news_rss import _fetch_feed

    audit = AuditLogger(db_path=tmp_path / "audit.db")
    try:
        policy = OutboundNetworkPolicy(audit_logger=audit)
        redirect = MagicMock(status_code=302, headers={
            "location": f"https://{redirect_host}/other?key=secrettest",
        })
        with (
            patch("socket.getaddrinfo", return_value=[_dns_answer()]) as resolve,
            patch(
                "openjarvis.connectors.news_rss._request_feed", return_value=redirect,
            ) as request,
            pytest.raises(ValueError, match="final RSS URL"),
        ):
            _fetch_feed(
                "https://feeds.example/rss?key=secrettest", policy=policy,
                check_approval=lambda: None,
            )
        request.assert_called_once()
        resolve.assert_called_once()
        events = audit.query(event_type="outbound_network_decision")
        assert {event.action_taken for event in events} == {"allowed", "denied"}
        assert len(events) == 2
        details = {json.loads(event.content_preview)["reason"] for event in events}
        assert details == {"policy_allowed", "redirect_not_approved"}
    finally:
        audit.close()
    assert b"secrettest" not in (tmp_path / "audit.db").read_bytes()


def test_https_connection_uses_url_hostname_for_tls_sni():
    from openjarvis.connectors.news_rss import _PinnedHTTPSConnection

    raw_socket = MagicMock()
    tls_socket = MagicMock()
    ssl_context = MagicMock()
    ssl_context.wrap_socket.return_value = tls_socket

    with patch(
        "openjarvis.connectors.news_rss.socket.create_connection",
        return_value=raw_socket,
    ) as create_connection:
        connection = _PinnedHTTPSConnection(
            "feeds.example",
            443,
            pinned_ip="93.184.216.34",
            timeout=30.0,
            context=ssl_context,
        )
        connection.connect()

    create_connection.assert_called_once_with(
        ("93.184.216.34", 443),
        30.0,
        None,
    )
    ssl_context.wrap_socket.assert_called_once_with(
        raw_socket,
        server_hostname="feeds.example",
    )
    assert connection.sock is tls_socket


def test_configure_writes_private_atomic_config(tmp_path):
    from openjarvis.connectors.news_rss import NewsRSSConnector

    path = tmp_path / "feeds.json"
    connector = NewsRSSConnector(
        config_path=str(path), capability_policy=_capability("example.com"),
    )
    with patch("socket.getaddrinfo", return_value=[_dns_answer()]):
        _approve(_propose(connector, feeds=[{"url": "https://example.com/feed.xml"}]))

    assert connector.is_connected()
    if os.name != "nt":
        assert stat.S_IMODE(path.stat().st_mode) == 0o600
