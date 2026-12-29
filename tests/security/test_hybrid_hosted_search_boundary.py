"""Hosted search cannot transmit a prompt during a protected hybrid run."""

from __future__ import annotations

import unittest
from unittest.mock import MagicMock

from openjarvis.agents.hybrid._base import LocalCloudAgent, build_web_search_tool
from openjarvis.security.capabilities import CapabilityPolicy
from openjarvis.security.personal import OutboundNetworkPolicy, PolicyDenied


class _HostedSearchAgent(LocalCloudAgent):
    def _run_paradigm(self, input, context, **kwargs):
        variant = kwargs["variant"]
        if variant == "anthropic_single":
            self._call_anthropic(
                "model", user=input, tools=[build_web_search_tool()]
            )
        elif variant == "anthropic_agent":
            self._call_anthropic_agent(
                "model", user=input, tools=[build_web_search_tool()]
            )
        elif variant == "openai":
            self._call_openai_agent("model", user=input)
        else:
            self._call_gemini_agent("model", user=input)
        return "unexpected search", {}


class HostedSearchBoundaryTests(unittest.TestCase):
    def test_provider_search_denied_before_sdk_dispatch(self):
        capabilities = CapabilityPolicy(default_deny=True)
        capabilities.grant("hybrid-guarded", "network:fetch")
        audit = MagicMock()
        policy = OutboundNetworkPolicy(audit_logger=audit)
        agent = _HostedSearchAgent(
            MagicMock(), "model", capability_policy=capabilities,
            agent_id="hybrid-guarded",
        )
        agent._network_policy = policy

        for variant in (
            "anthropic_single", "anthropic_agent", "openai", "gemini"
        ):
            with self.subTest(variant=variant):
                with self.assertRaisesRegex(PolicyDenied, "approval bridge"):
                    agent.run("private prompt", variant=variant)

        self.assertEqual(audit.log.call_count, 4)
        for entry in audit.log.call_args_list:
            event = entry.args[0]
            self.assertIn("approval_bridge_unavailable", event.content_preview)
            self.assertNotIn("private prompt", event.content_preview)


if __name__ == "__main__":
    unittest.main()
