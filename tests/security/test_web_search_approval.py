"""Protected search never uses an unapproved provider or SDK fallback."""

from __future__ import annotations

import os
import socket
import unittest
from unittest.mock import MagicMock, patch

import httpx

from openjarvis.security.capabilities import CapabilityPolicy
from openjarvis.security.personal import (
    ApprovalExecutionRegistry,
    ApprovalManager,
    EmergencyStop,
    OutboundNetworkPolicy,
    PolicyDenied,
)
from openjarvis.tools.web_search import SERPLY_SEARCH_URL, WebSearchTool


class TestWebSearchApproval(unittest.TestCase):
    def setUp(self):
        self.policy = OutboundNetworkPolicy(
            search_allowlist=[
                "api.you.com", "api.serply.io", "api.firecrawl.dev",
                "example.org",
            ]
        )
        self.caps = CapabilityPolicy(default_deny=True)
        self.caps.grant("desktop", "internet:search", "api.you.com")
        self.stop = EmergencyStop()
        self.manager = ApprovalManager()
        self.registry = ApprovalExecutionRegistry()
        self.tool = WebSearchTool(
            engine="youcom", network_policy=self.policy,
            capability_policy=self.caps, emergency_stop=self.stop,
        )
        self.tool._approval_manager = self.manager
        self.tool._approval_registry = self.registry

    def _approve(self, request_id: str):
        self.manager.decide(request_id, True)
        return self.registry.execute(request_id, user_id="desktop")

    def test_approval_is_required_and_consumed_once(self):
        pending = self.tool.execute(query="safe test", max_results=2)
        self.assertTrue(pending.metadata["pending"])
        approval_id = pending.metadata["approval_id"]
        self.assertEqual(
            self.manager.pending()[0].target,
            "https://api.you.com/v1/agents/search?query=safe+test&count=2",
        )
        url = "https://api.you.com/v1/agents/search"
        response = httpx.Response(
            200, json={"results": {"web": []}}, request=httpx.Request("GET", url)
        )
        with patch.object(self.policy, "request", return_value=response) as outbound:
            result = self._approve(approval_id)
        self.assertTrue(result.success)
        self.assertEqual(outbound.call_count, 1)
        self.assertEqual(outbound.call_args.args, ("GET", url))
        self.assertEqual(outbound.call_args.kwargs["params"], {
            "query": "safe test", "count": 2,
        })
        self.assertEqual(
            outbound.call_args.kwargs["capability"], "internet:search"
        )
        self.assertIsNone(self.registry.execute(approval_id, user_id="desktop"))

    def test_denied_capability_cancel_and_stop_do_not_send(self):
        with patch.object(self.policy, "request") as outbound:
            pending = self.tool.execute(query="cancel me")
            self.manager.cancel(pending.metadata["approval_id"])
            self.registry.discard(pending.metadata["approval_id"])
            self.assertIsNone(self.registry.execute(
                pending.metadata["approval_id"], user_id="desktop"
            ))

            pending = self.tool.execute(query="capability denied")
            self.manager.decide(pending.metadata["approval_id"], True)
            self.caps.deny("desktop", "internet:search")
            with self.assertRaises(PolicyDenied):
                self.registry.execute(
                    pending.metadata["approval_id"], user_id="desktop"
                )

            pending = self.tool.execute(query="emergency stop")
            self.manager.decide(pending.metadata["approval_id"], True)
            self.stop.activate()
            with self.assertRaises(PolicyDenied):
                self.registry.execute(
                    pending.metadata["approval_id"], user_id="desktop"
                )
        outbound.assert_not_called()

    def test_unsupported_paths_never_fallback(self):
        with (
            patch.object(self.tool, "_fetch_url") as fetch,
            patch.object(self.tool, "_youcom_extract") as extract,
            patch.object(self.tool, "_duckduckgo_search") as ddg,
            patch.object(self.policy, "request") as outbound,
        ):
            pending = self.tool.execute(query="https://example.org/page")
            self.assertTrue(pending.metadata["pending"])
            self.tool._engine = "tavily"
            self.assertFalse(self.tool.execute(query="other provider").success)
        fetch.assert_not_called()
        extract.assert_not_called()
        ddg.assert_not_called()
        outbound.assert_not_called()

    def test_exact_url_is_read_once_without_extractor_or_sdk(self):
        url = "https://example.org/page?q=1"
        self.caps.grant("desktop", "web:read", "example.org")
        pending = self.tool.execute(query=f"Read {url} please")
        self.assertTrue(pending.metadata["pending"])
        request_id = pending.metadata["approval_id"]
        self.assertEqual(self.manager.pending()[0].target, url)
        response = httpx.Response(
            200, text="<h1>Allowed</h1><script>private</script>",
            request=httpx.Request("GET", url),
        )
        with (
            patch.object(self.policy, "request", return_value=response) as outbound,
            patch.object(self.tool, "_youcom_extract") as extract,
            patch.object(self.tool, "_fetch_url") as legacy,
        ):
            result = self._approve(request_id)
        self.assertTrue(result.success)
        self.assertEqual(result.content, "Allowed")
        self.assertEqual(outbound.call_args.args, ("GET", url))
        self.assertEqual(outbound.call_args.kwargs["capability"], "web:read")
        self.assertEqual(outbound.call_args.kwargs["configured_host"], "example.org")
        self.assertIsNone(self.registry.execute(request_id, user_id="desktop"))
        extract.assert_not_called()
        legacy.assert_not_called()

    def test_url_credentials_capability_and_private_dns_fail_before_connect(self):
        invalid = self.tool.execute(query="https://user:secret@example.org/page")
        self.assertFalse(invalid.success)
        self.assertEqual(self.manager.pending(), [])

        url = "https://example.org/page"
        pending = self.tool.execute(query=url)
        with patch.object(self.policy, "request") as outbound:
            with self.assertRaises(PolicyDenied):
                self._approve(pending.metadata["approval_id"])
        outbound.assert_not_called()

        self.caps.grant("desktop", "web:read", "example.org")
        pending = self.tool.execute(query=url)
        with (
            patch.object(socket, "getaddrinfo", return_value=[
                (None, None, None, None, ("10.0.0.9", 443)),
            ]),
            patch("openjarvis.security.personal._PinnedHTTPSConnection") as connect,
        ):
            with self.assertRaises(PolicyDenied):
                self._approve(pending.metadata["approval_id"])
        connect.assert_not_called()

    def test_redirect_does_not_connect_to_second_destination(self):
        self.caps.grant("desktop", "web:read", "example.org")
        pending = self.tool.execute(query="https://example.org/redirect")
        redirect = MagicMock(status=302)
        redirect.read.return_value = b""
        redirect.getheaders.return_value = [
            ("Location", "http://127.0.0.1/private")
        ]
        with (
            patch.object(socket, "getaddrinfo", return_value=[
                (None, None, None, None, ("8.8.8.8", 443)),
            ]),
            patch("openjarvis.security.personal._PinnedHTTPSConnection") as connect,
            patch("openjarvis.security.personal._PinnedHTTPConnection") as plain,
        ):
            connect.return_value.getresponse.return_value = redirect
            with self.assertRaises(PolicyDenied):
                self._approve(pending.metadata["approval_id"])
        connect.return_value.request.assert_called_once()
        plain.assert_not_called()

    def test_allowlist_denial_happens_before_dns(self):
        self.caps.grant("desktop", "web:read", "example.org")
        self.policy.search_allowlist = frozenset({"api.you.com"})
        pending = self.tool.execute(query="https://example.org/page")
        with (
            patch.object(socket, "getaddrinfo") as dns,
            patch("openjarvis.security.personal._PinnedHTTPSConnection") as connect,
        ):
            with self.assertRaises(PolicyDenied):
                self._approve(pending.metadata["approval_id"])
        dns.assert_not_called()
        connect.assert_not_called()

    def test_cancelled_url_does_not_read(self):
        pending = self.tool.execute(query="https://example.org/page")
        request_id = pending.metadata["approval_id"]
        self.manager.cancel(request_id)
        self.registry.discard(request_id)
        with patch.object(self.policy, "request") as outbound:
            self.assertIsNone(self.registry.execute(request_id, user_id="desktop"))
        outbound.assert_not_called()

    def test_serply_uses_approved_pinned_endpoint_once(self):
        self.tool._engine = "serply"
        self.tool._serply_api_key = "private-serply-key"
        self.tool._serply_location = "KR"
        self.caps.grant("desktop", "internet:search", "api.serply.io")
        pending = self.tool.execute(query="site:example.org recent", max_results=3)
        request_id = pending.metadata["approval_id"]
        self.assertEqual(
            self.manager.pending()[0].target,
            f"{SERPLY_SEARCH_URL}?q=site%3Aexample.org+recent&num=3",
        )
        response = httpx.Response(
            200, json={"results": [{"title": "Result", "link": "https://a.test"}]},
            request=httpx.Request("GET", SERPLY_SEARCH_URL),
        )
        with (
            patch.object(self.policy, "request", return_value=response) as outbound,
            patch.object(self.tool, "_duckduckgo_search") as fallback,
        ):
            result = self._approve(request_id)
        self.assertTrue(result.success)
        self.assertIn("Result", result.content)
        self.assertEqual(result.metadata["engine"], "serply")
        self.assertEqual(outbound.call_args.args, ("GET", SERPLY_SEARCH_URL))
        self.assertEqual(outbound.call_args.kwargs["params"], {
            "q": "site:example.org recent", "num": 3,
        })
        self.assertEqual(
            outbound.call_args.kwargs["headers"]["X-Api-Key"],
            "private-serply-key",
        )
        self.assertEqual(
            outbound.call_args.kwargs["headers"]["X-Proxy-Location"], "KR"
        )
        fallback.assert_not_called()
        self.assertIsNone(self.registry.execute(request_id, user_id="desktop"))

    def test_serply_denied_or_missing_key_never_sends(self):
        self.tool._engine = "serply"
        self.tool._serply_api_key = None
        with patch.object(self.policy, "request") as outbound:
            self.assertFalse(self.tool.execute(query="no key").success)
            self.tool._serply_api_key = "private-serply-key"
            pending = self.tool.execute(query="denied")
            self.manager.decide(pending.metadata["approval_id"], True)
            with self.assertRaises(PolicyDenied):
                self.registry.execute(
                    pending.metadata["approval_id"], user_id="desktop"
                )
        outbound.assert_not_called()

    def test_serply_audit_excludes_key_query_and_response(self):
        audit = MagicMock()
        self.policy._audit_logger = audit
        self.tool._engine = "serply"
        self.tool._serply_api_key = "private-serply-key"
        self.caps.grant("desktop", "internet:search", "api.serply.io")
        pending = self.tool.execute(query="private-search-query")
        raw = MagicMock(status=200)
        raw.read.return_value = b'{"results": []}'
        raw.getheaders.return_value = [("Content-Type", "application/json")]
        with (
            patch.dict(os.environ, {"HTTPS_PROXY": "http://proxy.invalid:8080"}),
            patch.object(socket, "getaddrinfo", return_value=[
                (None, None, None, None, ("8.8.8.8", 443)),
            ]),
            patch("openjarvis.security.personal._PinnedHTTPSConnection") as connect,
        ):
            connect.return_value.getresponse.return_value = raw
            self.assertTrue(self._approve(pending.metadata["approval_id"]).success)
        self.assertEqual(connect.call_args.kwargs["pinned_ip"], "8.8.8.8")
        recorded = " ".join(str(call) for call in audit.log.call_args_list)
        self.assertIn("web_search.serply", recorded)
        self.assertNotIn("private-serply-key", recorded)
        self.assertNotIn("private-search-query", recorded)
        self.assertNotIn("results", recorded)

    def test_firecrawl_post_requires_approval_and_preserves_response(self):
        self.tool._engine = "firecrawl"
        self.tool._firecrawl_api_key = "private-firecrawl-key"
        self.caps.grant("desktop", "internet:search", "api.firecrawl.dev")
        pending = self.tool.execute(query="safe query", max_results=4)
        request_id = pending.metadata["approval_id"]
        endpoint = "https://api.firecrawl.dev/v2/search"
        self.assertEqual(self.manager.pending()[0].target, endpoint)
        self.assertIn("safe query", self.manager.pending()[0].reason)
        response = httpx.Response(
            200,
            json={
                "data": {"web": [{
                    "title": "Result", "url": "https://example.org/page",
                    "description": "Found it",
                }]},
                "creditsUsed": 1,
            },
            request=httpx.Request("POST", endpoint),
        )
        with (
            patch.object(self.policy, "request", return_value=response) as outbound,
            patch.object(self.tool, "_duckduckgo_search") as fallback,
        ):
            result = self._approve(request_id)
        self.assertTrue(result.success)
        self.assertIn("Result", result.content)
        self.assertEqual(result.metadata["credits"], 1)
        self.assertEqual(outbound.call_args.args, ("POST", endpoint))
        self.assertEqual(outbound.call_args.kwargs["json"], {
            "query": "safe query", "limit": 4, "origin": "openjarvis",
        })
        self.assertEqual(
            outbound.call_args.kwargs["headers"]["Authorization"],
            "Bearer private-firecrawl-key",
        )
        fallback.assert_not_called()
        self.assertIsNone(self.registry.execute(request_id, user_id="desktop"))

    def test_firecrawl_custom_endpoint_and_missing_key_fail_closed(self):
        self.tool._engine = "firecrawl"
        self.tool._firecrawl_api_key = None
        with patch.object(self.policy, "request") as outbound:
            self.assertFalse(self.tool.execute(query="no key").success)
            self.tool._firecrawl_api_key = "private-firecrawl-key"
            self.tool._firecrawl_self_hosted = True
            self.tool._firecrawl_api_url = "http://user:secret@localhost:3002"
            self.assertFalse(self.tool.execute(query="self hosted").success)
        outbound.assert_not_called()
        self.assertEqual(self.manager.pending(), [])

    def test_firecrawl_audit_excludes_key_query_body_and_response(self):
        audit = MagicMock()
        self.policy._audit_logger = audit
        self.tool._engine = "firecrawl"
        self.tool._firecrawl_api_key = "private-firecrawl-key"
        self.caps.grant("desktop", "internet:search", "api.firecrawl.dev")
        pending = self.tool.execute(query="private-firecrawl-query")
        raw = MagicMock(status=200)
        raw.read.return_value = b'{"data":{"web":[]},"creditsUsed":2}'
        raw.getheaders.return_value = [("Content-Type", "application/json")]
        with (
            patch.dict(os.environ, {"HTTPS_PROXY": "http://proxy.invalid:8080"}),
            patch.object(socket, "getaddrinfo", return_value=[
                (None, None, None, None, ("8.8.8.8", 443)),
            ]),
            patch("openjarvis.security.personal._PinnedHTTPSConnection") as connect,
        ):
            connect.return_value.getresponse.return_value = raw
            result = self._approve(pending.metadata["approval_id"])
        self.assertTrue(result.success)
        self.assertEqual(connect.call_args.kwargs["pinned_ip"], "8.8.8.8")
        self.assertEqual(
            connect.return_value.request.call_args.kwargs["headers"]["Authorization"],
            "Bearer private-firecrawl-key",
        )
        recorded = " ".join(str(call) for call in audit.log.call_args_list)
        self.assertIn("web_search.firecrawl", recorded)
        for secret in (
            "private-firecrawl-key", "private-firecrawl-query", "creditsUsed"
        ):
            self.assertNotIn(secret, recorded)

    def test_firecrawl_capability_revoked_before_post(self):
        self.tool._engine = "firecrawl"
        self.tool._firecrawl_api_key = "private-firecrawl-key"
        self.caps.grant("desktop", "internet:search", "api.firecrawl.dev")
        pending = self.tool.execute(query="one time")
        self.caps.deny("desktop", "internet:search")
        with patch.object(self.policy, "request") as outbound:
            with self.assertRaises(PolicyDenied):
                self._approve(pending.metadata["approval_id"])
        outbound.assert_not_called()

    def test_missing_registry_fails_closed(self):
        self.tool._approval_registry = None
        with patch.object(self.policy, "request") as outbound:
            result = self.tool.execute(query="unavailable")
        self.assertFalse(result.success)
        outbound.assert_not_called()

    def test_private_dns_is_blocked_after_approval_before_connect(self):
        pending = self.tool.execute(query="private dns")
        with (
            patch.object(socket, "getaddrinfo", return_value=[
                (None, None, None, None, ("10.0.0.9", 443)),
            ]),
            patch("openjarvis.security.personal._PinnedHTTPSConnection") as connect,
        ):
            with self.assertRaises(PolicyDenied):
                self._approve(pending.metadata["approval_id"])
        connect.assert_not_called()


if __name__ == "__main__":
    unittest.main()
