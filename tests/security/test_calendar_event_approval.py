"""A Calendar event mutation needs one exact trusted Desktop decision."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import httpx
from fastapi import FastAPI
from fastapi.testclient import TestClient

from openjarvis.connectors.gcalendar import GCalendarConnector
from openjarvis.security.capabilities import CapabilityPolicy
from openjarvis.security.personal import (
    ApprovalExecutionRegistry,
    ApprovalManager,
    EmergencyStop,
    OutboundNetworkPolicy,
    PolicyDenied,
)
from openjarvis.server.connectors_router import create_connectors_router
from openjarvis.server.security_approval_routes import router as approval_router
from openjarvis.tools.proactive_tools import _exec_calendar_accept


class _TrustedSessions:
    def authorize(self, **_kwargs):
        return "desktop"


class TestCalendarEventApproval(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.creds = Path(self.tmp.name) / "calendar.json"
        self.tokens = {
            "client_id": "client", "client_secret": "private-secret",
            "refresh_token": "private-refresh", "access_token": "private-access",
        }
        self.creds.write_text(json.dumps(self.tokens), encoding="utf-8")
        self.connector = GCalendarConnector(credentials_path=str(self.creds))
        self.policy = OutboundNetworkPolicy(search_allowlist=["www.googleapis.com"])
        self.caps = CapabilityPolicy(default_deny=True)
        self.caps.grant("desktop", "web:read", "www.googleapis.com")
        self.caps.grant("desktop", "web:write", "www.googleapis.com")
        self.stop = EmergencyStop()
        self.connector._oauth_network_policy = self.policy
        self.connector._oauth_capability_policy = self.caps
        self.connector._oauth_emergency_stop = self.stop
        self.manager = ApprovalManager()
        self.registry = ApprovalExecutionRegistry()

    def request(self, decision="accept"):
        return self.connector.request_event_response(
            self.manager, self.registry, decision=decision,
            calendar_id="owner@example.com", event_id="id/part",
        )

    def test_untrusted_proactive_and_invalid_or_cancelled_request_never_send(self):
        with (
            patch.object(self.policy, "request") as outbound,
            patch("openjarvis.connectors.gcalendar.httpx.patch") as direct,
        ):
            self.assertFalse(_exec_calendar_accept({"event_id": "id"})[0])
            with self.assertRaises(PolicyDenied):
                self.connector.accept_event("id")
            with self.assertRaises(PolicyDenied):
                self.connector.request_event_response(
                    self.manager, self.registry, decision="maybe",
                    event_id="id",
                )
            request_id = self.request()
            self.manager.cancel(request_id)
            self.registry.discard(request_id)
            self.assertIsNone(self.registry.execute(request_id, user_id="desktop"))
        outbound.assert_not_called()
        direct.assert_not_called()

    def test_one_approved_response_uses_etag_and_cannot_replay(self):
        request_id = self.request("decline")
        self.manager.decide(request_id, True)

        def response(method, url, **kwargs):
            if method == "GET":
                return httpx.Response(
                    200, json={
                        "etag": '"revision-1"',
                        "attendees": [
                            {"email": "owner@example.com", "self": True},
                            {"email": "other@example.com"},
                        ],
                    }, request=httpx.Request(method, url),
                )
            self.assertEqual(method, "PATCH")
            self.assertEqual(kwargs["capability"], "web:write")
            self.assertEqual(kwargs["headers"]["If-Match"], '"revision-1"')
            self.assertEqual(
                kwargs["json"]["attendees"][0]["responseStatus"], "declined",
            )
            return httpx.Response(
                200, json={}, request=httpx.Request(method, url),
            )

        with patch.object(self.policy, "request", side_effect=response) as outbound:
            result = self.registry.execute(request_id, user_id="desktop")
            self.assertTrue(result.success)
            self.assertIsNone(self.registry.execute(request_id, user_id="desktop"))
        self.assertEqual(outbound.call_count, 2)
        self.assertIn("owner%40example.com", outbound.call_args.args[1])
        self.assertIn("id%2Fpart", outbound.call_args.args[1])

    def test_missing_self_capability_and_emergency_stop_block_patch(self):
        request_id = self.request()
        self.manager.decide(request_id, True)

        def missing_attendee(method, url, **_kwargs):
            return httpx.Response(
                200, json={"etag": '"revision-1"', "attendees": []},
                request=httpx.Request(method, url),
            )

        with patch.object(self.policy, "request", side_effect=missing_attendee) as out:
            with self.assertRaises(PolicyDenied):
                self.registry.execute(request_id, user_id="desktop")
        self.assertEqual(out.call_count, 1)

        request_id = self.request()
        self.manager.decide(request_id, True)
        self.caps.deny("desktop", "web:write")
        with patch.object(self.policy, "request") as outbound:
            with self.assertRaises(PolicyDenied):
                self.registry.execute(request_id, user_id="desktop")
        outbound.assert_not_called()

        request_id = self.request()
        self.manager.decide(request_id, True)
        self.stop.activate()
        with patch.object(self.policy, "request") as outbound:
            with self.assertRaises(PolicyDenied):
                self.registry.execute(request_id, user_id="desktop")
        outbound.assert_not_called()

    def test_rest_publishes_metadata_only_and_requires_trusted_approval(self):
        import openjarvis.server.connectors_router as router_module

        app = FastAPI()
        app.state.approval_manager = self.manager
        app.state.approval_execution_registry = self.registry
        app.state.approval_ui_sessions = _TrustedSessions()
        app.include_router(create_connectors_router(
            network_policy=self.policy, capability_policy=self.caps,
            emergency_stop=self.stop,
        ))
        app.include_router(approval_router)
        router_module._instances.clear()
        self.addCleanup(router_module._instances.clear)
        with (
            patch.object(router_module, "_ensure_connectors_registered"),
            patch(
                "openjarvis.core.registry.ConnectorRegistry.get",
                return_value=lambda: self.connector,
            ),
            patch.object(self.policy, "request") as outbound,
            TestClient(app) as client,
        ):
            resp = client.post("/v1/connectors/gcalendar/events/respond", json={
                "decision": "accept", "calendar_id": "primary", "event_id": "id",
            })
            self.assertEqual(resp.status_code, 200)
            self.assertEqual(resp.json()["status"], "pending_approval")
            request_id = resp.json()["approval_id"]
            denied = client.post(f"/v1/security/approvals/{request_id}/deny")
            self.assertEqual(denied.status_code, 200)
        outbound.assert_not_called()


if __name__ == "__main__":
    unittest.main()
