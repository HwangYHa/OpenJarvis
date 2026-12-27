"""Local-only inference policy and engine wrapper.

This is deliberately an inference boundary, not a general internet kill switch.
Search and approved connectors can remain separately policy-controlled while
hosted model engines and unapproved model identifiers fail closed.
"""

from __future__ import annotations

from collections.abc import AsyncIterator, Sequence
from typing import Any, Dict, List

from openjarvis.core.types import Message
from openjarvis.engine._base import InferenceEngine
from openjarvis.engine._stubs import StreamChunk


class LocalOnlyPolicyError(ValueError):
    """Raised before a forbidden engine or model can make a network request."""


class LocalOnlyPolicy:
    """Allow only configured local inference engines and model IDs."""

    _HOSTED_ENGINE_KEYS = frozenset({"cloud", "litellm", "nim", "gemma_cpp"})

    def __init__(self, *, enabled: bool, engines: Sequence[str], models: Sequence[str]):
        self.enabled = enabled
        self.engines = frozenset(engines)
        self.models = frozenset(models)

    @classmethod
    def from_config(cls, config: Any) -> "LocalOnlyPolicy":
        security = getattr(config, "security", None)
        # Programmatic server construction without a config must not quietly
        # re-enable cloud inference.  These are the SecurityConfig defaults.
        if security is None:
            return cls(
                enabled=True,
                engines=("ollama",),
                models=("qwen3.5:9b", "gpt-oss:20b"),
            )
        return cls(
            enabled=bool(getattr(security, "local_only", False)),
            engines=getattr(security, "local_only_engines", ("ollama",)),
            models=getattr(security, "local_only_models", ()),
        )

    def allows_engine(self, key: str, engine: Any | None = None) -> bool:
        if not self.enabled:
            return True
        # Local-only means no hosted backend, rather than only one local
        # implementation. This preserves self-hosted vLLM/llama.cpp support
        # while blocking every in-tree hosted engine before its health probe.
        # ``is_cloud`` is a boolean engine contract.  Treat only a literal
        # True as hosted; truthy mocks/proxies must not turn local engines
        # into a denial or make test/adapter behaviour depend on magic truth.
        return key not in self._HOSTED_ENGINE_KEYS and getattr(
            engine, "is_cloud", False
        ) is not True

    def allows_model(self, model: str) -> bool:
        return not self.enabled or not self.models or model in self.models

    def require_engine(self, key: str, engine: Any | None = None) -> None:
        if not self.allows_engine(key, engine):
            raise LocalOnlyPolicyError(
                f"Engine {key!r} is blocked by the local-only policy"
            )

    def require_model(self, model: str) -> None:
        if not self.allows_model(model):
            raise LocalOnlyPolicyError(
                f"Model {model!r} is not in the local-only model allowlist"
            )


class LocalOnlyEngine(InferenceEngine):
    """Runtime backstop for every inference call sharing the configured engine."""

    def __init__(
        self, engine: InferenceEngine, policy: LocalOnlyPolicy, key: str
    ) -> None:
        self._inner = engine
        self._policy = policy
        self._key = key

    @property
    def engine_id(self):  # type: ignore[override]
        return self._inner.engine_id

    @property
    def is_cloud(self) -> bool:
        return bool(getattr(self._inner, "is_cloud", False))

    def _check(self, model: str) -> None:
        self._policy.require_engine(self._key, self._inner)
        self._policy.require_model(model)
        # MultiEngine has no single network identity. Validate its selected
        # backend immediately before a request so a stale model map cannot
        # turn an allowed local model name into a hosted call.
        from openjarvis.engine.multi import MultiEngine

        if isinstance(self._inner, MultiEngine):
            routed = self._inner._engine_for(model)
            if not self._policy.allows_engine(
                str(getattr(routed, "engine_id", "")), routed
            ):
                raise LocalOnlyPolicyError(
                    f"Model {model!r} resolved to a non-Ollama backend"
                )

    def generate(
        self, messages: Sequence[Message], *, model: str, **kwargs: Any
    ) -> Dict[str, Any]:
        self._check(model)
        return self._inner.generate(messages, model=model, **kwargs)

    async def stream(
        self, messages: Sequence[Message], *, model: str, **kwargs: Any
    ) -> AsyncIterator[str]:
        self._check(model)
        async for token in self._inner.stream(messages, model=model, **kwargs):
            yield token

    async def stream_full(
        self, messages: Sequence[Message], *, model: str, **kwargs: Any
    ) -> AsyncIterator[StreamChunk]:
        self._check(model)
        async for chunk in self._inner.stream_full(messages, model=model, **kwargs):
            yield chunk

    def list_models(self) -> List[str]:
        self._policy.require_engine(self._key, self._inner)
        models = self._inner.list_models()
        owner = getattr(self._inner, "engine_key_for", None)
        return [
            model
            for model in models
            if self._policy.allows_model(model)
            and (
                not callable(owner)
                or self._policy.allows_engine(str(owner(model)))
            )
        ]

    def health(self) -> bool:
        return self._policy.allows_engine(
            self._key, self._inner
        ) and self._inner.health()

    def can_serve(self, model: str) -> bool:
        return (
            self._policy.allows_engine(self._key, self._inner)
            and self._policy.allows_model(model)
            and self._inner.can_serve(model)
        )

    def close(self) -> None:
        self._inner.close()

