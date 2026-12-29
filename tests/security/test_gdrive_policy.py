"""Drive sync never reaches an external API without trusted read authority."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import httpx
from fastapi import FastAPI
from fastapi.testclient import TestClient

from openjarvis.connectors.gdrive import GDriveConnector
from openjarvis.security.capabilities import CapabilityPolicy
from openjarvis.security.personal import (
    ApprovalExecutionRegistry,
    ApprovalManager,
    EmergencyStop,
    OutboundNetworkPolicy,
    PolicyDenied,
)
from openjarvis.server.connectors_router import create_connectors_router


class TestDriveReadPolicy(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.creds = Path(self.tmp.name) / "drive.json"
        self.tokens = {
            "client_id": "client",
            "refresh_token": "private-refresh",
            "access_token": "private-access",
        }
        self.creds.write_text(json.dumps(self.tokens), encoding="utf-8")
        self.connector = GDriveConnector(credentials_path=str(self.creds))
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
        request_id = self.connector.request_sync(
            self.manager,
            self.registry,
            lambda run: runs.append(run) or "started",
        )
        self.manager.decide(request_id, True)
        self.assertTrue(self.registry.execute(request_id, user_id="desktop").success)
        return request_id, runs[0]

    def test_unapproved_and_cancelled_sync_never_request(self):
        with patch.object(self.policy, "request") as outbound:
            with self.assertRaises(PolicyDenied):
                list(self.connector.sync())
            request_id = self.connector.request_sync(
                self.manager,
                self.registry,
                lambda run: "started",
            )
            self.manager.cancel(request_id)
            self.registry.discard(request_id)
            self.assertIsNone(self.registry.execute(request_id, user_id="desktop"))
        outbound.assert_not_called()

    def test_approved_list_export_and_replay_bound_to_account(self):
        request_id, run = self._approved_run()

        def response(_method, url, **_kwargs):
            if url.endswith("/export"):
                return httpx.Response(
                    200,
                    text="private document",
                    request=httpx.Request("GET", url),
                )
            return httpx.Response(
                200,
                json={
                    "files": [
                        {
                            "id": "id/part",
                            "name": "Document",
                            "mimeType": "application/vnd.google-apps.document",
                        }
                    ]
                },
                request=httpx.Request("GET", url),
            )

        with patch.object(self.policy, "request", side_effect=response) as outbound:
            docs = list(run.sync())
        self.assertEqual(docs[0].content, "private document")
        self.assertEqual(outbound.call_count, 2)
        self.assertEqual(
            outbound.call_args.kwargs["configured_host"], "www.googleapis.com"
        )
        self.assertIn("/files/id%2Fpart/export", outbound.call_args.args[1])
        self.assertIsNone(self.registry.execute(request_id, user_id="desktop"))

        self.tokens["refresh_token"] = "another account"
        self.creds.write_text(json.dumps(self.tokens), encoding="utf-8")
        with patch.object(self.policy, "request") as outbound:
            with self.assertRaises(PolicyDenied):
                list(run.sync())
        outbound.assert_not_called()

    def test_policy_denied_during_export_is_not_hidden(self):
        _, run = self._approved_run()

        def response(_method, url, **_kwargs):
            if url.endswith("/export"):
                raise PolicyDenied("export denied")
            return httpx.Response(
                200,
                json={
                    "files": [
                        {
                            "id": "id",
                            "mimeType": "application/vnd.google-apps.document",
                        }
                    ]
                },
                request=httpx.Request("GET", url),
            )

        with patch.object(self.policy, "request", side_effect=response):
            with self.assertRaises(PolicyDenied):
                list(run.sync())

    def test_capability_stop_and_rest_approval_registration(self):
        app = FastAPI()
        app.state.approval_manager = self.manager
        app.state.approval_execution_registry = self.registry
        app.state.approval_ui_sessions = object()
        app.include_router(
            create_connectors_router(
                network_policy=self.policy,
                capability_policy=self.caps,
                emergency_stop=self.stop,
            )
        )
        import openjarvis.server.connectors_router as router_module

        router_module._instances.clear()
        self.addCleanup(router_module._instances.clear)
        with (
            patch.object(router_module, "_ensure_connectors_registered"),
            patch(
                "openjarvis.core.registry.ConnectorRegistry.contains", return_value=True
            ),
            patch(
                "openjarvis.core.registry.ConnectorRegistry.get",
                return_value=lambda: self.connector,
            ),
            patch.object(self.policy, "request") as outbound,
            TestClient(app) as client,
        ):
            reply = client.post("/v1/connectors/gdrive/sync")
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
            self.manager,
            self.registry,
            lambda run: "started",
        )
        self.manager.decide(request_id, True)
        self.stop.activate()
        with self.assertRaises(PolicyDenied):
            self.registry.execute(request_id, user_id="desktop")
        outbound.assert_not_called()


if __name__ == "__main__":
    unittest.main()
