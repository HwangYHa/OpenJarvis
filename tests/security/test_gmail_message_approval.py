"""Gmail archive/trash require exact trusted one-shot approval."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import httpx
from fastapi import FastAPI
from fastapi.testclient import TestClient

from openjarvis.connectors.gmail import GmailConnector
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


class _TrustedSessions:
    def authorize(self, **_kwargs):
        return "desktop"


class TestGmailMessageApproval(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.creds = Path(self.tmp.name) / "gmail.json"
        self.tokens = {
            "client_id": "client", "client_secret": "private-secret",
            "refresh_token": "private-refresh", "access_token": "private-access",
        }
        self.creds.write_text(json.dumps(self.tokens), encoding="utf-8")
        self.connector = GmailConnector(credentials_path=str(self.creds))
        self.policy = OutboundNetworkPolicy(search_allowlist=["gmail.googleapis.com"])
        self.caps = CapabilityPolicy(default_deny=True)
        self.caps.grant("desktop", "web:write", "gmail.googleapis.com")
        self.stop = EmergencyStop()
        self.connector._oauth_network_policy = self.policy
        self.connector._oauth_capability_policy = self.caps
        self.connector._oauth_emergency_stop = self.stop
        self.manager = ApprovalManager()
        self.registry = ApprovalExecutionRegistry()

    def request(self, action="archive", msg_id="id-1"):
        return self.connector.request_message_action(
            self.manager, self.registry, action=action, msg_id=msg_id,
        )

    def test_cancel_invalid_account_change_and_stop_never_send(self):
        with patch.object(self.policy, "request") as outbound:
            with self.assertRaises(PolicyDenied):
                self.request(action="other")
            with self.assertRaises(PolicyDenied):
                self.request(msg_id="id/../other")
            request_id = self.request()
            self.manager.cancel(request_id)
            self.registry.discard(request_id)
            self.assertIsNone(self.registry.execute(request_id, user_id="desktop"))

            request_id = self.request()
            self.manager.decide(request_id, True)
            self.tokens["refresh_token"] = "other-account"
            self.creds.write_text(json.dumps(self.tokens), encoding="utf-8")
            with self.assertRaises(PolicyDenied):
                self.registry.execute(request_id, user_id="desktop")
            self.tokens["refresh_token"] = "private-refresh"
            self.creds.write_text(json.dumps(self.tokens), encoding="utf-8")

            request_id = self.request()
            self.manager.decide(request_id, True)
            self.stop.activate()
            with self.assertRaises(PolicyDenied):
                self.registry.execute(request_id, user_id="desktop")
        outbound.assert_not_called()

    def test_archive_and_trash_are_exactly_one_pinned_post_each(self):
        sent = []

        def response(method, url, **kwargs):
            sent.append((method, url, kwargs))
            return httpx.Response(200, json={}, request=httpx.Request(method, url))

        with patch.object(self.policy, "request", side_effect=response):
            for action in ("archive", "trash"):
                request_id = self.request(action=action)
                self.manager.decide(request_id, True)
                result = self.registry.execute(request_id, user_id="desktop")
                self.assertTrue(result.success)
                self.assertIsNone(
                    self.registry.execute(request_id, user_id="desktop"),
                )
        self.assertEqual(len(sent), 2)
        for method, url, kwargs in sent:
            self.assertEqual(method, "POST")
            self.assertEqual(kwargs["capability"], "web:write")
            self.assertEqual(kwargs["configured_host"], "gmail.googleapis.com")
            self.assertIn("/messages/id-1/", url)
        self.assertEqual(sent[0][2]["json"], {"removeLabelIds": ["INBOX"]})
        self.assertEqual(sent[0][1].split("/")[-1], "modify")
        self.assertEqual(sent[1][1].split("/")[-1], "trash")

    def test_capability_denial_before_post(self):
        request_id = self.request()
        self.manager.decide(request_id, True)
        self.caps.deny("desktop", "web:write")
        with patch.object(self.policy, "request") as outbound:
            with self.assertRaises(PolicyDenied):
                self.registry.execute(request_id, user_id="desktop")
        outbound.assert_not_called()

    def test_rest_publishes_approval_then_deny_does_not_post(self):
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
            reply = client.post("/v1/connectors/gmail/messages/action", json={
                "action": "archive", "message_id": "id-1",
            })
            self.assertEqual(reply.status_code, 200)
            self.assertEqual(reply.json()["status"], "pending_approval")
            denied = client.post(
                f"/v1/security/approvals/{reply.json()['approval_id']}/deny",
            )
            self.assertEqual(denied.status_code, 200)
        outbound.assert_not_called()


if __name__ == "__main__":
    unittest.main()
