"""Protected connector embeddings never leave the configured local Ollama."""

from __future__ import annotations

import os
import unittest
from unittest.mock import MagicMock, patch

from openjarvis.connectors.embeddings import OllamaEmbedder, default_embedder
from openjarvis.security.personal import OutboundNetworkPolicy


class EmbedderOutboundPolicyTests(unittest.TestCase):
    def setUp(self):
        self.audit = MagicMock()
        self.policy = OutboundNetworkPolicy(audit_logger=self.audit)

    def test_remote_private_and_credentials_are_denied_before_session(self):
        for host in (
            "http://api.example.test:11434",
            "http://192.168.1.10:11434",
            "http://user:secret@127.0.0.1:11434",
        ):
            with self.subTest(host=host), patch(
                "openjarvis.connectors.embeddings.requests.Session"
            ) as session:
                emb = OllamaEmbedder(host=host, network_policy=self.policy)
                self.assertFalse(emb.is_available())
                self.assertIsNone(emb.embed("private document"))
                session.assert_not_called()
        self.assertEqual(self.audit.log.call_count, 6)
        for entry in self.audit.log.call_args_list:
            self.assertNotIn("secret", entry.args[0].content_preview)
            self.assertNotIn("private document", entry.args[0].content_preview)

    def test_loopback_ignores_proxy_and_refuses_redirect(self):
        response = MagicMock(status_code=302)
        session = MagicMock()
        session.__enter__.return_value = session
        session.get.return_value = response
        session.post.return_value = response
        with (
            patch.dict(os.environ, {"HTTP_PROXY": "http://proxy.example.test"}),
            patch(
                "openjarvis.connectors.embeddings.requests.Session",
                return_value=session,
            ),
        ):
            emb = OllamaEmbedder(network_policy=self.policy)
            self.assertFalse(emb.is_available())
            self.assertIsNone(emb.embed("private document"))
        self.assertFalse(session.trust_env)
        self.assertEqual(
            session.get.call_args.args[0], "http://127.0.0.1:11434/api/tags",
        )
        self.assertEqual(
            session.post.call_args.args[0], "http://127.0.0.1:11434/api/embeddings"
        )
        self.assertFalse(session.get.call_args.kwargs["allow_redirects"])
        self.assertFalse(session.post.call_args.kwargs["allow_redirects"])
        self.assertTrue(any(
            "redirect_not_approved" in call.args[0].content_preview
            for call in self.audit.log.call_args_list
        ))

    def test_local_available_and_embedding_contract(self):
        response = MagicMock(status_code=200)
        response.json.return_value = {"models": [{"name": "nomic-embed-text:latest"}]}
        session = MagicMock()
        session.__enter__.return_value = session
        session.get.return_value = response
        session.post.return_value = MagicMock(
            status_code=200, json=lambda: {"embedding": [1.0, 2.0]},
        )
        with patch(
            "openjarvis.connectors.embeddings.requests.Session",
            return_value=session,
        ):
            emb = OllamaEmbedder(network_policy=self.policy)
            self.assertTrue(emb.is_available())
            self.assertEqual(len(emb.embed("content")), 8)
            self.assertEqual(emb.dim, 2)
        with patch.object(OllamaEmbedder, "is_available", return_value=True):
            self.assertIs(
                default_embedder(network_policy=self.policy)._network_policy,
                self.policy,
            )


if __name__ == "__main__":
    unittest.main()
