"""Memory-only, narrowly scoped authorization for OAuth token refresh."""

from __future__ import annotations

import hashlib
import hmac
import threading
import time
from dataclasses import dataclass

from openjarvis.security.personal import PolicyDenied


@dataclass(frozen=True)
class _Lease:
    user_id: str
    endpoint: str
    client_id: str
    token_digest: bytes
    expires_at: float


class OAuthRefreshLeases:
    """Allow refresh of the exact consented provider account for at most 24 h.

    No lease survives a backend restart. The refresh token itself is never
    stored in the lease or exposed to the browser.
    """

    def __init__(self, *, ttl_seconds: float = 24 * 3600) -> None:
        self._ttl = min(ttl_seconds, 24 * 3600)
        self._leases: dict[str, _Lease] = {}
        self._lock = threading.Lock()

    def issue(
        self, provider: str, endpoint: str, client_id: str,
        refresh_token: str, user_id: str,
    ) -> None:
        if not all((provider, endpoint, client_id, refresh_token, user_id)):
            raise PolicyDenied("OAuth refresh grant requires complete account identity")
        with self._lock:
            self._leases[provider] = _Lease(
                user_id, endpoint, client_id,
                hashlib.sha256(refresh_token.encode()).digest(),
                time.monotonic() + self._ttl,
            )

    def require(
        self, provider: str, endpoint: str, client_id: str,
        refresh_token: str,
    ) -> str:
        with self._lock:
            lease = self._leases.get(provider)
            if lease is None or lease.expires_at <= time.monotonic():
                self._leases.pop(provider, None)
                raise PolicyDenied("OAuth refresh requires renewed desktop approval")
            if (
                lease.endpoint != endpoint or lease.client_id != client_id
                or not hmac.compare_digest(
                    lease.token_digest,
                    hashlib.sha256(refresh_token.encode()).digest(),
                )
            ):
                raise PolicyDenied("OAuth refresh account changed after approval")
            return lease.user_id

    def rotate(
        self, provider: str, endpoint: str, client_id: str,
        old_token: str, new_token: str,
    ) -> None:
        """Follow provider token rotation without extending the original TTL."""
        with self._lock:
            lease = self._leases.get(provider)
            if (
                lease is None or lease.expires_at <= time.monotonic()
                or lease.endpoint != endpoint or lease.client_id != client_id
                or not hmac.compare_digest(
                    lease.token_digest, hashlib.sha256(old_token.encode()).digest(),
                )
            ):
                raise PolicyDenied("OAuth refresh lease expired or changed")
            self._leases[provider] = _Lease(
                lease.user_id, endpoint, client_id,
                hashlib.sha256(new_token.encode()).digest(), lease.expires_at,
            )

    def revoke(self, provider: str) -> None:
        with self._lock:
            self._leases.pop(provider, None)

    def revoke_all(self) -> None:
        with self._lock:
            self._leases.clear()
