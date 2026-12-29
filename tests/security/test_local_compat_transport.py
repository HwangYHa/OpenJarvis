"""Local-Only compatible engines reject remote discovery and proxy forwarding."""

from __future__ import annotations

import os
import unittest
from unittest.mock import patch

import httpx

from openjarvis.core.config import JarvisConfig
from openjarvis.engine._discovery import _make_engine
from openjarvis.engine._openai_compat import _OpenAICompatibleEngine
from openjarvis.engine.multi import MultiEngine
from openjarvis.security.local_only import (
    LocalOnlyEngine,
    LocalOnlyPolicy,
    LocalOnlyPolicyError,
)


class VllmEngine(_OpenAICompatibleEngine):
    engine_id = "vllm"


class LmStudioEngine(_OpenAICompatibleEngine):
    engine_id = "lmstudio"


class LocalCompatTransportTests(unittest.TestCase):
    def _policy(self):
        return LocalOnlyPolicy(
            enabled=True, engines=("vllm", "lmstudio"), models=("local",)
        )

    def test_discovery_blocks_remote_before_health_probe(self):
        for key, engine_cls in (("vllm", VllmEngine), ("lmstudio", LmStudioEngine)):
            with self.subTest(engine=key):
                config = JarvisConfig()
                config.security.local_only = True
                setattr(config.engine, f"{key}_host", "http://192.168.1.3:1234")
                with (
                    patch(
                        "openjarvis.engine._discovery.EngineRegistry.get",
                        return_value=engine_cls,
                    ),
                    patch.object(httpx, "Client") as client,
                ):
                    with self.assertRaises(ValueError):
                        _make_engine(key, config)
                    client.return_value.get.assert_not_called()

    def test_direct_wrapper_rejects_remote_and_credentials(self):
        for host in (
            "https://localhost:1234",
            "http://192.168.1.3:1234",
            "http://user:secret@localhost:1234",
            "http://localhost:1234/v1",
        ):
            with self.subTest(host=host), patch.object(httpx, "Client") as client:
                engine = LmStudioEngine(host=host)
                with self.assertRaises(LocalOnlyPolicyError):
                    LocalOnlyEngine(engine, self._policy(), "lmstudio")
                client.return_value.get.assert_not_called()

    def test_proxy_disabled_for_sync_and_async_clients(self):
        with (
            patch.dict(os.environ, {"HTTP_PROXY": "http://proxy.test:8080"}),
            patch.object(httpx, "Client") as client,
            patch.object(httpx, "AsyncClient") as async_client,
        ):
            engine = VllmEngine(host="http://localhost:8000", api_key="test-key")
            wrapped = LocalOnlyEngine(engine, self._policy(), "vllm")
            self.assertEqual(engine._host, "http://127.0.0.1:8000")
            self.assertFalse(client.call_args.kwargs["trust_env"])
            self.assertFalse(client.call_args.kwargs["follow_redirects"])
            self.assertEqual(
                client.call_args.kwargs["headers"],
                {"Authorization": "Bearer test-key"},
            )
            engine._make_async_client()
            self.assertFalse(async_client.call_args.kwargs["trust_env"])
            engine._host = "http://example.test:8000"
            with self.assertRaises(LocalOnlyPolicyError):
                wrapped.generate([], model="local")
            client.return_value.post.assert_not_called()

    def test_multi_checks_compatible_engine_before_listing(self):
        with (
            patch.object(httpx, "Client") as client,
            patch.object(
                VllmEngine, "list_models", return_value=["local"]
            ) as listing,
        ):
            remote = VllmEngine(host="http://192.168.1.3:8000")
            with self.assertRaises(LocalOnlyPolicyError):
                MultiEngine([("vllm", remote)], local_only_policy=self._policy())
            listing.assert_not_called()
            local = VllmEngine(host="http://localhost:8000")
            multi = MultiEngine([("vllm", local)], local_only_policy=self._policy())
            self.assertEqual(listing.call_count, 1)
            local._host = "http://example.test:8000"
            with self.assertRaises(LocalOnlyPolicyError):
                multi.list_models()
            with self.assertRaises(LocalOnlyPolicyError):
                multi.generate([], model="local")
            self.assertEqual(listing.call_count, 1)
            client.return_value.post.assert_not_called()


if __name__ == "__main__":
    unittest.main()
