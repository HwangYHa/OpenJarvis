"""Calendar reads require a trusted account-bound approval; writes fail closed."""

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


class TestCalendarReadPolicy(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.creds = Path(self.tmp.name) / "calendar.json"
        self.tokens = {
            "client_id": "client", "refresh_token": "private-refresh",
            "access_token": "private-access",
        }
        self.creds.write_text(json.dumps(self.tokens), encoding="utf-8")
        self.connector = GCalendarConnector(credentials_path=str(self.creds))
        self.policy = OutboundNetworkPolicy(search_allowlist=["www.googleapis.com"])
        self.caps = CapabilityPolicy(default_deny=True)
        self.caps.grant("desktop", "web:read", "www.googleapis.com")
        self.stop = EmergencyStop()
        self.connector._oauth_network_policy = self.policy
        self.connector._oauth_capability_policy = self.caps
        self.connector._oauth_emergency_stop = self.stop
        self.manager = ApprovalManager()
        self.registry = ApprovalExecutionRegistry()

    def _approved_run(self):
        runs = []
        approval_id = self.connector.request_sync(
            self.manager, self.registry,
            lambda run: runs.append(run) or "started",
        )
        self.manager.decide(approval_id, True)
        self.assertTrue(
            self.registry.execute(approval_id, user_id="desktop").success,
        )
        return approval_id, runs[0]

    def test_unapproved_sync_and_invite_updates_never_request(self):
        with (
            patch.object(self.policy, "request") as outbound,
            patch("openjarvis.connectors.gcalendar.httpx.get") as direct_get,
            patch("openjarvis.connectors.gcalendar.httpx.patch") as direct_patch,
        ):
            with self.assertRaises(PolicyDenied):
                list(self.connector.sync())
            with self.assertRaises(PolicyDenied):
                self.connector.accept_event("event")
            with self.assertRaises(PolicyDenied):
                self.connector.decline_event("event")
        outbound.assert_not_called()
        direct_get.assert_not_called()
        direct_patch.assert_not_called()

    def test_approved_lists_use_fixed_host_and_encode_calendar_id(self):
        approval_id, run = self._approved_run()

        def response(_method, url, **_kwargs):
            if url.endswith("/calendarList"):
                data = {"items": [{"id": "owner@example.com"}]}
            else:
                data = {"items": []}
            return httpx.Response(
                200, json=data, request=httpx.Request("GET", url),
            )

        with patch.object(self.policy, "request", side_effect=response) as outbound:
            self.assertEqual(list(run.sync()), [])
        self.assertEqual(outbound.call_count, 2)
        self.assertEqual(
            outbound.call_args.kwargs["configured_host"], "www.googleapis.com",
        )
        self.assertIn("owner%40example.com", outbound.call_args.args[1])
        self.assertIn("timeMin", outbound.call_args.kwargs["params"])
        self.assertIsNone(self.registry.execute(approval_id, user_id="desktop"))

        self.tokens["refresh_token"] = "other-account"
        self.creds.write_text(json.dumps(self.tokens), encoding="utf-8")
        with patch.object(self.policy, "request") as outbound:
            with self.assertRaises(PolicyDenied):
                list(run.sync())
        outbound.assert_not_called()

    def test_cancel_capability_stop_and_rest_registration(self):
        request_id = self.connector.request_sync(
            self.manager, self.registry, lambda run: "started",
        )
        self.manager.cancel(request_id)
        self.registry.discard(request_id)
        self.assertIsNone(self.registry.execute(request_id, user_id="desktop"))

        import openjarvis.server.connectors_router as router_module

        app = FastAPI()
        app.state.approval_manager = self.manager
        app.state.approval_execution_registry = self.registry
        app.state.approval_ui_sessions = object()
        app.include_router(create_connectors_router(
            network_policy=self.policy, capability_policy=self.caps,
            emergency_stop=self.stop,
        ))
        router_module._instances.clear()
        self.addCleanup(router_module._instances.clear)
        with (
            patch.object(router_module, "_ensure_connectors_registered"),
            patch(
                "openjarvis.core.registry.ConnectorRegistry.contains",
                return_value=True,
            ),
            patch(
                "openjarvis.core.registry.ConnectorRegistry.get",
                return_value=lambda: self.connector,
            ),
            patch.object(self.policy, "request") as outbound,
            TestClient(app) as client,
        ):
            reply = client.post("/v1/connectors/gcalendar/sync")
        self.assertEqual(reply.status_code, 200)
        self.assertEqual(reply.json()["status"], "pending_approval")
        outbound.assert_not_called()
        request_id = reply.json()["approval_id"]
        self.manager.decide(request_id, True)
        self.caps.deny("desktop", "web:read")
        with self.assertRaises(PolicyDenied):
            self.registry.execute(request_id, user_id="desktop")
        outbound.assert_not_called()

        request_id = self.connector.request_sync(
            self.manager, self.registry, lambda run: "started",
        )
        self.manager.decide(request_id, True)
        self.stop.activate()
        with self.assertRaises(PolicyDenied):
            self.registry.execute(request_id, user_id="desktop")
        outbound.assert_not_called()


if __name__ == "__main__":
    unittest.main()
