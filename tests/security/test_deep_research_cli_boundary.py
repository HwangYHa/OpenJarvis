"""Protected Deep Research CLI never starts unmigrated remote connector HTTP."""

from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest
from click.testing import CliRunner

from openjarvis.cli.deep_research_setup_cmd import deep_research_setup, ingest_sources
from openjarvis.core.config import JarvisConfig
from openjarvis.security.personal import PolicyDenied


def test_protected_ingest_rejects_remote_before_connector_or_embedder():
    sources = [{"connector_id": "notion", "config": {}}]
    with (
        patch("openjarvis.cli.deep_research_setup_cmd._instantiate_connector")
        as connector,
        patch("openjarvis.cli.deep_research_setup_cmd.default_embedder")
        as embedder,
        patch("openjarvis.cli.deep_research_setup_cmd.SyncEngine") as engine,
        pytest.raises(PolicyDenied),
    ):
        ingest_sources(
            sources, MagicMock(), protected=True, network_policy=MagicMock()
        )
    connector.assert_not_called()
    embedder.assert_not_called()
    engine.assert_not_called()


def test_protected_ingest_requires_outbound_policy_even_for_local_source():
    with pytest.raises(PolicyDenied):
        ingest_sources(
            [{"connector_id": "obsidian", "config": {}}],
            MagicMock(), protected=True,
        )


def test_protected_cli_skips_token_detection_and_connection():
    config = JarvisConfig()
    config.security.enabled = True
    with (
        patch("openjarvis.cli.deep_research_setup_cmd.load_config",
              return_value=config),
        patch("openjarvis.security.personal.OutboundNetworkPolicy.from_config",
              return_value=MagicMock()),
        patch("openjarvis.cli.deep_research_setup_cmd.detect_local_sources",
              return_value=[]),
        patch("openjarvis.cli.deep_research_setup_cmd.detect_token_sources")
        as detect_tokens,
        patch("openjarvis.cli.deep_research_setup_cmd._prompt_connect_sources")
        as connect_tokens,
    ):
        result = CliRunner().invoke(deep_research_setup, ["--skip-chat"])
    assert result.exit_code == 1
    detect_tokens.assert_not_called()
    connect_tokens.assert_not_called()
