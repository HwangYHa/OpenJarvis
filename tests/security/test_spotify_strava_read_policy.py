"""Spotify and Strava reads require a trusted, account-bound one-shot sync."""

from __future__ import annotations

import json
import tempfile
import time
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

import httpx
from fastapi import FastAPI
from fastapi.testclient import TestClient

from openjarvis.connectors.spotify import SpotifyConnector
from openjarvis.connectors.strava import StravaConnector
from openjarvis.security.capabilities import CapabilityPolicy
from openjarvis.security.personal import (
    ApprovalExecutionRegistry,
    ApprovalManager,
    EmergencyStop,
    OutboundNetworkPolicy,
    PolicyDenied,
)
from openjarvis.server.connectors_router import create_connectors_router

_PROVIDERS = (
    ("spotify", SpotifyConnector, "api.spotify.com", {"items": []}),
    ("strava", StravaConnector, "www.strava.com", []),
)


class ApprovedConnectorReadTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def _context(self, connector_id, cls, host):
        credentials = Path(self.tmp.name) / f"{connector_id}.json"
        credentials.write_text(
            json.dumps({"access_token": "private-access"}), encoding="utf-8",
        )
        connector = cls(token_path=str(credentials))
        policy = OutboundNetworkPolicy(search_allowlist=[host])
        caps = CapabilityPolicy(default_deny=True)
        caps.grant("desktop", "web:read", host)
        stop = EmergencyStop()
        connector._oauth_network_policy = policy
        connector._oauth_capability_policy = caps
        connector._oauth_emergency_stop = stop
        return connector, credentials, policy, caps, stop

    def test_unapproved_cancel_and_account_change_never_fetch(self):
        for connector_id, cls, host, _ in _PROVIDERS:
            with self.subTest(connector=connector_id):
                connector, credentials, policy, _, _ = self._context(
                    connector_id, cls, host,
                )
                manager = ApprovalManager()
                registry = ApprovalExecutionRegistry()
                queued = []
                with patch.object(policy, "request") as outbound:
                    with self.assertRaises(PolicyDenied):
                        list(connector.sync())
                    first = connector.request_sync(
                        manager, registry, lambda run: queued.append(run),
                    )
                    manager.cancel(first)
                    registry.discard(first)
                    self.assertIsNone(registry.execute(first, user_id="desktop"))
                    second = connector.request_sync(
                        manager, registry, lambda run: queued.append(run),
                    )
                    manager.decide(second, True)
                    credentials.write_text(
                        json.dumps({"access_token": "another-account"}),
                        encoding="utf-8",
                    )
                    with self.assertRaises(PolicyDenied):
                        registry.execute(second, user_id="desktop")
                    self.assertEqual(queued, [])
                outbound.assert_not_called()

    def test_direct_legacy_callback_is_blocked_on_protected_instance(self):
        for connector_id, cls, host, _ in _PROVIDERS:
            with self.subTest(connector=connector_id):
                connector, _, policy, _, _ = self._context(
                    connector_id, cls, host,
                )
                with patch("openjarvis.connectors.oauth._exchange_token") as exchange:
                    with self.assertRaises(PolicyDenied):
                        connector.handle_callback("private-code")
                exchange.assert_not_called()

                with patch.object(policy, "record_decision") as audit:
                    with self.assertRaises(PolicyDenied):
                        connector.handle_callback("private-code")
                audit.assert_called_once_with(
                    "oauth.exchange", "connector:oauth", "denied",
                    "trusted_callback_required",
                )

    def test_unprotected_legacy_callback_keeps_exchange_contract(self):
        import openjarvis.connectors.oauth as oauth

        for connector_id, cls, _, _ in _PROVIDERS:
            with self.subTest(connector=connector_id):
                connector = cls(token_path=str(Path(self.tmp.name) / "legacy.json"))
                provider = oauth.get_provider_for_connector(connector_id)
                with (
                    patch.object(
                        oauth, "get_client_credentials",
                        return_value=("client-id", "client-secret"),
                    ),
                    patch.object(
                        oauth, "_exchange_token",
                        return_value={"access_token": "access"},
                    ) as exchange,
                    patch.object(oauth, "save_tokens") as save,
                ):
                    connector.handle_callback("legacy-code")
                self.assertEqual(exchange.call_args.args[0], provider)
                self.assertEqual(exchange.call_args.args[1], "legacy-code")
                self.assertTrue(save.called)

    def test_approved_read_uses_fixed_host_and_is_one_shot(self):
        for connector_id, cls, host, response_body in _PROVIDERS:
            with self.subTest(connector=connector_id):
                connector, credentials, policy, caps, stop = self._context(
                    connector_id, cls, host,
                )
                manager = ApprovalManager()
                registry = ApprovalExecutionRegistry()
                queued = []
                request_id = connector.request_sync(
                    manager, registry,
                    lambda run: queued.append(run) or "started",
                )
                manager.decide(request_id, True)
                result = registry.execute(request_id, user_id="desktop")
                self.assertTrue(result.success)
                self.assertEqual(len(queued), 1)

                def response(_method, url, **_kwargs):
                    return httpx.Response(
                        200, json=response_body,
                        request=httpx.Request("GET", url),
                    )

                with patch.object(policy, "request", side_effect=response) as outbound:
                    self.assertEqual(list(queued[0].sync()), [])
                    self.assertEqual(outbound.call_count, 1)
                    self.assertEqual(outbound.call_args.args[0], "GET")
                    self.assertEqual(
                        outbound.call_args.kwargs["configured_host"], host,
                    )
                    self.assertEqual(
                        outbound.call_args.kwargs["capability"], "web:read",
                    )
                    self.assertTrue(outbound.call_args.kwargs["allow_external"])
                self.assertIsNone(registry.execute(request_id, user_id="desktop"))
                with patch.object(policy, "request") as outbound:
                    with self.assertRaises(PolicyDenied):
                        list(queued[0].sync())
                outbound.assert_not_called()

                active_grant = queued[0]._grant
                expired = type(queued[0])(
                    connector,
                    replace(active_grant, expires_at=time.monotonic() - 1),
                )
                with patch.object(policy, "request") as outbound:
                    with self.assertRaises(PolicyDenied):
                        list(expired.sync())
                outbound.assert_not_called()

                caps.deny("desktop", "web:read")
                with patch.object(policy, "request") as outbound:
                    with self.assertRaises(PolicyDenied):
                        list(type(queued[0])(connector, active_grant).sync())
                outbound.assert_not_called()
                caps.grant("desktop", "web:read", host)
                stop.activate()
                with patch.object(policy, "request") as outbound:
                    with self.assertRaises(PolicyDenied):
                        list(type(queued[0])(connector, active_grant).sync())
                outbound.assert_not_called()
                self.assertTrue(credentials.exists())

    def test_rest_sync_publishes_approval_without_network(self):
        import openjarvis.server.connectors_router as router_module

        for connector_id, cls, host, _ in _PROVIDERS:
            with self.subTest(connector=connector_id):
                connector, _, policy, caps, stop = self._context(
                    connector_id, cls, host,
                )
                app = FastAPI()
                app.state.approval_manager = ApprovalManager()
                app.state.approval_execution_registry = ApprovalExecutionRegistry()
                app.state.approval_ui_sessions = object()
                app.include_router(create_connectors_router(
                    network_policy=policy, capability_policy=caps,
                    emergency_stop=stop,
                ))
                router_module._instances.clear()
                with (
                    patch.object(router_module, "_ensure_connectors_registered"),
                    patch(
                        "openjarvis.core.registry.ConnectorRegistry.contains",
                        return_value=True,
                    ),
                    patch(
                        "openjarvis.core.registry.ConnectorRegistry.get",
                        return_value=lambda: connector,
                    ),
                    patch.object(policy, "request") as outbound,
                    TestClient(app) as client,
                ):
                    reply = client.post(f"/v1/connectors/{connector_id}/sync")
                self.assertEqual(reply.status_code, 200)
                self.assertEqual(reply.json()["status"], "pending_approval")
                self.assertEqual(len(app.state.approval_manager.pending()), 1)
                outbound.assert_not_called()
        router_module._instances.clear()


if __name__ == "__main__":
    unittest.main()
