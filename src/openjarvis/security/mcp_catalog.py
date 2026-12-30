"""Short-lived, metadata-only catalog of approved MCP tool discoveries."""

from __future__ import annotations

import hashlib
import json
import re
import threading
import time
from typing import Any, Iterable

_NAME = re.compile(r"[A-Za-z0-9_.-]{1,128}\Z")
_FIELD = re.compile(r"[A-Za-z0-9_.-]{1,64}\Z")
_TYPES = frozenset({
    "string", "number", "integer", "boolean", "array", "object", "null",
})


def _metadata(specs: Iterable[Any]) -> list[dict[str, Any]]:
    tools: list[dict[str, Any]] = []
    seen: set[str] = set()
    for spec in specs:
        if len(tools) >= 64:
            break
        name = getattr(spec, "name", None)
        if not isinstance(name, str) or not _NAME.fullmatch(name) or name in seen:
            continue
        seen.add(name)
        schema = getattr(spec, "parameters", None)
        schema = schema if isinstance(schema, dict) else {}
        properties = schema.get("properties", {})
        properties = properties if isinstance(properties, dict) else {}
        required = schema.get("required", [])
        required = (
            {name for name in required[:64] if isinstance(name, str)}
            if isinstance(required, list) else set()
        )
        fields: list[dict[str, Any]] = []
        for field, definition in properties.items():
            if len(fields) >= 64:
                break
            if not isinstance(field, str) or not _FIELD.fullmatch(field):
                continue
            kind = definition.get("type") if isinstance(definition, dict) else None
            fields.append({
                "name": field,
                "type": kind if isinstance(kind, str) and kind in _TYPES else "unknown",
                "required": field in required,
            })
        tools.append({"name": name, "fields": fields})
    return tools


def canonical_tool_call(
    tool_name: str, arguments: dict[str, Any],
) -> tuple[dict[str, Any], str]:
    """Copy bounded JSON arguments and hash the exact tool invocation.

    The returned copy is the only payload an approved continuation may send.
    The digest can be shown in approval metadata without exposing the body.
    """
    if not isinstance(tool_name, str) or not _NAME.fullmatch(tool_name):
        raise ValueError("Invalid MCP tool name")
    if not isinstance(arguments, dict):
        raise ValueError("MCP tool arguments must be an object")

    def check_json(value: Any, depth: int = 0) -> None:
        if depth > 16:
            raise ValueError("MCP tool arguments are too deeply nested")
        if isinstance(value, dict):
            if not all(isinstance(key, str) for key in value):
                raise ValueError("MCP argument names must be strings")
            for item in value.values():
                check_json(item, depth + 1)
        elif isinstance(value, list):
            for item in value:
                check_json(item, depth + 1)
        elif value is not None and not isinstance(
            value, (str, int, float, bool)
        ):
            raise ValueError("MCP tool arguments must be JSON values")

    check_json(arguments)
    try:
        encoded = json.dumps(
            {"name": tool_name, "arguments": arguments},
            sort_keys=True, separators=(",", ":"), allow_nan=False,
        ).encode("utf-8")
    except (TypeError, ValueError, RecursionError) as exc:
        raise ValueError("MCP tool arguments must be finite JSON") from exc
    if len(encoded) > 4096:
        raise ValueError("MCP tool arguments exceed the size limit")
    normalized = json.loads(encoded)
    digest = hashlib.sha256(encoded).hexdigest()
    return normalized["arguments"], digest


class MCPDiscoveryCatalog:
    """Store only bounded field metadata; no token, argument or response body."""

    def __init__(self, *, ttl_seconds: float = 300.0) -> None:
        self._ttl_seconds = ttl_seconds
        self._entries: dict[
            tuple[str, str], tuple[str, float, list[dict[str, Any]]]
        ] = {}
        self._lock = threading.Lock()

    def put(
        self, user_id: str, server_name: str, fingerprint: str, specs: Iterable[Any]
    ) -> int:
        tools = _metadata(specs)
        with self._lock:
            self._entries[(user_id, server_name)] = (
                fingerprint, time.monotonic() + self._ttl_seconds, tools
            )
        return len(tools)

    def get(
        self, user_id: str, server_name: str, fingerprint: str
    ) -> list[dict[str, Any]]:
        with self._lock:
            entry = self._entries.get((user_id, server_name))
            if entry is None:
                return []
            bound, expires_at, tools = entry
            if expires_at <= time.monotonic() or bound != fingerprint:
                self._entries.pop((user_id, server_name), None)
                return []
            return [{"name": tool["name"], "fields": [
                dict(field) for field in tool["fields"]
            ]} for tool in tools]

    def clear(self) -> None:
        with self._lock:
            self._entries.clear()
