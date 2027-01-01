"""Tests for subprocess sandbox — secure process execution."""

from __future__ import annotations

import os
import shlex
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from unittest.mock import patch

import pytest

from openjarvis.security.subprocess_sandbox import (
    build_safe_env,
    kill_process_tree,
    run_sandboxed,
)


def _python_cmd(code: str) -> str:
    args = [sys.executable, "-c", code]
    return subprocess.list2cmdline(args) if os.name == "nt" else shlex.join(args)


# ---------------------------------------------------------------------------
# build_safe_env tests
# ---------------------------------------------------------------------------


class TestBuildSafeEnv:
    def test_only_safe_vars_included(self) -> None:
        env = build_safe_env()
        # All keys should be from the safe set
        safe_keys = {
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
        for key in env:
            assert key in safe_keys

    def test_passthrough_works(self) -> None:
        os.environ["MY_CUSTOM_VAR_FOR_TEST"] = "hello"
        try:
            env = build_safe_env(passthrough=["MY_CUSTOM_VAR_FOR_TEST"])
            assert env.get("MY_CUSTOM_VAR_FOR_TEST") == "hello"
        finally:
            del os.environ["MY_CUSTOM_VAR_FOR_TEST"]

    def test_extra_vars_added(self) -> None:
        env = build_safe_env(extra={"FOO": "bar", "BAZ": "qux"})
        assert env["FOO"] == "bar"
        assert env["BAZ"] == "qux"

    def test_unknown_env_var_excluded(self) -> None:
        os.environ["SUPER_SECRET_KEY_XYZ"] = "secret"
        try:
            env = build_safe_env()
            assert "SUPER_SECRET_KEY_XYZ" not in env
        finally:
            del os.environ["SUPER_SECRET_KEY_XYZ"]


# ---------------------------------------------------------------------------
# run_sandboxed tests
# ---------------------------------------------------------------------------


class TestRunSandboxed:
    def test_simple_echo(self) -> None:
        result = run_sandboxed("echo hello", timeout=10.0)
        assert result.returncode == 0
        assert "hello" in result.stdout
        assert not result.timed_out
        assert not result.killed

    def test_timeout_kills_process(self) -> None:
        command = "ping -n 60 127.0.0.1" if os.name == "nt" else "sleep 60"
        result = run_sandboxed(command, timeout=1.0)
        assert result.timed_out
        assert result.killed
        assert result.returncode == -1

    def test_working_dir(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            command = "cd" if os.name == "nt" else "pwd"
            result = run_sandboxed(command, working_dir=tmpdir, timeout=10.0)
            assert result.returncode == 0
            assert os.path.normcase(tmpdir) in os.path.normcase(result.stdout.strip())

    def test_env_isolation(self) -> None:
        os.environ["TEST_SECRET"] = "super_secret_value"
        try:
            result = run_sandboxed(
                "echo %TEST_SECRET%" if os.name == "nt" else 'echo "val=$TEST_SECRET"',
                timeout=10.0,
            )
            assert result.returncode == 0
            assert "super_secret_value" not in result.stdout
        finally:
            del os.environ["TEST_SECRET"]

    def test_output_truncation(self) -> None:
        # Generate output larger than max_output_bytes
        result = run_sandboxed(
            _python_cmd("print('A' * 200)"),
            timeout=10.0,
            max_output_bytes=50,
        )
        assert result.returncode == 0
        assert len(result.stdout) <= 50

    def test_non_zero_exit_code(self) -> None:
        command = "exit /b 42" if os.name == "nt" else "exit 42"
        result = run_sandboxed(command, timeout=10.0)
        assert result.returncode == 42
        assert not result.timed_out


# ---------------------------------------------------------------------------
# kill_process_tree tests
# ---------------------------------------------------------------------------


class TestKillProcessTree:
    def test_no_crash_on_nonexistent_pid(self) -> None:
        # Should not raise on a PID that doesn't exist
        kill_process_tree(999999999)




class TestWindowsSandboxJob:
    @pytest.mark.skipif(os.name != "nt", reason="Windows Job Objects only")
    def test_windows_timeout_stops_descendant(self, tmp_path: Path) -> None:
        marker = tmp_path / "late.txt"
        child = (
            "import time; from pathlib import Path; time.sleep(3); "
            f"Path({str(marker)!r}).write_text('unexpected')"
        )
        parent = (
            "import subprocess,sys,time; "
            f"subprocess.Popen([sys.executable, '-c', {child!r}]); "
            "time.sleep(30)"
        )
        result = run_sandboxed(_python_cmd(parent), timeout=1.0)
        assert result.timed_out and result.killed
        time.sleep(3.5)
        assert not marker.exists()

    @pytest.mark.skipif(os.name != "nt", reason="Windows Job Objects only")
    def test_windows_normal_exit_stops_descendant(self, tmp_path: Path) -> None:
        marker = tmp_path / "late.txt"
        child = (
            "import time; from pathlib import Path; time.sleep(3); "
            f"Path({str(marker)!r}).write_text('unexpected')"
        )
        parent = (
            "import subprocess,sys; "
            f"subprocess.Popen([sys.executable, '-c', {child!r}])"
        )
        result = run_sandboxed(_python_cmd(parent))
        assert result.returncode == 0, result.stderr
        time.sleep(3.5)
        assert not marker.exists()

    @pytest.mark.skipif(os.name != "nt", reason="Windows Job Objects only")
    def test_windows_assignment_failure_never_executes(self, tmp_path: Path) -> None:
        marker = tmp_path / "never.txt"
        code = f"from pathlib import Path; Path({str(marker)!r}).touch()"
        command = _python_cmd(code)
        with patch(
            "openjarvis.security.windows_job.WindowsProcessJob.assign",
            side_effect=OSError("assignment failed"),
        ):
            result = run_sandboxed(command)
        assert result.returncode == -1
        assert not marker.exists()
