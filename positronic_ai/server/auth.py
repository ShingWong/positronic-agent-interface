# =====================================================================
# Project Positronic — Polytemporal Cognitive Engram Memory Substrate
# Copyright (C) 2026 Shing Wong. All Rights Reserved.
# =====================================================================
# This program is DUAL-LICENSED. You may redistribute and/or modify it 
# under the terms of the GNU Affero General Public License as published by the 
# Free Software Foundation, either version 3 of the License, or (at your 
# option) any later version.
#
# Alternatively, commercial entities, multi-tenant instances, and Managed 
# Service Providers (MSPs) may utilize this program under a separate, 
# proprietary Commercial License Waiver issued directly by the copyright 
# holder, completely exempt from the network-use copyleft restrictions of 
# the AGPLv3 Section 13.
#
# This program is distributed in the hope that it will be useful, but 
# WITHOUT ANY WARRANTY; without even the implied warranty of 
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE. See the GNU 
# Affero General Public License for more details.
#
# You should have received a copy of the GNU Affero General Public License 
# along with this program. If not, see <https://gnu.org>.
# =====================================================================
"""Minimal HS256 JWT verification for the PEEP HTTP transport.

Uses only the Python standard library so the server has no extra runtime
dependency and verification fails closed when no secret is configured.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import re
import time

_B64URL = re.compile(r"^[A-Za-z0-9_-]+$")
_ALLOWED_ALG = "HS256"


class JwtError(ValueError):
    """JWT validation failure carrying a stable machine code."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


def _b64url_encode(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _b64url_decode(segment: str) -> bytes:
    if not isinstance(segment, str) or not _B64URL.fullmatch(segment):
        raise JwtError("malformed", "invalid base64url segment")
    padded = segment + "=" * (-len(segment) % 4)
    try:
        return base64.urlsafe_b64decode(padded.encode("ascii"))
    except Exception as exc:
        raise JwtError("malformed", "invalid base64url segment") from exc


def _json_object(raw: bytes, label: str) -> dict:
    try:
        value = json.loads(raw.decode("utf-8"))
    except Exception as exc:
        raise JwtError("malformed", f"invalid JWT {label}") from exc
    if not isinstance(value, dict):
        raise JwtError("malformed", f"JWT {label} must be an object")
    return value


def _num_claim(claims: dict, name: str, *, required: bool = False):
    if name not in claims:
        if required:
            raise JwtError("missing-claim", f"JWT missing {name}")
        return None
    value = claims[name]
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise JwtError("bad-claim", f"JWT {name} must be numeric")
    return float(value)


def encode_jwt(claims: dict, secret: str, *, alg: str = _ALLOWED_ALG) -> str:
    """Encode a signed HS256 JWT (handy for tests and trusted issuers)."""
    if alg != _ALLOWED_ALG:
        raise JwtError("bad-alg", f"only {_ALLOWED_ALG} is supported")
    if not isinstance(secret, str) or not secret:
        raise JwtError("bad-secret", "secret must be a non-empty string")
    if not isinstance(claims, dict):
        raise JwtError("bad-claim", "claims must be an object")
    header = {"alg": _ALLOWED_ALG, "typ": "JWT"}
    head = _b64url_encode(json.dumps(header, separators=(",", ":"),
                                     sort_keys=True).encode("utf-8"))
    body = _b64url_encode(json.dumps(claims, separators=(",", ":"),
                                     sort_keys=True).encode("utf-8"))
    signing_input = f"{head}.{body}".encode("ascii")
    sig = hmac.new(secret.encode("utf-8"), signing_input,
                   hashlib.sha256).digest()
    return f"{head}.{body}.{_b64url_encode(sig)}"


def decode_jwt(token: str, secret: str, *, issuer: str | None = None,
               audience: str | None = None, leeway: float = 0,
               now: float | None = None, require_subject: bool = True) -> dict:
    """Verify and decode an HS256 JWT, raising JwtError when invalid.

    Requires a valid HMAC-SHA256 signature, a non-empty string ``sub`` (when
    ``require_subject``) and an unexpired ``exp``. Optional ``nbf``/``iat``,
    issuer and audience claims are checked when present/configured.
    """
    if not isinstance(secret, str) or not secret:
        raise JwtError("bad-secret", "secret must be a non-empty string")
    if not isinstance(token, str) or not token or token.strip() != token:
        raise JwtError("malformed", "invalid token")
    parts = token.split(".")
    if len(parts) != 3:
        raise JwtError("malformed", "invalid token")
    head_b64, body_b64, sig_b64 = parts
    header = _json_object(_b64url_decode(head_b64), "header")
    if header.get("alg") != _ALLOWED_ALG:
        raise JwtError("bad-alg", f"JWT alg must be {_ALLOWED_ALG}")
    signing_input = f"{head_b64}.{body_b64}".encode("ascii")
    expected = hmac.new(secret.encode("utf-8"), signing_input,
                        hashlib.sha256).digest()
    actual = _b64url_decode(sig_b64)
    if not hmac.compare_digest(expected, actual):
        raise JwtError("bad-signature", "invalid token signature")
    claims = _json_object(_b64url_decode(body_b64), "payload")

    now_ts = time.time() if now is None else float(now)
    exp = _num_claim(claims, "exp", required=True)
    if now_ts > exp + leeway:
        raise JwtError("expired", "token expired")
    nbf = _num_claim(claims, "nbf")
    if nbf is not None and now_ts + leeway < nbf:
        raise JwtError("not-yet-valid", "token not yet valid")
    iat = _num_claim(claims, "iat")
    if iat is not None and iat > now_ts + leeway:
        raise JwtError("bad-claim", "token issued in the future")

    if require_subject:
        sub = claims.get("sub")
        if not isinstance(sub, str) or not sub.strip():
            raise JwtError("missing-claim", "JWT missing sub")
    if issuer is not None and claims.get("iss") != issuer:
        raise JwtError("bad-claim", "JWT issuer mismatch")
    if audience is not None:
        aud = claims.get("aud")
        aud_values = aud if isinstance(aud, list) else [aud]
        if audience not in aud_values:
            raise JwtError("bad-claim", "JWT audience mismatch")

    return claims


def claim_brains(claims: dict, sanitize) -> frozenset[str] | None:
    """Optional ``brains`` claim: None means all brains; otherwise the allowed set.

    The claim must be a list of brain names. Each name is sanitized with the
    server's slug function; an empty or invalid entry fails closed.
    """
    if "brains" not in claims:
        return None
    raw = claims["brains"]
    if not isinstance(raw, list):
        raise JwtError("bad-claim", "JWT brains claim must be a list")
    allowed: set[str] = set()
    for name in raw:
        slug = sanitize(name) if isinstance(name, str) else None
        if not slug:
            raise JwtError("bad-claim", "JWT brains claim has invalid brain")
        allowed.add(slug)
    return frozenset(allowed)
