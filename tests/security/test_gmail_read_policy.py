"""Mailbox reads require a trusted account-bound approval on every retry."""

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
from openjarvis.tools.proactive_tools import _exec_email_archive, _exec_email_delete


class TestGmailReadPolicy(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.creds = Path(self.tmp.name) / "gmail.json"
        self.tokens = {
            "client_id": "client", "refresh_token": "private-refresh",
            "access_token": "private-access",
        }
        self.creds.write_text(json.dumps(self.tokens), encoding="utf-8")
        self.connector = GmailConnector(credentials_path=str(self.creds))
        self.policy = OutboundNetworkPolicy(search_allowlist=["gmail.googleapis.com"])
        self.caps = CapabilityPolicy(default_deny=True)
        self.caps.grant("desktop", "web:read", "gmail.googleapis.com")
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

    def test_unapproved_cancelled_and_legacy_writes_never_request(self):
        with (
            patch.object(self.policy, "request") as outbound,
            patch("openjarvis.connectors.gmail.httpx.post") as direct_post,
        ):
            with self.assertRaises(PolicyDenied):
                list(self.connector.sync())
            with self.assertRaises(PolicyDenied):
                self.connector.delete_message("id")
            with self.assertRaises(PolicyDenied):
                self.connector.archive_message("id")
            self.assertFalse(_exec_email_delete({"message_id": "id"})[0])
            self.assertFalse(_exec_email_archive({"message_id": "id"})[0])
            request_id = self.connector.request_sync(
                self.manager, self.registry, lambda run: "started",
            )
            self.manager.cancel(request_id)
            self.registry.discard(request_id)
            self.assertIsNone(self.registry.execute(request_id, user_id="desktop"))
        outbound.assert_not_called()
        direct_post.assert_not_called()

    def test_approved_list_and_message_get_are_pinned_and_one_shot(self):
        request_id, run = self._approved_run()

        def response(_method, url, **_kwargs):
            if url.endswith("/messages"):
                data = {"messages": [{"id": "id/part"}]}
            else:
                data = {"payload": {"headers": [], "body": {}}}
            return httpx.Response(
                200, json=data, request=httpx.Request("GET", url),
            )

        with patch.object(self.policy, "request", side_effect=response) as outbound:
            docs = list(run.sync())
        self.assertEqual(len(docs), 1)
        self.assertEqual(outbound.call_count, 2)
        self.assertIn("id%2Fpart", outbound.call_args.args[1])
        self.assertEqual(
            outbound.call_args.kwargs["configured_host"], "gmail.googleapis.com",
        )
        self.assertIsNone(self.registry.execute(request_id, user_id="desktop"))

        self.tokens["refresh_token"] = "other-account"
        self.creds.write_text(json.dumps(self.tokens), encoding="utf-8")
        with patch.object(self.policy, "request") as outbound:
            with self.assertRaises(PolicyDenied):
                list(run.sync())
        outbound.assert_not_called()

    def test_quota_retry_rechecks_capability_before_second_request(self):
        _, run = self._approved_run()

        def rate_limit(_method, url, **_kwargs):
            return httpx.Response(
                429, json={"error": "quota"}, request=httpx.Request("GET", url),
            )

        with (
            patch.object(self.policy, "request", side_effect=rate_limit) as out,
            patch(
                "openjarvis.connectors.gmail.time.sleep",
                side_effect=lambda _delay: self.caps.deny("desktop", "web:read"),
            ),
        ):
            with self.assertRaises(PolicyDenied):
                list(run.sync())
        self.assertEqual(out.call_count, 1)

    def test_rest_sync_publishes_approval_without_network(self):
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
            reply = client.post("/v1/connectors/gmail/sync")
        self.assertEqual(reply.status_code, 200)
        self.assertEqual(reply.json()["status"], "pending_approval")
        outbound.assert_not_called()


if __name__ == "__main__":
    unittest.main()
