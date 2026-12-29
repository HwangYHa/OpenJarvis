"""Google Tasks reads require one trusted, account-bound sync approval."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import httpx
from fastapi import FastAPI
from fastapi.testclient import TestClient

from openjarvis.connectors.google_tasks import GoogleTasksConnector
from openjarvis.security.capabilities import CapabilityPolicy
from openjarvis.security.personal import (
    ApprovalExecutionRegistry,
    ApprovalManager,
    EmergencyStop,
    OutboundNetworkPolicy,
    PolicyDenied,
)
from openjarvis.server.connectors_router import create_connectors_router


class TestGoogleTasksReadPolicy(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.creds = Path(self.tmp.name) / "google_tasks.json"
        self.tokens = {
            "client_id": "client", "refresh_token": "private-refresh",
            "access_token": "private-access",
        }
        self.creds.write_text(json.dumps(self.tokens), encoding="utf-8")
        self.connector = GoogleTasksConnector(credentials_path=str(self.creds))
        self.policy = OutboundNetworkPolicy(search_allowlist=["tasks.googleapis.com"])
        self.caps = CapabilityPolicy(default_deny=True)
        self.caps.grant("desktop", "web:read", "tasks.googleapis.com")
        self.stop = EmergencyStop()
        self.connector._oauth_network_policy = self.policy
        self.connector._oauth_capability_policy = self.caps
        self.connector._oauth_emergency_stop = self.stop
        self.manager = ApprovalManager()
        self.registry = ApprovalExecutionRegistry()

    def test_unapproved_sync_and_cancel_never_read(self):
        with patch.object(self.policy, "request") as outbound:
            with self.assertRaises(PolicyDenied):
                list(self.connector.sync())
            started = []
            request_id = self.connector.request_sync(
                self.manager, self.registry, lambda run: started.append(run),
            )
            self.assertTrue(self.manager.is_pending(request_id))
            self.manager.cancel(request_id)
            self.registry.discard(request_id)
            self.assertIsNone(self.registry.execute(request_id, user_id="desktop"))
            self.assertEqual(started, [])
        outbound.assert_not_called()

    def test_approved_run_reads_only_fixed_host_and_rechecks_account(self):
        runs = []

        def start(run):
            runs.append(run)
            return "started"

        request_id = self.connector.request_sync(self.manager, self.registry, start)
        self.manager.decide(request_id, True)
        result = self.registry.execute(request_id, user_id="desktop")
        self.assertTrue(result.success)
        self.assertEqual(len(runs), 1)
        responses = [
            {"items": [{"id": "a/b", "title": "List"}]},
            {"items": []},
        ]

        def response(_method, url, **_kwargs):
            return httpx.Response(
                200, json=responses.pop(0), request=httpx.Request("GET", url),
            )

        with patch.object(self.policy, "request", side_effect=response) as outbound:
            self.assertEqual(list(runs[0].sync()), [])
            self.assertEqual(outbound.call_count, 2)
            self.assertIn("lists/a%2Fb/tasks", outbound.call_args.args[1])
            self.assertEqual(outbound.call_args.kwargs["capability"], "web:read")
            self.assertEqual(outbound.call_args.kwargs["allow_external"], True)
        self.assertIsNone(self.registry.execute(request_id, user_id="desktop"))
        self.tokens["refresh_token"] = "changed"
        self.creds.write_text(json.dumps(self.tokens), encoding="utf-8")
        with patch.object(self.policy, "request") as outbound:
            with self.assertRaises(PolicyDenied):
                list(runs[0].sync())
        outbound.assert_not_called()

    def test_capability_and_emergency_stop_block_before_request(self):
        runs = []
        request_id = self.connector.request_sync(
            self.manager, self.registry,
            lambda run: runs.append(run) or "started",
        )
        self.manager.decide(request_id, True)
        self.caps.deny("desktop", "web:read")
        with patch.object(self.policy, "request") as outbound:
            with self.assertRaises(PolicyDenied):
                self.registry.execute(request_id, user_id="desktop")
        outbound.assert_not_called()
        self.assertEqual(runs, [])

        request_id = self.connector.request_sync(
            self.manager, self.registry,
            lambda run: runs.append(run) or "started",
        )
        self.manager.decide(request_id, True)
        self.stop.activate()
        with patch.object(self.policy, "request") as outbound:
            with self.assertRaises(PolicyDenied):
                self.registry.execute(request_id, user_id="desktop")
        outbound.assert_not_called()

    def test_secured_rest_sync_publishes_approval_without_network(self):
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
            reply = client.post("/v1/connectors/google_tasks/sync")
        self.assertEqual(reply.status_code, 200)
        self.assertEqual(reply.json()["status"], "pending_approval")
        self.assertEqual(len(self.manager.pending()), 1)
        outbound.assert_not_called()


if __name__ == "__main__":
    unittest.main()
