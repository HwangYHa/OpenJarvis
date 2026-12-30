"""Approved MCP tool metadata cannot retain bodies or survive expiry."""

from __future__ import annotations

import unittest
from types import SimpleNamespace
from unittest.mock import patch

from openjarvis.security.mcp_catalog import MCPDiscoveryCatalog, canonical_tool_call


class MCPDiscoveryCatalogTests(unittest.TestCase):
    def test_metadata_only_scope_and_expiry(self):
        catalog = MCPDiscoveryCatalog(ttl_seconds=5)
        specs = [
            SimpleNamespace(
                name="read_notes",
                description="secret-description",
                parameters={
                    "properties": {
                        "path": {"type": "string", "default": "secret-body"},
                        "unsafe": {"type": ["string", "null"]},
                    },
                    "required": ["path", {"bad": "unhashable"}],
                },
            ),
            SimpleNamespace(name="bad/name", parameters={}),
        ]
        with patch("openjarvis.security.mcp_catalog.time.monotonic", return_value=100):
            self.assertEqual(catalog.put("desktop", "remote", "config-a", specs), 1)
            actual = catalog.get("desktop", "remote", "config-a")
            self.assertEqual(actual, [{"name": "read_notes", "fields": [
                {"name": "path", "type": "string", "required": True},
                {"name": "unsafe", "type": "unknown", "required": False},
            ]}])
            self.assertNotIn("secret", str(actual))
            self.assertEqual(catalog.get("other", "remote", "config-a"), [])
            actual[0]["fields"][0]["name"] = "changed"
            self.assertEqual(
                catalog.get("desktop", "remote", "config-a")[0]["fields"][0]["name"],
                "path",
            )
            self.assertEqual(catalog.get("desktop", "remote", "config-b"), [])
        with patch("openjarvis.security.mcp_catalog.time.monotonic", return_value=200):
            catalog.put("desktop", "remote", "config-a", specs)
        with patch("openjarvis.security.mcp_catalog.time.monotonic", return_value=206):
            self.assertEqual(catalog.get("desktop", "remote", "config-a"), [])


class MCPArgumentBindingTests(unittest.TestCase):
    def test_canonical_digest_is_order_independent_and_copies_arguments(self):
        original = {"b": [2, {"x": "secret"}], "a": True}
        copy, digest = canonical_tool_call("read_notes", original)
        self.assertEqual(
            digest,
            canonical_tool_call(
                "read_notes", {"a": True, "b": [2, {"x": "secret"}]}
            )[1],
        )
        self.assertNotEqual(
            digest, canonical_tool_call("write_notes", original)[1]
        )
        self.assertNotIn("secret", digest)
        original["b"][1]["x"] = "changed"
        self.assertEqual(copy["b"][1]["x"], "secret")

    def test_rejects_invalid_name_body_depth_and_size(self):
        invalid = [
            ("bad/name", {}),
            ("read_notes", []),
            ("read_notes", {"nested": {1: "value"}}),
            ("read_notes", {"tuple": (1, 2)}),
            ("read_notes", {"number": float("nan")}),
            ("read_notes", {"body": "x" * 4096}),
        ]
        for name, arguments in invalid:
            with self.subTest(name=name, arguments=type(arguments).__name__):
                with self.assertRaises(ValueError):
                    canonical_tool_call(name, arguments)
        nested = {}
        for _ in range(18):
            nested = {"next": nested}
        with self.assertRaises(ValueError):
            canonical_tool_call("read_notes", nested)


if __name__ == "__main__":
    unittest.main()
