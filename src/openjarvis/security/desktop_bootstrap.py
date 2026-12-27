"""Fail-closed protocol core for the desktop named-pipe bootstrap.

Transport code must provide the proof through an inherited parent/child handle,
never argv, environment variables, HTTP, or the WebView.
"""

from __future__ import annotations

import hmac
import json
import os
import secrets
import sys
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from hashlib import sha256
from typing import TYPE_CHECKING, BinaryIO

if TYPE_CHECKING:
    from openjarvis.security.personal import TrustedUISession, TrustedUISessionManager

PROTOCOL_VERSION = 1
MAX_MESSAGE_BYTES = 4096
_CONNECT_TIMEOUT_SECONDS = 30.0
_CONNECT_RETRY_SECONDS = 0.05
_ERROR_FILE_NOT_FOUND = 2
_ERROR_PIPE_BUSY = 231


class BootstrapError(PermissionError):
    pass


@dataclass(frozen=True)
class BootstrapChallenge:
    instance_id: str
    nonce: str


class BootstrapVerifier:
    """Single-use challenge verifier; callers own secure pipe transport."""

    def __init__(self, proof: bytes, *, instance_id: str | None = None) -> None:
        if len(proof) < 32:
            raise ValueError("bootstrap proof must contain at least 256 bits")
        self._proof = proof
        self._used = False
        self.challenge = BootstrapChallenge(
            instance_id or secrets.token_hex(16), secrets.token_hex(32)
        )

    def expected_response(self) -> str:
        value = (
            f"{PROTOCOL_VERSION}:{self.challenge.instance_id}:"
            f"{self.challenge.nonce}"
        ).encode()
        return hmac.new(self._proof, value, sha256).hexdigest()

    def verify(self, raw: bytes) -> None:
        if self._used:
            raise BootstrapError("bootstrap proof was already consumed")
        if len(raw) > MAX_MESSAGE_BYTES:
            raise BootstrapError("bootstrap message exceeds size limit")
        try:
            message = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise BootstrapError("invalid bootstrap message") from exc
        if not isinstance(message, dict) or message.get("version") != PROTOCOL_VERSION:
            raise BootstrapError("bootstrap protocol version mismatch")
        if message.get("instance_id") != self.challenge.instance_id:
            raise BootstrapError("bootstrap instance mismatch")
        response = message.get("response")
        if not isinstance(response, str) or not hmac.compare_digest(
            response, self.expected_response()
        ):
            raise BootstrapError("bootstrap proof verification failed")
        self._used = True


def make_response(challenge: BootstrapChallenge, proof: bytes) -> bytes:
    value = f"{PROTOCOL_VERSION}:{challenge.instance_id}:{challenge.nonce}".encode()
    return json.dumps(
        {
            "version": PROTOCOL_VERSION,
            "instance_id": challenge.instance_id,
            "response": hmac.new(proof, value, sha256).hexdigest(),
        }
    ).encode()


def _read_json_line(stream: BinaryIO) -> dict[str, object]:
    """Read one bounded protocol frame from the private bootstrap pipe."""
    raw = stream.readline(MAX_MESSAGE_BYTES + 1)
    if not raw.endswith(b"\n") or len(raw) > MAX_MESSAGE_BYTES:
        raise BootstrapError("bootstrap pipe message is missing or too large")
    try:
        message = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise BootstrapError("invalid bootstrap pipe message") from exc
    if not isinstance(message, dict):
        raise BootstrapError("bootstrap pipe message must be an object")
    return message


def _connect_pipe(open_pipe: Callable[[], int]) -> int:
    """Retry busy instances within the Windows bootstrap connection budget."""
    deadline = time.monotonic() + _CONNECT_TIMEOUT_SECONDS
    while True:
        try:
            return open_pipe()
        except OSError as exc:
            error_code = getattr(exc, "winerror", None)
            if error_code == _ERROR_FILE_NOT_FOUND:
                # The parent creates its unique pipe before spawning Python.
                raise BootstrapError("bootstrap parent pipe is unavailable") from exc
            if error_code != _ERROR_PIPE_BUSY:
                raise BootstrapError("bootstrap pipe connection was denied") from exc
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise BootstrapError(
                    "bootstrap pipe connection timed out (30s)"
                ) from exc
            time.sleep(min(_CONNECT_RETRY_SECONDS, remaining))


