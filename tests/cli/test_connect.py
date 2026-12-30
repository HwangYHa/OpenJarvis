"""Tests for ``jarvis connect`` CLI command."""

from __future__ import annotations

from unittest import mock

from click.testing import CliRunner

from openjarvis.cli import cli


def test_connect_list_no_connectors() -> None:
    """--list with an empty registry shows a 'no connectors' message."""
    runner = CliRunner()
    with mock.patch(
        "openjarvis.cli.connect_cmd.connect.__wrapped__"
        if hasattr(cli, "__wrapped__")
        else "openjarvis.core.registry.ConnectorRegistry.items",
        return_value=(),
    ):
        with mock.patch(
            "openjarvis.core.registry.ConnectorRegistry.items",
            return_value=(),
        ):
            result = runner.invoke(cli, ["connect", "--list"])

    assert result.exit_code == 0
    assert "No connectors registered" in result.output


def test_connect_list_with_connector(tmp_path: object) -> None:
    """--list with a connector registered shows it in the table."""
    runner = CliRunner()

    # Build a minimal mock connector class
    mock_cls = mock.MagicMock()
    mock_cls.auth_type = "filesystem"
    mock_instance = mock.MagicMock()
    mock_instance.is_connected.return_value = True
    mock_cls.return_value = mock_instance

    with mock.patch(
        "openjarvis.core.registry.ConnectorRegistry.items",
        return_value=(("obsidian", mock_cls),),
    ):
        result = runner.invoke(cli, ["connect", "--list"])

    assert result.exit_code == 0
    assert "obsidian" in result.output


def test_connect_help() -> None:
    """--help exits 0 and mentions the word 'connect'."""
    runner = CliRunner()
    result = runner.invoke(cli, ["connect", "--help"])
    assert result.exit_code == 0
    assert "connect" in result.output.lower()


def test_connect_specific_source(tmp_path: object) -> None:
    """connect --path /nonexistent obsidian shows an error gracefully."""
    runner = CliRunner()

    mock_cls = mock.MagicMock()
    mock_cls.auth_type = "filesystem"
    mock_instance = mock.MagicMock()
    # Path does not exist -> is_connected returns False
    mock_instance.is_connected.return_value = False
    mock_cls.return_value = mock_instance

    with (
        mock.patch(
            "openjarvis.core.registry.ConnectorRegistry.contains",
            return_value=True,
        ),
        mock.patch(
            "openjarvis.core.registry.ConnectorRegistry.get",
            return_value=mock_cls,
        ),
    ):
        # --path before the positional source arg (standard Click group behaviour)
        result = runner.invoke(cli, ["connect", "--path", "/nonexistent", "obsidian"])

    assert result.exit_code == 0
    # Should mention the source and give an indication something went wrong
    assert "obsidian" in result.output or "nonexistent" in result.output


def test_connect_disconnect() -> None:
    """--disconnect gmail exits 0."""
    runner = CliRunner()

    mock_cls = mock.MagicMock()
    mock_cls.auth_type = "filesystem"
    mock_instance = mock.MagicMock()
    mock_cls.return_value = mock_instance

    with (
        mock.patch(
            "openjarvis.core.registry.ConnectorRegistry.contains",
            return_value=True,
        ),
        mock.patch(
            "openjarvis.core.registry.ConnectorRegistry.get",
            return_value=mock_cls,
        ),
    ):
        result = runner.invoke(cli, ["connect", "--disconnect", "obsidian"])

    assert result.exit_code == 0
    mock_instance.disconnect.assert_called_once()


def test_connect_external_setup_requires_desktop_approval() -> None:
    """CLI cannot start OAuth or save a token without a trusted approval."""
    runner = CliRunner()
    for auth_type in ("oauth", "token", "api_key", "unknown"):
        mock_cls = mock.MagicMock()
        mock_cls.auth_type = auth_type
        with (
            mock.patch(
                "openjarvis.core.registry.ConnectorRegistry.contains",
                return_value=True,
            ),
            mock.patch(
                "openjarvis.core.registry.ConnectorRegistry.get",
                return_value=mock_cls,
            ),
            mock.patch("click.prompt") as prompt,
            mock.patch(
                "openjarvis.connectors.oauth.run_connector_oauth"
            ) as oauth_flow,
        ):
            result = runner.invoke(cli, ["connect", "gmail"])
        assert result.exit_code == 0
        assert "Desktop approval" in result.output
        mock_cls.assert_not_called()
        prompt.assert_not_called()
        oauth_flow.assert_not_called()


def test_connect_list_does_not_construct_external_sources() -> None:
    """Status listing must not invoke unapproved connector constructors."""
    runner = CliRunner()
    for auth_type in ("oauth", "token", "api_key", "unknown"):
        connector_cls = mock.MagicMock()
        connector_cls.auth_type = auth_type
        with mock.patch(
            "openjarvis.core.registry.ConnectorRegistry.items",
            return_value=(("external", connector_cls),),
        ):
            result = runner.invoke(cli, ["connect", "--list"])
        assert result.exit_code == 0
        assert "Desktop approval required" in result.output
        connector_cls.assert_not_called()


def test_connect_disconnect_external_requires_desktop_approval() -> None:
    runner = CliRunner()
    for auth_type in ("oauth", "token", "unknown"):
        connector_cls = mock.MagicMock()
        connector_cls.auth_type = auth_type
        with (
            mock.patch(
                "openjarvis.core.registry.ConnectorRegistry.contains",
                return_value=True,
            ),
            mock.patch(
                "openjarvis.core.registry.ConnectorRegistry.get",
                return_value=connector_cls,
            ),
        ):
            result = runner.invoke(cli, ["connect", "--disconnect", "external"])
        assert result.exit_code == 0
        assert "Desktop approval" in result.output
        connector_cls.assert_not_called()
