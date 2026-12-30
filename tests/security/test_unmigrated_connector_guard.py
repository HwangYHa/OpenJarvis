"""Unmigrated Connector HTTP cannot start in the protected REST runtime."""

from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from openjarvis.server.connectors_router import create_connectors_router

_UNMIGRATED = (
    "hackernews", "weather", "dropbox", "notion", "slack",
    "granola", "github_notifications", "oura",
)


@pytest.mark.parametrize("connector_id", _UNMIGRATED)
def test_unmigrated_http_connector_blocks_connect_and_sync_before_instance(
    connector_id: str,
) -> None:
    policy = MagicMock()
    app = FastAPI()
    app.include_router(create_connectors_router(network_policy=policy))
    with (
        patch("openjarvis.server.connectors_router._ensure_connectors_registered"),
        patch("openjarvis.core.registry.ConnectorRegistry.contains", return_value=True),
        patch("openjarvis.core.registry.ConnectorRegistry.get") as get,
    ):
        client = TestClient(app)
        connected = client.post(
            f"/v1/connectors/{connector_id}/connect",
            json={"token": "secret-value"},
        )
        synced = client.post(f"/v1/connectors/{connector_id}/sync")
    assert connected.status_code == synced.status_code == 403
    assert "secret-value" not in connected.text + synced.text
    get.assert_not_called()
    assert policy.record_decision.call_count == 2
    for call in policy.record_decision.call_args_list:
        assert call.args == (
            "connector.sync", "web:read", "denied",
            "unmigrated_http_connector",
        )
