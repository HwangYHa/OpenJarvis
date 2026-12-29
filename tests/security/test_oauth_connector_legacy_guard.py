"""Protected Spotify/Strava REST cannot invoke legacy direct HTTP paths."""

from __future__ import annotations

import unittest
from unittest.mock import MagicMock, patch

from fastapi import FastAPI
from fastapi.testclient import TestClient

from openjarvis.security.personal import OutboundNetworkPolicy
from openjarvis.server import connectors_router as router_module


class LegacyOAuthConnectorGuardTests(unittest.TestCase):
    def setUp(self):
        self.audit = MagicMock()
        self.policy = OutboundNetworkPolicy(audit_logger=self.audit)
        self.app = FastAPI()
        self.app.include_router(
            router_module.create_connectors_router(network_policy=self.policy)
        )
        self.client = TestClient(self.app)
        self.instances = {}
        for connector_id in ("spotify", "strava"):
            instance = MagicMock()
            instance.auth_type = "oauth"
            instance.is_connected.return_value = True
            self.instances[connector_id] = instance
        router_module._instances.update(self.instances)
        self.addCleanup(router_module._instances.clear)
        guards = (
            patch.object(router_module, "_ensure_connectors_registered"),
            patch(
                "openjarvis.core.registry.ConnectorRegistry.contains",
                return_value=True,
            ),
        )
        for guard in guards:
            guard.start()
            self.addCleanup(guard.stop)

    def test_pasted_code_and_token_never_exchange(self):
        for connector_id, instance in self.instances.items():
            for payload in ({"code": "private-code"}, {"token": "private-token"}):
                with self.subTest(connector=connector_id, payload=payload):
                    response = self.client.post(
                        f"/v1/connectors/{connector_id}/connect", json=payload
                    )
                    self.assertEqual(response.status_code, 403)
                    instance.handle_callback.assert_not_called()
                    instance.sync.assert_not_called()

        self.assertEqual(self.audit.log.call_count, 4)
        for entry in self.audit.log.call_args_list:
            preview = entry.args[0].content_preview
            self.assertIn("trusted_callback_required", preview)
            self.assertNotIn("private-", preview)

    def test_manual_sync_never_starts_background_http(self):
        for connector_id, instance in self.instances.items():
            with self.subTest(connector=connector_id):
                response = self.client.post(f"/v1/connectors/{connector_id}/sync")
                self.assertEqual(response.status_code, 503)
                instance.sync.assert_not_called()

        self.assertEqual(self.audit.log.call_count, 2)
        self.assertTrue(
            all(
                "approval_bridge_unavailable" in entry.args[0].content_preview
                for entry in self.audit.log.call_args_list
            )
        )


if __name__ == "__main__":
    unittest.main()
