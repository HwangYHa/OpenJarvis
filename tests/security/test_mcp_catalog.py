"""Approved MCP tool metadata cannot retain bodies or survive expiry."""

from __future__ import annotations

import unittest
from types import SimpleNamespace
from unittest.mock import patch

from openjarvis.security.mcp_catalog import MCPDiscoveryCatalog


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


if __name__ == "__main__":
    unittest.main()
