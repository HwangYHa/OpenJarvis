"""Hybrid search cannot create an unprotected HTTP client during a secured run."""

from __future__ import annotations

import unittest
from unittest.mock import MagicMock, patch

from openjarvis.agents.hybrid._base import LocalCloudAgent, tavily_search_context
from openjarvis.security.capabilities import CapabilityPolicy
from openjarvis.security.personal import OutboundNetworkPolicy


class _SearchAgent(LocalCloudAgent):
    def _run_paradigm(self, input, context, **kwargs):
        result = tavily_search_context(input)
        return result["text"], {"search_success": result["success"]}


class HybridSearchBoundaryTests(unittest.TestCase):
    def test_granted_capability_does_not_bypass_approval(self):
        policy = CapabilityPolicy(default_deny=True)
        policy.grant("hybrid-guarded", "network:fetch")
        agent = _SearchAgent(
            MagicMock(),
            "test-model",
            cfg={"search_backend": "tavily"},
            capability_policy=policy,
            agent_id="hybrid-guarded",
        )
        audit = MagicMock()
        agent._network_policy = OutboundNetworkPolicy(audit_logger=audit)

        with (
            patch("httpx.Client.get") as direct,
            patch(
                "openjarvis.security.personal._PinnedHTTPSConnection.request"
            ) as pinned,
            patch(
                "openjarvis.tools.web_search.WebSearchTool._duckduckgo_search"
            ) as fallback,
        ):
            result = agent.run("search terms")

        self.assertFalse(result.metadata["search_success"])
        self.assertIn("approval", result.content.lower())
        direct.assert_not_called()
        pinned.assert_not_called()
        fallback.assert_not_called()
        audit.log.assert_called_once()
        event = audit.log.call_args.args[0]
        self.assertIn("approval_bridge_unavailable", event.content_preview)
        self.assertNotIn("search terms", event.content_preview)


if __name__ == "__main__":
    unittest.main()
