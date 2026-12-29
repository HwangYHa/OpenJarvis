"""Outbound transport tests that never contact the network."""

from __future__ import annotations

import json
import os
import socket
import unittest
from unittest.mock import patch

from openjarvis.security.personal import OutboundNetworkPolicy, PolicyDenied


class _Response:
    status = 200

    def read(self, _limit):
        return b'{"access_token":"private"}'

    def getheaders(self):
        return [("Content-Type", "application/json")]


class _Connection:
    calls = []

    def __init__(self, host, port, *, pinned_ip, timeout):
        self.calls.append((host, port, pinned_ip, timeout))

    def request(self, method, target, body=None, headers=None):
        self.calls.append((method, target, body, headers))

    def getresponse(self):
        return _Response()

    def close(self):
        pass


class TestOutboundRequest(unittest.TestCase):
    def setUp(self):
        _Connection.calls.clear()
        self.policy = OutboundNetworkPolicy(search_allowlist=["oauth.example"])

    def test_rejects_unapproved_and_unlisted_before_connect(self):
        with patch("openjarvis.security.personal._PinnedHTTPSConnection", _Connection):
            with self.assertRaises(PolicyDenied):
                self.policy.request(
                    "POST", "https://oauth.example/token", capability="web:read"
                )
            with self.assertRaises(PolicyDenied):
                self.policy.request(
                    "POST", "https://other.example/token", capability="web:read",
                    allow_external=True,
                )
        self.assertEqual(_Connection.calls, [])

    def test_rejects_credentials_and_private_dns_before_connect(self):
        with patch("openjarvis.security.personal._PinnedHTTPSConnection", _Connection):
            with self.assertRaises(PolicyDenied):
                self.policy.request(
                    "POST", "https://user:pass@oauth.example/token",
                    capability="web:read", allow_external=True,
                )
            with patch.object(socket, "getaddrinfo", return_value=[
                (None, None, None, None, ("10.0.0.3", 443)),
            ]):
                with self.assertRaises(PolicyDenied):
                    self.policy.request(
                        "POST", "https://oauth.example/token",
                        capability="web:read", allow_external=True,
                    )
        self.assertEqual(_Connection.calls, [])

    def test_uses_pinned_address_and_ignores_proxy_environment(self):
        with (
            patch.dict(os.environ, {"HTTPS_PROXY": "http://proxy.invalid:8080"}),
            patch.object(socket, "getaddrinfo", return_value=[
                (None, None, None, None, ("8.8.8.8", 443)),
            ]),
            patch("openjarvis.security.personal._PinnedHTTPSConnection", _Connection),
        ):
            response = self.policy.request(
                "POST", "https://oauth.example/token", capability="web:read",
                allow_external=True, data={"code": "test"},
            )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(_Connection.calls[0][:3], ("oauth.example", 443, "8.8.8.8"))
        self.assertEqual(_Connection.calls[1][2], b"code=test")

    def test_get_query_params_use_pinned_connection(self):
        with (
            patch.object(socket, "getaddrinfo", return_value=[
                (None, None, None, None, ("8.8.8.8", 443)),
            ]),
            patch("openjarvis.security.personal._PinnedHTTPSConnection", _Connection),
        ):
            self.policy.request(
                "GET", "https://oauth.example/tasks", capability="web:read",
                allow_external=True, params={"updatedMin": "2026-12-27T00:00:00Z"},
            )
        self.assertEqual(_Connection.calls[0][:3], ("oauth.example", 443, "8.8.8.8"))
        self.assertIn("updatedMin=2026-12-27T00%3A00%3A00Z", _Connection.calls[1][1])

    def test_write_json_uses_pinned_connection(self):
        with (
            patch.object(socket, "getaddrinfo", return_value=[
                (None, None, None, None, ("8.8.8.8", 443)),
            ]),
            patch("openjarvis.security.personal._PinnedHTTPSConnection", _Connection),
        ):
            self.policy.request(
                "PATCH", "https://oauth.example/event", capability="web:write",
                allow_external=True, json={"attendees": [{"email": "private"}]},
            )
        self.assertEqual(_Connection.calls[0][:3], ("oauth.example", 443, "8.8.8.8"))
        self.assertEqual(
            json.loads(_Connection.calls[1][2]),
            {"attendees": [{"email": "private"}]},
        )
        self.assertEqual(
            _Connection.calls[1][3]["Content-Type"], "application/json",
        )

    def test_redirect_does_not_forward_form_or_authorization(self):
        class Redirect(_Response):
            status = 302

            def getheaders(self):
                return [("Location", "https://other.example/token")]

        with (
            patch.object(socket, "getaddrinfo", return_value=[
                (None, None, None, None, ("8.8.8.8", 443)),
            ]),
            patch("openjarvis.security.personal._PinnedHTTPSConnection", _Connection),
            patch.object(_Connection, "getresponse", return_value=Redirect()),
        ):
            with self.assertRaises(PolicyDenied):
                self.policy.request(
                    "POST", "https://oauth.example/token", capability="web:read",
                    allow_external=True, data={"code": "secret"},
                    headers={"Authorization": "Basic secret"},
                )
        self.assertEqual(len(_Connection.calls), 2)

    def test_structured_audit_omits_token_url_query_and_body(self):
        class Audit:
            events = []

            def log(self, event):
                self.events.append(event)

        audit = Audit()
        policy = OutboundNetworkPolicy(
            search_allowlist=["oauth.example"], audit_logger=audit,
        )
        with self.assertRaises(PolicyDenied):
            policy.request(
                "POST", "https://user:secret@oauth.example/token?code=private",
                capability="web:read", allow_external=True,
                audit_source="oauth.exchange", data={"client_secret": "private"},
            )
        self.assertEqual(len(audit.events), 1)
        event = audit.events[0]
        self.assertEqual(event.action_taken, "denied")
        self.assertEqual(
            json.loads(event.content_preview),
            {
                "source": "oauth.exchange", "capability": "web:read",
                "reason": "url_credentials",
            },
        )


if __name__ == "__main__":
    unittest.main()
