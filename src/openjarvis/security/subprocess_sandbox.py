"""Subprocess sandbox — secure process execution with environment isolation."""

from __future__ import annotations

import locale
import logging
import os
import signal
import subprocess
import tempfile
from dataclasses import dataclass
from typing import Dict, List, Optional

logger = logging.getLogger(__name__)

# Safe environment variables to pass through
_SAFE_ENV_VARS = frozenset(
    {
        "PATH",
        "HOME",
        "USER",
        "LANG",
        "TERM",
        "SHELL",
        "LC_ALL",
        "LC_CTYPE",
        "TMPDIR",
        "TZ",
    }
)


@dataclass(slots=True)
class SandboxResult:
    """Result of a sandboxed subprocess execution."""

    stdout: str = ""
    stderr: str = ""
    returncode: int = -1
    timed_out: bool = False
    killed: bool = False


def build_safe_env(
    passthrough: Optional[List[str]] = None,
    extra: Optional[Dict[str, str]] = None,
) -> Dict[str, str]:
    """Build a sanitized environment dict.

    Only copies safe vars from current env, plus any in passthrough list.
    Extra vars are added directly.
    """
    env: Dict[str, str] = {}
    allowed = _SAFE_ENV_VARS | frozenset(passthrough or [])
    for key in allowed:
        val = os.environ.get(key)
        if val is not None:
            env[key] = val
    if extra:
        env.update(extra)
    return env


def kill_process_tree(pid: int) -> None:
    """Kill a process and all its children (best effort)."""
    if os.name == "nt":
        # PID-only callers lack the Job handle; this legacy helper is best effort.
        import psutil

        try:
            parent = psutil.Process(pid)
            for child in reversed(parent.children(recursive=True)):
                try:
                    child.kill()
                except psutil.Error:
                    pass
            parent.kill()
        except psutil.Error as exc:
            logger.debug("Failed to terminate process %d: %s", pid, exc)
        return
    try:
        os.killpg(os.getpgid(pid), signal.SIGTERM)
    except (OSError, ProcessLookupError) as exc:
        logger.debug("Failed to terminate process %d: %s", pid, exc)
    try:
        os.kill(pid, signal.SIGKILL)
    except (OSError, ProcessLookupError) as exc:
        logger.debug("Failed to kill process %d: %s", pid, exc)


def _run_windows_sandbox(
    command: str,
    timeout: float,
    cwd: str | None,
    env: Dict[str, str],
    max_output_bytes: int,
) -> SandboxResult:
    """Assign the suspended shell to a kill-on-close Job before execution."""
    from openjarvis.security.windows_job import WindowsProcessJob

    result = SandboxResult()
    with (
        tempfile.TemporaryFile() as stdout_file,
        tempfile.TemporaryFile() as stderr_file,
    ):
        job = WindowsProcessJob()
        proc = None
        try:
            proc = subprocess.Popen(
                command,
                shell=True,  # nosec B602 -- caller explicitly supplies a shell command
                stdout=stdout_file,
                stderr=stderr_file,
                env=env,
                cwd=cwd,
                creationflags=0x00000004,  # CREATE_SUSPENDED
            )
            job.assign(proc.pid)
            job.resume(proc.pid)
            try:
                proc.wait(timeout=timeout)
            except subprocess.TimeoutExpired:
                job.terminate()
                proc.wait(timeout=5)
                result.timed_out = True
                result.killed = True
                result.returncode = -1
                result.stdout = "(timed out)"
                return result

            result.returncode = proc.returncode
            # Close the job before reading: descendants cannot keep output alive.
            job.close()
            encoding = locale.getpreferredencoding(False)
            for stream, field in ((stdout_file, "stdout"), (stderr_file, "stderr")):
                stream.seek(0)
                setattr(
                    result,
                    field,
                    stream.read(max_output_bytes).decode(encoding, errors="replace"),
                )
            return result
        finally:
            if proc is not None and proc.poll() is None:
                try:
                    job.terminate()
                except OSError:
                    pass
                # Assignment may have failed: the suspended shell is then
                # outside the Job and must be killed through its own handle.
                if proc.poll() is None:
                    proc.kill()
                proc.wait(timeout=5)
            job.close()


def run_sandboxed(
    command: str,
    *,
    timeout: float = 30.0,
    working_dir: Optional[str] = None,
    env_passthrough: Optional[List[str]] = None,
    env_extra: Optional[Dict[str, str]] = None,
    max_output_bytes: int = 102_400,
) -> SandboxResult:
    """Execute a command in a sandboxed subprocess.

    Features:
    - Clean environment (only safe vars passed through)
    - Timeout enforcement with process tree kill
    - Output truncation
    - New process group for clean cleanup
    """
    env = build_safe_env(passthrough=env_passthrough, extra=env_extra)
    cwd = working_dir if working_dir and os.path.isdir(working_dir) else None
    if os.name == "nt":
        # cmd.exe and its descendants must enter the Job before they run.
        env.update(
            (key, value)
            for key in (
                "SystemRoot", "SystemDrive", "COMSPEC", "PATHEXT", "TEMP", "TMP"
            )
            if (value := os.environ.get(key)) is not None and key not in env
        )
        try:
            return _run_windows_sandbox(command, timeout, cwd, env, max_output_bytes)
        except OSError as exc:
            return SandboxResult(stderr=f"Execution error: {exc}")

    result = SandboxResult()
    try:
        proc = subprocess.Popen(
            command,
            # This API explicitly runs caller-provided shell commands.
            shell=True,  # nosec B602
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            env=env,
            cwd=cwd,
            preexec_fn=os.setsid,  # New process group
        )
        try:
            stdout, stderr = proc.communicate(timeout=timeout)
            result.stdout = stdout[:max_output_bytes] if stdout else ""
            result.stderr = stderr[:max_output_bytes] if stderr else ""
            result.returncode = proc.returncode
        except subprocess.TimeoutExpired:
            kill_process_tree(proc.pid)
            proc.wait(timeout=5)
            result.timed_out = True
            result.killed = True
            result.returncode = -1
            result.stdout = "(timed out)"
            result.stderr = ""
    except OSError as exc:
        result.stderr = f"Execution error: {exc}"
        result.returncode = -1

    return result


__all__ = ["SandboxResult", "build_safe_env", "kill_process_tree", "run_sandboxed"]
