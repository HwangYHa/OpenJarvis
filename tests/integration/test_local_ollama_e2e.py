"""Opt-in real local Ollama smoke test.

Run only on the personal workstation with both local models already present::

    OPENJARVIS_RUN_LOCAL_OLLAMA_E2E=1 pytest \
        tests/integration/test_local_ollama_e2e.py -q
"""

from __future__ import annotations

import os

import httpx
import pytest

pytestmark = pytest.mark.integration


@pytest.mark.skipif(
    os.environ.get("OPENJARVIS_RUN_LOCAL_OLLAMA_E2E") != "1",
    reason="requires explicitly enabled local Ollama models",
)
def test_allowed_local_models_generate_sequentially() -> None:
    host = "http://127.0.0.1:11434"
    timeout = httpx.Timeout(connect=5, read=180, write=10, pool=5)
    with httpx.Client(timeout=timeout, trust_env=False) as client:
        models = {
            item["name"] for item in client.get(f"{host}/api/tags").json()["models"]
        }
        assert {"qwen3.5:9b", "gpt-oss:20b"} <= models
        for model in ("qwen3.5:9b", "gpt-oss:20b"):
            response = client.post(
                f"{host}/api/chat",
                json={
                    "model": model,
                    "messages": [{"role": "user", "content": "Reply with OK."}],
                    "stream": False,
                    "think": False,
                    "options": {"num_predict": 32, "temperature": 0},
                },
            )
            response.raise_for_status()
            assert response.json()["message"]["content"].strip()