def _open_windows_pipe(pipe_name: str) -> BinaryIO:
    """Open a named pipe without exposing the bootstrap proof outside stdin.

    The Rust parent owns pipe creation.  This function intentionally accepts
    only a pipe *name*; it never receives a session secret or proof in an
    argument, environment variable, HTTP request, or WebView context.
    """
    if sys.platform != "win32":
        raise BootstrapError("desktop bootstrap named pipes require Windows")
    if not pipe_name or any(char in pipe_name for char in "\\/\x00"):
        raise BootstrapError("invalid bootstrap pipe name")

    import ctypes
    import msvcrt
    from ctypes import wintypes

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    create_file = kernel32.CreateFileW
    create_file.argtypes = [
        wintypes.LPCWSTR,
        wintypes.DWORD,
        wintypes.DWORD,
        wintypes.LPVOID,
        wintypes.DWORD,
        wintypes.DWORD,
        wintypes.HANDLE,
    ]
    create_file.restype = wintypes.HANDLE
    path = rf"\\.\pipe\{pipe_name}"
    invalid_handle = ctypes.c_void_p(-1).value

    def open_pipe() -> int:
        handle = create_file(path, 0xC0000000, 0, None, 3, 0, None)
        if handle is None or handle == invalid_handle:
            raise ctypes.WinError(ctypes.get_last_error())
        return handle

    # Open directly. The instance can change between WaitNamedPipe and open.
    handle = _connect_pipe(open_pipe)
    fd = msvcrt.open_osfhandle(handle, os.O_RDWR | os.O_BINARY)
    return os.fdopen(fd, "r+b", buffering=0)


def complete_from_inherited_stdin(pipe_name: str) -> BinaryIO:
    """Perform the one-shot handshake for callers without session renewal."""
    return open_bootstrap_connection(pipe_name, allow_renewal=False)[0]


def _verify_pipe_server_is_ancestor(stream: BinaryIO) -> None:
    """Ask Windows which process owns the pipe before enabling renewal."""
    import ctypes
    import msvcrt
    from ctypes import wintypes

    import psutil

    get_pid = ctypes.WinDLL(
        "kernel32", use_last_error=True
    ).GetNamedPipeServerProcessId
    get_pid.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.ULONG)]
    get_pid.restype = wintypes.BOOL
    server_pid = wintypes.ULONG()
    if not get_pid(msvcrt.get_osfhandle(stream.fileno()), ctypes.byref(server_pid)):
        raise BootstrapError("could not verify approval pipe server PID")
    try:
        ancestors = psutil.Process().parents()
    except psutil.Error as exc:
        raise BootstrapError("could not verify approval pipe server ancestry") from exc
    if not any(parent.pid == server_pid.value for parent in ancestors):
        raise BootstrapError("approval pipe server is not a launcher ancestor")


def open_bootstrap_connection(
    pipe_name: str, *, allow_renewal: bool
) -> tuple[BinaryIO, bool]:
    """Return the verified pipe and whether both sides support renewal."""
    # The parent writes exactly one 256-bit proof.  Do not wait for a larger
    # read/EOF: Tokio's write-half shutdown does not imply the child handle has
    # been dropped immediately on every Windows runtime path.
    proof = sys.stdin.buffer.read(32)
    if len(proof) != 32:
        raise BootstrapError("missing or malformed inherited bootstrap proof")
    stream = _open_windows_pipe(pipe_name)
    try:
        challenge = _read_json_line(stream)
        if challenge.get("version") != PROTOCOL_VERSION:
            raise BootstrapError("bootstrap protocol version mismatch")
        instance_id = challenge.get("instance_id")
        nonce = challenge.get("nonce")
        if not isinstance(instance_id, str) or not isinstance(nonce, str):
            raise BootstrapError("invalid bootstrap challenge")
        response = json.loads(
            make_response(BootstrapChallenge(instance_id, nonce), proof)
        )
        renewal = allow_renewal and challenge.get("session_renewal") is True
        if renewal:
            _verify_pipe_server_is_ancestor(stream)
            response["session_renewal"] = True
        stream.write(json.dumps(response).encode("utf-8") + b"\n")
        accepted = _read_json_line(stream)
        if accepted != {"accepted": True}:
            raise BootstrapError("bootstrap parent rejected proof")
        return stream, renewal
    except Exception:
        stream.close()
        raise


def send_trusted_session(
    stream: BinaryIO, *, session_id: str, token: str, csrf: str
) -> None:
    """Send a newly issued session only over an authenticated private pipe."""
    if not all(isinstance(value, str) and value for value in (session_id, token, csrf)):
        raise BootstrapError("refusing to transfer an incomplete trusted session")
    message = json.dumps(
        {"session_id": session_id, "token": token, "csrf": csrf},
        separators=(",", ":"),
    ).encode("utf-8")
    if len(message) > MAX_MESSAGE_BYTES:
        raise BootstrapError("trusted session frame exceeds size limit")
    stream.write(message + b"\n")
    stream.flush()


def start_session_renewal(
    stream: BinaryIO,
    manager: TrustedUISessionManager,
    initial_session: TrustedUISession,
) -> threading.Thread:
    """Rotate sessions only on the already verified, still-open bootstrap pipe."""

    def serve() -> None:
        session = initial_session
        try:
            while _read_json_line(stream) == {"command": "renew_approval_session"}:
                manager.revoke(session.id)
                session = manager.issue_for_desktop(session.user_id)
                send_trusted_session(
                    stream,
                    session_id=session.id,
                    token=session.token,
                    csrf=session.csrf_token,
                )
        except (BootstrapError, OSError):
            # A dead or invalid channel cannot remain an approval authority.
            pass
        finally:
            manager.revoke(session.id)
            stream.close()

    thread = threading.Thread(
        target=serve, name="desktop-approval-renewal", daemon=True
    )
    thread.start()
    return thread
