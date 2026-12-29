"""Hermetic OAuth callback approval boundary."""

from __future__ import annotations

import unittest
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

import httpx
from fastapi import FastAPI
from fastapi.testclient import TestClient

from openjarvis.security.capabilities import CapabilityPolicy
from openjarvis.security.personal import (
    ApprovalExecutionRegistry,
    ApprovalManager,
    EmergencyStop,
    OutboundNetworkPolicy,
)
from openjarvis.server.connectors_router import create_connectors_router
from openjarvis.server.security_approval_routes import router as approval_router


class _Sessions:
    def authorize(self, *, session_id, token, csrf_token):
        if (session_id, token, csrf_token) != ("sid", "token", "csrf"):
            raise PermissionError("Invalid desktop session")
        return "desktop"


class TestOAuthCallbackPolicy(unittest.TestCase):
    def setUp(self):
        self.policy = OutboundNetworkPolicy(search_allowlist=["oauth2.googleapis.com"])
        self.caps = CapabilityPolicy(default_deny=True)
        self.caps.grant("desktop", "connector:oauth", "oauth2.googleapis.com")
        self.app = FastAPI()
        self.app.state.approval_manager = ApprovalManager()
        self.app.state.approval_execution_registry = ApprovalExecutionRegistry()
        self.app.state.approval_ui_sessions = _Sessions()
        self.app.include_router(create_connectors_router(
            network_policy=self.policy, capability_policy=self.caps,
            emergency_stop=EmergencyStop(),
        ))
        self.app.include_router(approval_router)
        self.client = TestClient(self.app, base_url="http://127.0.0.1:8001")
        self.guards = (
            patch("openjarvis.server.connectors_router._ensure_connectors_registered"),
            patch(
                "openjarvis.core.registry.ConnectorRegistry.contains",
                return_value=True,
            ),
            patch(
                "openjarvis.connectors.oauth.get_client_credentials",
                return_value=("client-id", "private-client-secret"),
            ),
        )
        for guard in self.guards:
            guard.start()
            self.addCleanup(guard.stop)

    def _callback(self):
        start = self.client.get(
            "/v1/connectors/gdrive/oauth/start", follow_redirects=False,
        )
        self.assertEqual(start.status_code, 307)
        state = parse_qs(urlsplit(start.headers["location"]).query)["state"][0]
        return self.client.get(
            "/v1/connectors/gdrive/oauth/callback",
            params={"state": state, "code": "private-authorization-code"},
        )

    def test_exchange_only_after_trusted_approval_and_no_replay(self):
        response = httpx.Response(
            200, json={"access_token": "private-access-token"},
            request=httpx.Request("POST", "https://oauth2.googleapis.com/token"),
        )
        with (
            patch.object(self.policy, "request", return_value=response) as outbound,
            patch("openjarvis.connectors.oauth.save_tokens") as save,
        ):
            callback = self._callback()
            self.assertEqual(callback.status_code, 202)
            self.assertNotIn("private-authorization-code", callback.text)
            outbound.assert_not_called()
            save.assert_not_called()
            req = self.app.state.approval_manager.pending()[0]
            headers = {
                "x-approval-session": "sid", "x-approval-token": "token",
                "x-approval-csrf": "csrf",
            }
            approved = self.client.post(
                f"/v1/security/approvals/{req.id}/approve", headers=headers,
            )
            self.assertEqual(approved.status_code, 200)
            self.assertEqual(approved.json()["status"], "completed")
            outbound.assert_called_once()
            self.assertEqual(outbound.call_args.kwargs["capability"], "connector:oauth")
            self.assertEqual(outbound.call_args.kwargs["allow_external"], True)
            self.assertTrue(save.called)
            replay = self.client.post(
                f"/v1/security/approvals/{req.id}/approve", headers=headers,
            )
            self.assertEqual(replay.status_code, 409)
            outbound.assert_called_once()

    def test_missing_state_and_missing_capability_never_request(self):
        with patch.object(self.policy, "request") as outbound:
            missing = self.client.get(
                "/v1/connectors/gdrive/oauth/callback?code=private",
            )
            self.assertEqual(missing.status_code, 403)
            self.caps.deny("desktop", "connector:oauth")
            callback = self._callback()
            self.assertEqual(callback.status_code, 202)
            req = self.app.state.approval_manager.pending()[0]
            decision = self.client.post(
                f"/v1/security/approvals/{req.id}/approve",
                headers={
                    "x-approval-session": "sid", "x-approval-token": "token",
                    "x-approval-csrf": "csrf",
                },
            )
            self.assertEqual(decision.status_code, 409)
            outbound.assert_not_called()


if __name__ == "__main__":
    unittest.main()
