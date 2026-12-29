"""Gmail's OAuth refresh is bound to the approved account and backend life."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import httpx

from openjarvis.connectors.google_auth import (
    call_with_refresh,
    oauth_refresh_options,
)
from openjarvis.connectors.oauth import refresh_google_token
from openjarvis.security.capabilities import CapabilityPolicy
from openjarvis.security.oauth_refresh import OAuthRefreshLeases
from openjarvis.security.personal import (
    EmergencyStop,
    OutboundNetworkPolicy,
    PolicyDenied,
)

ENDPOINT = "https://oauth2.googleapis.com/token"


class TestOAuthRefresh(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / "google.json"
        self.tokens = {
            "client_id": "client", "client_secret": "secret-client",
            "refresh_token": "secret-refresh", "access_token": "old",
        }
        self.path.write_text(json.dumps(self.tokens), encoding="utf-8")
        self.events = []

        class Audit:
            def log(inner_self, event):
                self.events.append(event)

        self.policy = OutboundNetworkPolicy(
            search_allowlist=["oauth2.googleapis.com"], audit_logger=Audit(),
        )
        self.leases = OAuthRefreshLeases(ttl_seconds=100)
        self.caps = CapabilityPolicy(default_deny=True)
        self.caps.grant("desktop", "connector:oauth", "oauth2.googleapis.com")
        self.stop = EmergencyStop()

    def refresh(self):
        return refresh_google_token(
            str(self.path), network_policy=self.policy,
            refresh_leases=self.leases, capability_policy=self.caps,
            emergency_stop=self.stop,
        )

    def test_missing_lease_does_not_contact_network_and_audits_reason(self):
        with patch.object(self.policy, "request") as outbound:
            with self.assertRaises(PolicyDenied):
                self.refresh()
        outbound.assert_not_called()
        self.assertIn("refresh_lease_invalid", self.events[-1].content_preview)
        self.assertNotIn("secret", self.events[-1].content_preview)

    def test_approved_refresh_uses_policy_and_rotation_does_not_extend_lease(self):
        self.leases.issue(
            "google", ENDPOINT, "client", "secret-refresh", "desktop",
        )
        before = self.leases._leases["google"].expires_at
        response = httpx.Response(
            200, json={
                "access_token": "new", "refresh_token": "rotated-refresh",
            },
            request=httpx.Request("POST", ENDPOINT),
        )
        with patch.object(self.policy, "request", return_value=response) as outbound:
            self.assertEqual(self.refresh(), "new")
        outbound.assert_called_once()
        self.assertEqual(outbound.call_args.kwargs["capability"], "connector:oauth")
        self.assertEqual(outbound.call_args.kwargs["allow_external"], True)
        self.assertEqual(
            json.loads(self.path.read_text())["refresh_token"], "rotated-refresh",
        )
        self.assertEqual(self.leases._leases["google"].expires_at, before)
        self.assertEqual(
            self.leases.require("google", ENDPOINT, "client", "rotated-refresh"),
            "desktop",
        )

    def test_account_change_capability_denial_stop_and_restart_are_closed(self):
        self.leases.issue("google", ENDPOINT, "client", "secret-refresh", "desktop")
        with patch.object(self.policy, "request") as outbound:
            tokens = dict(self.tokens, refresh_token="changed")
            self.path.write_text(json.dumps(tokens), encoding="utf-8")
            with self.assertRaises(PolicyDenied):
                self.refresh()
            self.path.write_text(json.dumps(self.tokens), encoding="utf-8")
            self.caps.deny("desktop", "connector:oauth")
            with self.assertRaises(PolicyDenied):
                self.refresh()
            self.stop.activate()
            with self.assertRaises(PolicyDenied):
                self.refresh()
            self.stop.clear()
            self.leases = OAuthRefreshLeases()
            with self.assertRaises(PolicyDenied):
                self.refresh()
        outbound.assert_not_called()

    def test_shared_google_retry_uses_lease_and_does_not_pass_policy_to_api(self):
        self.leases.issue("google", ENDPOINT, "client", "secret-refresh", "desktop")
        response = httpx.Response(
            200, json={"access_token": "new"},
            request=httpx.Request("POST", ENDPOINT),
        )
        calls = []

        def api(token, *, page_token):
            calls.append((token, page_token))
            if token == "old":
                request = httpx.Request("GET", "https://www.googleapis.com")
                raise httpx.HTTPStatusError(
                    "expired", request=request, response=httpx.Response(
                        401, request=request,
                    ),
                )
            return {"ok": True}

        with patch.object(self.policy, "request", return_value=response) as outbound:
            result = call_with_refresh(
                api, str(self.path), page_token="next",
                network_policy=self.policy, refresh_leases=self.leases,
                capability_policy=self.caps, emergency_stop=self.stop,
            )
        self.assertEqual(result, {"ok": True})
        self.assertEqual(calls, [("old", "next"), ("new", "next")])
        outbound.assert_called_once()

    def test_shared_google_runtime_options_fail_closed_without_lease(self):
        class Connector:
            _oauth_network_policy = self.policy
            _oauth_refresh_leases = self.leases
            _oauth_capability_policy = self.caps
            _oauth_emergency_stop = self.stop

        self.assertEqual(oauth_refresh_options(object()), {})
        self.assertIs(oauth_refresh_options(Connector())["network_policy"], self.policy)

        def api(_token):
            request = httpx.Request("GET", "https://www.googleapis.com")
            raise httpx.HTTPStatusError(
                "expired", request=request,
                response=httpx.Response(401, request=request),
            )

        with patch.object(self.policy, "request") as outbound:
            with self.assertRaises(PolicyDenied):
                call_with_refresh(
                    api, str(self.path), **oauth_refresh_options(Connector()),
                )
        outbound.assert_not_called()


if __name__ == "__main__":
    unittest.main()
