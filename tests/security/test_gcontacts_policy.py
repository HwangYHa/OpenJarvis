"""Contacts pagination requires trusted, account-bound read authority."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import httpx
from fastapi import FastAPI
from fastapi.testclient import TestClient

from openjarvis.connectors.gcontacts import GContactsConnector
from openjarvis.security.capabilities import CapabilityPolicy
from openjarvis.security.personal import (
    ApprovalExecutionRegistry,
    ApprovalManager,
    EmergencyStop,
    OutboundNetworkPolicy,
    PolicyDenied,
)
from openjarvis.server.connectors_router import create_connectors_router


class TestContactsReadPolicy(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.creds = Path(self.tmp.name) / "contacts.json"
        self.tokens = {
            "client_id": "client", "refresh_token": "private-refresh",
            "access_token": "private-access",
        }
        self.creds.write_text(json.dumps(self.tokens), encoding="utf-8")
        self.connector = GContactsConnector(credentials_path=str(self.creds))
        self.policy = OutboundNetworkPolicy(search_allowlist=["people.googleapis.com"])
        self.caps = CapabilityPolicy(default_deny=True)
        self.caps.grant("desktop", "web:read", "people.googleapis.com")
        self.stop = EmergencyStop()
        self.connector._oauth_network_policy = self.policy
        self.connector._oauth_capability_policy = self.caps
        self.connector._oauth_emergency_stop = self.stop
        self.manager = ApprovalManager()
        self.registry = ApprovalExecutionRegistry()

    def _approved_run(self):
        runs = []
        request_id = self.connector.request_sync(
            self.manager, self.registry,
            lambda run: runs.append(run) or "started",
        )
        self.manager.decide(request_id, True)
        self.assertTrue(self.registry.execute(request_id, user_id="desktop").success)
        return request_id, runs[0]

    def test_unapproved_cancelled_and_unpermitted_sync_never_read(self):
        with patch.object(self.policy, "request") as outbound:
            with self.assertRaises(PolicyDenied):
                list(self.connector.sync())
            request_id = self.connector.request_sync(
                self.manager, self.registry, lambda run: "started",
            )
            self.manager.cancel(request_id)
            self.registry.discard(request_id)
            self.assertIsNone(self.registry.execute(request_id, user_id="desktop"))

            request_id = self.connector.request_sync(
                self.manager, self.registry, lambda run: "started",
            )
            self.manager.decide(request_id, True)
            self.caps.deny("desktop", "web:read")
            with self.assertRaises(PolicyDenied):
                self.registry.execute(request_id, user_id="desktop")

            request_id = self.connector.request_sync(
                self.manager, self.registry, lambda run: "started",
            )
            self.manager.decide(request_id, True)
            self.stop.activate()
            with self.assertRaises(PolicyDenied):
                self.registry.execute(request_id, user_id="desktop")
        outbound.assert_not_called()

    def test_approved_pagination_rechecks_account_before_each_request(self):
        request_id, run = self._approved_run()
        pages = [
            {"connections": [], "nextPageToken": "next-token"},
            {"connections": []},
        ]

        def response(_method, url, **_kwargs):
            return httpx.Response(
                200, json=pages.pop(0), request=httpx.Request("GET", url),
            )

        with patch.object(self.policy, "request", side_effect=response) as outbound:
            self.assertEqual(list(run.sync()), [])
        self.assertEqual(outbound.call_count, 2)
        self.assertEqual(
            outbound.call_args.kwargs["configured_host"], "people.googleapis.com",
        )
        self.assertEqual(
            outbound.call_args.kwargs["params"]["pageToken"], "next-token",
        )
        self.assertIsNone(self.registry.execute(request_id, user_id="desktop"))

        self.tokens["refresh_token"] = "other-account"
        self.creds.write_text(json.dumps(self.tokens), encoding="utf-8")
        with patch.object(self.policy, "request") as outbound:
            with self.assertRaises(PolicyDenied):
                list(run.sync())
        outbound.assert_not_called()

    def test_rest_sync_only_registers_approval(self):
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
            reply = client.post("/v1/connectors/gcontacts/sync")
        self.assertEqual(reply.status_code, 200)
        self.assertEqual(reply.json()["status"], "pending_approval")
        self.assertTrue(self.manager.is_pending(reply.json()["approval_id"]))
        outbound.assert_not_called()


if __name__ == "__main__":
    unittest.main()
