"""Local-Only Ollama must use literal loopback without proxy forwarding."""

from __future__ import annotations

import os
import unittest
from unittest.mock import MagicMock, patch

import httpx

from openjarvis.core.config import JarvisConfig
from openjarvis.engine._discovery import _make_engine
from openjarvis.engine.multi import MultiEngine
from openjarvis.engine.ollama import OllamaEngine
from openjarvis.security.local_only import (
    LocalOnlyEngine,
    LocalOnlyPolicy,
    LocalOnlyPolicyError,
)


def _policy() -> LocalOnlyPolicy:
    return LocalOnlyPolicy(enabled=True, engines=("ollama",), models=("local",))


class LocalOllamaTransportTests(unittest.TestCase):
    def test_multi_constructor_checks_policy_before_model_listing(self):
        hosted = MagicMock()
        hosted.is_cloud = True
        with self.assertRaises(LocalOnlyPolicyError):
            MultiEngine([("cloud", hosted)], local_only_policy=_policy())
        hosted.list_models.assert_not_called()

        with (
            patch.object(httpx, "Client") as client,
            patch.object(
                OllamaEngine, "list_models", return_value=["local"]
            ) as listing,
        ):
            remote = OllamaEngine(host="http://192.168.1.3:11434")
            with self.assertRaises(LocalOnlyPolicyError):
                MultiEngine([("ollama", remote)], local_only_policy=_policy())
            listing.assert_not_called()
            client.return_value.get.assert_not_called()

    def test_multi_refresh_rechecks_endpoint_before_model_listing(self):
        with (
            patch.object(httpx, "Client") as client,
            patch.object(
                OllamaEngine, "list_models", return_value=["local"]
            ) as listing,
        ):
            local = OllamaEngine(host="localhost:11434")
            multi = MultiEngine([("ollama", local)], local_only_policy=_policy())
            self.assertEqual(listing.call_count, 1)
            local._host = "http://192.168.1.3:11434"
            with self.assertRaises(LocalOnlyPolicyError):
                multi.list_models()
            with self.assertRaises(LocalOnlyPolicyError):
                multi._engine_for("new-model")
            with self.assertRaises(LocalOnlyPolicyError):
                multi.generate([], model="local")
            with self.assertRaises(LocalOnlyPolicyError):
                multi.health()
            self.assertEqual(listing.call_count, 1)
            client.return_value.get.assert_not_called()

    def test_programmatic_multi_pins_ollama_and_rechecks_before_dispatch(self):
        with (
            patch.object(httpx, "Client") as client,
            patch.object(OllamaEngine, "list_models", return_value=["local"]),
        ):
            local = OllamaEngine(host="http://localhost:11434")
            multi = MultiEngine([("ollama", local)])
            wrapped = LocalOnlyEngine(multi, _policy(), "multi")
            self.assertEqual(local._host, "http://127.0.0.1:11434")
            self.assertFalse(client.call_args.kwargs["trust_env"])
            local._host = "http://192.168.1.3:11434"
            with self.assertRaises(LocalOnlyPolicyError):
                wrapped.generate([], model="local")
            with self.assertRaises(LocalOnlyPolicyError):
                wrapped.list_models()
            with self.assertRaises(LocalOnlyPolicyError):
                wrapped.health()
            client.return_value.post.assert_not_called()

    def test_programmatic_multi_rejects_remote_ollama_and_hosted_entries(self):
        with (
            patch.object(httpx, "Client") as client,
            patch.object(OllamaEngine, "list_models", return_value=["local"]),
        ):
            remote = OllamaEngine(host="http://192.168.1.3:11434")
            multi = MultiEngine([("ollama", remote)])
            with self.assertRaises(LocalOnlyPolicyError):
                LocalOnlyEngine(multi, _policy(), "multi")
            client.return_value.get.assert_not_called()

        hosted = MagicMock()
        hosted.is_cloud = True
        hosted.list_models.return_value = []
        multi = MultiEngine([("cloud", hosted)])
        with self.assertRaises(LocalOnlyPolicyError):
            LocalOnlyEngine(multi, _policy(), "multi")
        hosted.health.assert_not_called()

    def test_multi_engine_rechecks_model_and_selected_backend(self):
        local = MagicMock()
        local.engine_id = "ollama"
        local.is_cloud = False
        local.list_models.return_value = ["local", "unapproved"]
        multi = MultiEngine([("ollama", local)])
        wrapped = LocalOnlyEngine(multi, _policy(), "multi")
        self.assertEqual(wrapped.list_models(), ["local"])
        with self.assertRaises(LocalOnlyPolicyError):
            wrapped.generate([], model="unapproved")
        local.generate.assert_not_called()

        hosted = MagicMock()
        hosted.engine_id = "cloud"
        hosted.is_cloud = True
        multi._model_map["local"] = hosted
        with self.assertRaises(LocalOnlyPolicyError):
            wrapped.generate([], model="local")
        hosted.generate.assert_not_called()

    def test_discovery_guards_ollama_before_health_probe(self):
        config = JarvisConfig()
        config.security.local_only = True
        config.engine.ollama_host = "http://192.168.1.3:11434"
        with (
            patch(
                "openjarvis.engine._discovery.EngineRegistry.get",
                return_value=OllamaEngine,
            ),
            patch.object(httpx, "Client") as client,
        ):
            with self.assertRaises(ValueError):
                _make_engine("ollama", config)
            client.return_value.get.assert_not_called()

        config.engine.ollama_host = "http://localhost:11434"
        with (
            patch(
                "openjarvis.engine._discovery.EngineRegistry.get",
                return_value=OllamaEngine,
            ),
            patch.object(httpx, "Client") as client,
        ):
            engine = _make_engine("ollama", config)
            self.assertEqual(engine._host, "http://127.0.0.1:11434")
            self.assertFalse(client.call_args.kwargs["trust_env"])

    def test_remote_and_url_credentials_rejected_before_inference(self):
        for host in (
            "https://example.test:11434",
            "http://192.168.1.3:11434",
            "http://user:secret@127.0.0.1:11434",
            "http://127.0.0.1:0",
        ):
            with self.subTest(host=host), patch.object(httpx, "Client") as client:
                engine = OllamaEngine(host=host)
                with self.assertRaises(LocalOnlyPolicyError):
                    LocalOnlyEngine(engine, _policy(), "ollama")
                client.return_value.post.assert_not_called()
                client.return_value.get.assert_not_called()

    def test_loopback_pinned_and_both_clients_ignore_proxy(self):
        with (
            patch.dict(os.environ, {"HTTP_PROXY": "http://proxy.test:8080"}),
            patch.object(httpx, "Client") as client,
            patch.object(httpx, "AsyncClient") as async_client,
        ):
            inner = OllamaEngine(host="http://localhost:11434")
            wrapped = LocalOnlyEngine(inner, _policy(), "ollama")
            self.assertEqual(inner._host, "http://127.0.0.1:11434")
            self.assertIs(wrapped._inner, inner)
            self.assertFalse(client.call_args.kwargs["trust_env"])
            self.assertFalse(client.call_args.kwargs["follow_redirects"])
            inner._make_async_client()
            self.assertFalse(async_client.call_args.kwargs["trust_env"])

    def test_changed_endpoint_fails_before_any_engine_call(self):
        with patch.object(httpx, "Client") as client:
            inner = OllamaEngine(host="127.0.0.1:11434")
            wrapped = LocalOnlyEngine(inner, _policy(), "ollama")
            inner._host = "http://example.test:11434"
            with self.assertRaises(LocalOnlyPolicyError):
                wrapped.generate([], model="local")
            for operation in (wrapped.health, wrapped.list_models):
                with self.assertRaises(LocalOnlyPolicyError):
                    operation()
            with self.assertRaises(LocalOnlyPolicyError):
                wrapped.can_serve("local")
            client.return_value.post.assert_not_called()
            client.return_value.get.assert_not_called()


if __name__ == "__main__":
    unittest.main()
