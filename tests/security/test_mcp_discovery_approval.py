"""Trusted MCP discovery approval is bound to a single configured server."""

from __future__ import annotations

import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from fastapi import FastAPI
from fastapi.testclient import TestClient

from openjarvis.security.mcp_catalog import MCPDiscoveryCatalog
from openjarvis.security.personal import ApprovalExecutionRegistry, ApprovalManager
from openjarvis.server.security_approval_routes import router


class MCPDiscoveryApprovalTests(unittest.TestCase):
    def setUp(self):
        self.app = FastAPI()
        self.app.include_router(router)
        state = self.app.state
        state.approval_manager = ApprovalManager()
        state.approval_execution_registry = ApprovalExecutionRegistry()
        state.audit_logger = MagicMock()
        state.mcp_discovery_catalog = MCPDiscoveryCatalog(ttl_seconds=300)
        state.outbound_network_policy = MagicMock()
        state.capability_policy = MagicMock()
        state.capability_policy.check.return_value = True
        state.emergency_stop = MagicMock()
        state.approval_ui_sessions = MagicMock()
        state.approval_ui_sessions.authorize.return_value = "desktop"
        self.client = TestClient(self.app)
        self.headers = {
            "x-approval-session": "test-session",
            "x-approval-token": "test-token",
            "x-approval-csrf": "test-csrf",
        }
        self.config = SimpleNamespace(
            tools=SimpleNamespace(
                mcp=SimpleNamespace(enabled=True, servers="configured")
            ),
            _config_dir=".",
        )
        self.servers = [{
            "name": "remote", "url": "https://mcp.example/api/mcp",
            "token": "secret-token",
        }]

    def _patch_dependencies(self):
        return (
            patch("openjarvis.core.config.load_config", return_value=self.config),
            patch(
                "openjarvis.core.config.resolve_mcp_servers",
                side_effect=lambda *_: self.servers,
            ),
            patch("openjarvis.mcp.client.MCPClient"),
            patch("openjarvis.mcp.transport.StreamableHTTPTransport"),
        )

    def test_trusted_approval_discovers_once_without_caching_client(self):
        config, servers, client, transport = self._patch_dependencies()
        with config, servers, client as mcp_client, transport as mcp_transport:
            mcp_client.return_value.list_tools.return_value = []
            pending = self.client.post(
                "/v1/security/approvals/mcp/remote/discover",
                headers=self.headers,
            )
            self.assertEqual(pending.status_code, 202)
            mcp_client.assert_not_called()
            approval_id = pending.json()["approval_id"]
            listed = self.client.get("/v1/security/approvals", headers=self.headers)
            self.assertEqual(listed.json()["actions"][0]["target"],
                             "https://mcp.example/api/mcp")
            self.assertNotIn("secret-token", str(listed.json()))
            result = self.client.post(
                f"/v1/security/approvals/{approval_id}/approve",
                headers=self.headers,
            )
            self.assertEqual(result.status_code, 200)
            self.assertEqual(result.json()["status"], "completed")
            mcp_transport.assert_called_once()
            mcp_client.return_value.initialize.assert_called_once()
            mcp_client.return_value.list_tools.assert_called_once()
            mcp_client.return_value.close.assert_called_once()
            repeated = self.client.post(
                f"/v1/security/approvals/{approval_id}/approve",
                headers=self.headers,
            )
            self.assertEqual(repeated.status_code, 409)
            self.assertEqual(mcp_client.call_count, 1)

    def test_approved_tools_metadata_is_private_and_expires_with_config(self):
        config, servers, client, transport = self._patch_dependencies()
        with config, servers, client as mcp_client, transport as mcp_transport:
            path = "/v1/security/approvals/mcp/remote/tools"
            self.assertEqual(self.client.get(path, headers=self.headers).json(),
                             {"tools": []})
            mcp_client.return_value.list_tools.return_value = [
                SimpleNamespace(name="safe_tool", description="private text",
                                parameters={"properties": {
                                    "subject": {
                                        "type": "string", "default": "secret-body",
                                    },
                                    "token": {"type": "object"},
                                }, "required": ["subject"]}),
            ]
            pending = self.client.post(
                "/v1/security/approvals/mcp/remote/discover",
                headers=self.headers,
            )
            approval_id = pending.json()["approval_id"]
            self.assertEqual(self.client.get(path, headers=self.headers).json(),
                             {"tools": []})
            approved = self.client.post(
                f"/v1/security/approvals/{approval_id}/approve",
                headers=self.headers,
            )
            self.assertEqual(approved.status_code, 200)
            tools = self.client.get(path, headers=self.headers).json()["tools"]
            self.assertEqual(tools, [{"name": "safe_tool", "fields": [
                {"name": "subject", "type": "string", "required": True},
                {"name": "token", "type": "object", "required": False},
            ]}])
            self.assertNotIn("secret", str(tools))
            self.app.state.approval_ui_sessions.authorize.return_value = "other"
            self.assertEqual(self.client.get(path, headers=self.headers).json(),
                             {"tools": []})
            self.app.state.approval_ui_sessions.authorize.return_value = "desktop"
            self.servers[0]["token"] = "rotated-token"
            self.assertEqual(self.client.get(path, headers=self.headers).json(),
                             {"tools": []})
            mcp_transport.assert_called_once()
            mcp_client.return_value.call_tool.assert_not_called()

    def test_server_list_contains_no_credentials_and_requires_capability(self):
        config, servers, client, transport = self._patch_dependencies()
        with config, servers, client as mcp_client, transport as mcp_transport:
            listed = self.client.get(
                "/v1/security/approvals/mcp/servers", headers=self.headers
            )
            self.assertEqual(listed.status_code, 200)
            self.assertEqual(listed.json(), {"servers": [{
                "name": "remote", "target": "https://mcp.example/api/mcp",
            }]})
            self.assertNotIn("secret-token", str(listed.json()))
            self.app.state.capability_policy.check.return_value = False
            denied = self.client.get(
                "/v1/security/approvals/mcp/servers", headers=self.headers
            )
            self.assertEqual(denied.json(), {"servers": []})
            mcp_transport.assert_not_called()
            mcp_client.assert_not_called()

    def test_changed_config_or_revoked_capability_never_connects(self):
        for changed in ("token", "capability"):
            with self.subTest(changed=changed):
                config, servers, client, transport = self._patch_dependencies()
                with config, servers, client as mcp_client, transport as mcp_transport:
                    pending = self.client.post(
                        "/v1/security/approvals/mcp/remote/discover",
                        headers=self.headers,
                    )
                    self.assertEqual(pending.status_code, 202)
                    if changed == "token":
                        self.servers = [{**self.servers[0], "token": "new-token"}]
                    else:
                        self.app.state.capability_policy.check.return_value = False
                    result = self.client.post(
                        "/v1/security/approvals/"
                        f"{pending.json()['approval_id']}/approve",
                        headers=self.headers,
                    )
                    self.assertEqual(result.status_code, 409)
                    mcp_transport.assert_not_called()
                    mcp_client.assert_not_called()
                self.servers = [{
                    "name": "remote", "url": "https://mcp.example/api/mcp",
                    "token": "secret-token",
                }]
                self.app.state.capability_policy.check.return_value = True

    def test_deny_and_unsafe_url_never_connect(self):
        config, servers, client, transport = self._patch_dependencies()
        with config, servers, client as mcp_client, transport as mcp_transport:
            pending = self.client.post(
                "/v1/security/approvals/mcp/remote/discover",
                headers=self.headers,
            )
            approval_id = pending.json()["approval_id"]
            result = self.client.post(
                f"/v1/security/approvals/{approval_id}/deny",
                headers=self.headers,
            )
            self.assertEqual(result.status_code, 200)
            self.servers[0]["url"] = "https://user:pass@mcp.example/api/mcp"
            invalid = self.client.post(
                "/v1/security/approvals/mcp/remote/discover",
                headers=self.headers,
            )
            self.assertEqual(invalid.status_code, 403)
            mcp_transport.assert_not_called()
            mcp_client.assert_not_called()


if __name__ == "__main__":
    unittest.main()
