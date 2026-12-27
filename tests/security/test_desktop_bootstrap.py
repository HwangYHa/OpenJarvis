import io
import json
import secrets
from unittest.mock import Mock

import pytest

from openjarvis.security import desktop_bootstrap
from openjarvis.security.desktop_bootstrap import (
    MAX_MESSAGE_BYTES,
    BootstrapError,
    BootstrapVerifier,
    make_response,
    send_trusted_session,
)


class _WindowsPipeError(OSError):
    def __init__(self, code: int) -> None:
        super().__init__()
        self.winerror = code


def test_pipe_connection_retries_a_busy_instance(monkeypatch) -> None:
    opener = Mock(side_effect=[_WindowsPipeError(231), 42])
    sleeper = Mock()
    monkeypatch.setattr(desktop_bootstrap.time, "sleep", sleeper)
    assert desktop_bootstrap._connect_pipe(opener) == 42
    sleeper.assert_called_once()
    assert opener.call_count == 2


@pytest.mark.parametrize(("code", "message"), [(2, "unavailable"), (5, "denied")])
def test_pipe_connection_stops_on_permanent_error(code, message) -> None:
    opener = Mock(side_effect=_WindowsPipeError(code))
    with pytest.raises(BootstrapError, match=message):
        desktop_bootstrap._connect_pipe(opener)
    opener.assert_called_once()


def test_busy_pipe_stops_at_connection_deadline(monkeypatch) -> None:
    opener = Mock(side_effect=_WindowsPipeError(231))
    clock = Mock(side_effect=[0.0, 30.0])
    monkeypatch.setattr(desktop_bootstrap.time, "monotonic", clock)
    with pytest.raises(BootstrapError, match="connection timed out"):
        desktop_bootstrap._connect_pipe(opener)
    opener.assert_called_once()


def test_valid_proof_is_single_use() -> None:
    proof = secrets.token_bytes(32)
    verifier = BootstrapVerifier(proof)
    message = make_response(verifier.challenge, proof)
    verifier.verify(message)
    with pytest.raises(BootstrapError, match="already"):
        verifier.verify(message)


def test_forged_or_oversized_message_is_denied() -> None:
    verifier = BootstrapVerifier(secrets.token_bytes(32))
    with pytest.raises(BootstrapError):
        verifier.verify(b'{"version":1,"response":"forged"}')
    with pytest.raises(BootstrapError, match="size"):
        verifier.verify(b"x" * (MAX_MESSAGE_BYTES + 1))


def test_trusted_session_frame_is_bounded_and_structured() -> None:
    stream = io.BytesIO()
    send_trusted_session(stream, session_id="session", token="token", csrf="csrf")
    assert json.loads(stream.getvalue()) == {
        "session_id": "session",
        "token": "token",
        "csrf": "csrf",
    }
