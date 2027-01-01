"""Run the Phase 2.3.3 protected-path regression on the current interpreter."""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
from pathlib import Path
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
TESTS = (
    "tests/security/test_mcp_catalog.py",
    "tests/security/test_mcp_dynamic_policy.py",
    "tests/security/test_mcp_discovery_approval.py",
    "tests/security/test_mcp_tool_call_approval.py",
    "tests/security/test_security_approval_routes.py",
    "tests/security/test_system_builder_outbound.py",
    "tests/security/test_sdk_outbound_boundary.py",
    "tests/security/test_ask_outbound_boundary.py",
    "tests/security/test_deep_research_cli_boundary.py",
    "tests/security/test_unmigrated_connector_guard.py",
    "tests/security/test_oauth_connector_legacy_guard.py",
    "tests/security/test_web_search_approval.py",
    "tests/security/test_audit.py",
    "tests/security/test_setup_security.py",
    "tests/security/test_subprocess_sandbox.py",
    "tests/mcp/test_streamable_http_transport.py",
    "tests/server/test_security_factory_wiring.py",
    "tests/server/test_mcp_tools_cache.py",
    "tests/tools/test_web_search.py",
    "tests/tools/test_http_request.py",
    "tests/tools/test_digest_collect.py",
    "tests/tools/test_shell_exec.py",
    "tests/tools/test_code_interpreter.py",
    "tests/cli/test_ask_agent.py",
    "tests/cli/test_chat_cmd.py",
    "tests/cli/test_deep_research_setup.py",
    "tests/sdk/test_sdk.py",
)
LINT = (
    "src/openjarvis/security/subprocess_sandbox.py",
    "src/openjarvis/security/windows_job.py",
    "src/openjarvis/tools/shell_exec.py",
    "src/openjarvis/tools/code_interpreter.py",
    "tests/security/test_subprocess_sandbox.py",
    "tests/tools/test_shell_exec.py",
    "tests/tools/test_code_interpreter.py",
    "tests/security/test_mcp_discovery_approval.py",
    "tests/server/test_security_factory_wiring.py",
    "scripts/test_phase233_protected.py",
)


def main() -> int:
    missing = [path for path in (*TESTS, *LINT) if not (ROOT / path).is_file()]
    if missing:
        print(f"Missing regression files: {', '.join(missing)}", file=sys.stderr)
        return 2
    test_root = (
        Path("J:/Tests/Pytest")
        if os.name == "nt" and Path("J:/Tests").is_dir()
        else Path(tempfile.gettempdir()) / "OpenJarvisPytest"
    )
    test_root.mkdir(parents=True, exist_ok=True)
    run_id = uuid4().hex
    pytest_args = [
        sys.executable, "-m", "pytest", *TESTS,
        "--basetemp", str(test_root / f"phase233-{run_id}"),
        "-o", f"cache_dir={test_root / f'Cache-{run_id}'}", "-q",
    ]
    result = subprocess.run(pytest_args, cwd=ROOT, check=False)
    if result.returncode:
        return result.returncode
    return subprocess.run(
        [sys.executable, "-m", "ruff", "check", *LINT],
        cwd=ROOT,
        check=False,
    ).returncode


if __name__ == "__main__":
    raise SystemExit(main())
