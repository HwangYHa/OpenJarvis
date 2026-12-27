"""Regression coverage for the Personal JARVIS local-only boundary."""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest

from openjarvis.core.config import JarvisConfig
from openjarvis.core.types import Message, Role
from openjarvis.security import setup_security
from openjarvis.security.local_only import LocalOnlyPolicy, LocalOnlyPolicyError


def _config() -> JarvisConfig:
    cfg = JarvisConfig()
    cfg.security.local_only = True
    cfg.security.local_only_engines = ["ollama"]
    cfg.security.local_only_models = ["qwen3.5:9b", "gpt-oss:20b"]
    cfg.engine.default = "ollama"
    return cfg


def _engine(*, engine_id: str = "ollama", models: list[str] | None = None):
    engine = MagicMock()
    engine.engine_id = engine_id
    engine.is_cloud = False
    engine.list_models.return_value = models or ["qwen3.5:9b", "gpt-oss:20b"]
    engine.generate.return_value = {"content": "ok", "usage": {}}
    engine.can_serve.return_value = True
    return engine


def test_hosted_engine_keys_are_denied_before_probe():
    policy = LocalOnlyPolicy.from_config(_config())

    assert policy.allows_engine("ollama")
    assert not policy.allows_engine("nim")
    assert not policy.allows_engine("cloud")
    assert not policy.allows_engine("litellm")


def test_discovery_does_not_construct_hosted_engines(monkeypatch):
    from openjarvis.core.registry import EngineRegistry
    from openjarvis.engine import _discovery

    raw = _engine()
    raw.health.return_value = True
    attempted: list[str] = []

    monkeypatch.setattr(EngineRegistry, "keys", lambda: ["ollama", "nim", "cloud"])
    monkeypatch.setattr(EngineRegistry, "contains", lambda key: key == "ollama")

    def make_engine(key, _cfg):
        attempted.append(key)
        return raw

    monkeypatch.setattr(_discovery, "_make_engine", make_engine)
    result = _discovery.discover_engines(_config())

    assert [key for key, _engine in result] == ["ollama"]
    assert attempted == ["ollama"]


def test_wrapper_filters_models_and_blocks_unapproved_generation():
    raw = _engine(models=["qwen3.5:9b", "gpt-oss:20b", "meta/remote"])
    secured = setup_security(_config(), raw).engine

    assert secured.list_models() == ["qwen3.5:9b", "gpt-oss:20b"]
    secured.generate([Message(role=Role.USER, content="hello")], model="qwen3.5:9b")
    with pytest.raises(LocalOnlyPolicyError, match="allowlist"):
        secured.generate(
            [Message(role=Role.USER, content="hello")], model="meta/remote"
        )
    assert raw.generate.call_count == 1


def test_wrapper_blocks_hosted_engine_without_contacting_it():
    raw = _engine(engine_id="nim")
    raw.is_cloud = True
    cfg = _config()
    cfg.engine.default = "nim"
    secured = setup_security(cfg, raw).engine

    with pytest.raises(LocalOnlyPolicyError, match="Engine"):
        secured.list_models()
    raw.list_models.assert_not_called()


def test_api_hides_unapproved_models_and_rejects_them_before_generation():
    from fastapi.testclient import TestClient

    from openjarvis.server.app import create_app

    raw = _engine(models=["qwen3.5:9b", "gpt-oss:20b", "meta/remote"])
    app = create_app(raw, "qwen3.5:9b", config=_config())
    client = TestClient(app)

    listed = client.get("/v1/models")
    assert listed.status_code == 200
    assert [item["id"] for item in listed.json()["data"]] == [
        "qwen3.5:9b",
        "gpt-oss:20b",
    ]
    blocked = client.post(
        "/v1/chat/completions",
        json={
            "model": "meta/remote",
            "messages": [{"role": "user", "content": "hello"}],
        },
    )
    assert blocked.status_code == 403
    assert raw.generate.call_count == 0
