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
# along with this program. If not, see <https://gnu.org/>.
# =====================================================================
"""HTTP transport security regressions: JWT auth, brain scoping, CORS, bind."""

import base64
import json
import time

import pytest
from fastapi.middleware.cors import CORSMiddleware
from fastapi.testclient import TestClient

from positronic_ai.brains import init_brain
from positronic_ai.server import app as srv
from positronic_ai.server.auth import encode_jwt

TEST_SECRET = "unit-test-jwt-secret-0123456789abcdef"


@pytest.fixture(autouse=True)
def _jwt_secret(monkeypatch):
    monkeypatch.setenv("POSITRONIC_JWT_SECRET", TEST_SECRET)


def _token(secret=TEST_SECRET, **claims):
    base = {"sub": "test-user", "exp": int(time.time()) + 3600}
    base.update(claims)
    return encode_jwt(base, secret)


def _headers(token=None, **claims):
    return {"Authorization": f"Bearer {token or _token(**claims)}"}


@pytest.fixture
def project(tmp_path, monkeypatch):
    init_brain(str(tmp_path), "alpha", "balanced", "lexical")
    init_brain(str(tmp_path), "beta", "balanced", "lexical")
    monkeypatch.setattr(srv, "PROJECT_DIR", str(tmp_path))
    monkeypatch.setattr(srv, "MAIL_BRAIN", None, raising=False)
    monkeypatch.setattr(srv, "MAIL_BRAIN_MISCONFIGURED", False, raising=False)
    return str(tmp_path)


PROTECTED = [
    ("post", "/ingest", {"body": "hello"}),
    ("post", "/tag", {"episode_id": "x", "tag": "clean"}),
    ("post", "/attach-text", {"message_id": "x", "filename": "a.txt",
                              "content_b64": "YQ=="}),
    ("post", "/recall", {"text": "hello"}),
    ("post", "/query", {"text": "hello"}),
    ("post", "/ask", {"object_name": "hello"}),
    ("post", "/brain-test", {}),
    ("get", "/info", None),
    ("get", "/stats", None),
    ("get", "/vitals", None),
]


def test_health_is_public(project):
    r = TestClient(srv.app).get("/health")
    assert r.status_code == 200 and r.json()["status"] == "ok"


@pytest.mark.parametrize("method,path,payload", PROTECTED)
def test_every_brain_route_requires_a_bearer_token(project, method, path,
                                                   payload):
    client = TestClient(srv.app)
    r = (client.post(path, json=payload) if method == "post"
         else client.get(path))
    assert r.status_code == 401, path
    assert r.headers.get("www-authenticate") == "Bearer"
    assert r.json()["detail"]["code"] == "unauthorized"
    # No brain data leaks in the refusal.
    assert "alpha" not in r.text


@pytest.mark.parametrize("header", [
    "",
    "Basic dXNlcjpwYXNz",
    "Bearer not-a-jwt",
    "Bearer ",
])
def test_malformed_or_missing_authorization_is_rejected(project, header):
    r = TestClient(srv.app, headers={"Authorization": header}).get("/info")
    assert r.status_code == 401


def test_bad_signature_expired_and_missing_claims_are_rejected(project):
    client = TestClient(srv.app)
    now = int(time.time())
    bad_tokens = [
        _token(secret="wrong-secret-wrong-secret-wrong-secret"),
        _token(exp=now - 10),
        encode_jwt({"sub": "u"}, TEST_SECRET),                 # missing exp
        encode_jwt({"exp": now + 3600}, TEST_SECRET),          # missing sub
        encode_jwt({"sub": " ", "exp": now + 3600}, TEST_SECRET),
        _token(brains="alpha"),                                # wrong type
        _token(brains=["---"]),                                # invalid slug
    ]
    for token in bad_tokens:
        r = client.get("/info", headers={"Authorization": f"Bearer {token}"})
        assert r.status_code == 401, token


def test_alg_none_is_rejected(project):
    header = base64.urlsafe_b64encode(
        json.dumps({"alg": "none", "typ": "JWT"}).encode()).rstrip(b"=")
    payload = base64.urlsafe_b64encode(
        json.dumps({"sub": "u", "exp": int(time.time()) + 3600}).encode()
    ).rstrip(b"=")
    token = f"{header.decode()}.{payload.decode()}."
    r = TestClient(srv.app).get(
        "/info", headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 401


def test_tampered_payload_is_rejected(project):
    token = _token()
    head, _body, sig = token.split(".")
    changed = base64.urlsafe_b64encode(
        json.dumps({"sub": "attacker",
                    "exp": int(time.time()) + 3600}).encode()
    ).rstrip(b"=").decode()
    r = TestClient(srv.app).get(
        "/info", headers={"Authorization": f"Bearer {head}.{changed}.{sig}"})
    assert r.status_code == 401


def test_missing_or_short_secret_fails_closed(project, monkeypatch):
    client = TestClient(srv.app, headers=_headers())
    monkeypatch.delenv("POSITRONIC_JWT_SECRET", raising=False)
    r = client.get("/info")
    assert r.status_code == 503
    assert r.json()["detail"]["code"] == "auth-unavailable"
    monkeypatch.setenv("POSITRONIC_JWT_SECRET", "too-short")
    r = client.get("/info")
    assert r.status_code == 503


def test_valid_token_can_use_protected_routes(project):
    client = TestClient(srv.app, headers=_headers())
    assert client.get("/info").status_code == 200
    assert client.get("/stats").status_code == 200
    r = client.post("/ingest", json={"body": "hello alpha seed",
                                     "messageId": "<auth-a@x>",
                                     "brain": "alpha"})
    assert r.status_code == 200 and r.json()["encoded"] is True
    r = client.post("/recall", json={"text": "hello"})
    assert r.status_code == 200 and r.json()["results"]


def test_brains_claim_scopes_every_brain_route(project):
    alpha = _headers(brains=["alpha"])
    client = TestClient(srv.app, headers=alpha)
    # Allowed brain works.
    r = client.post("/ingest", json={"body": "alpha secret",
                                     "brain": "alpha"})
    assert r.status_code == 200
    # Other brain is forbidden on write and read routes.
    r = client.post("/ingest", json={"body": "beta secret",
                                     "brain": "beta"})
    assert r.status_code == 403
    r = client.post("/recall", json={"text": "secret", "brains": ["beta"]})
    assert r.status_code == 403
    r = client.post("/query", json={"brain": "beta", "text": "secret"})
    assert r.status_code == 403
    # Restricted tokens cannot omit the brain on single-brain reads/writes.
    r = client.post("/ingest", json={"body": "no brain named"})
    assert r.status_code == 403
    r = client.post("/query", json={"text": "secret"})
    assert r.status_code == 403
    # Multi-brain reads default to only the allowed brain.
    r = client.post("/recall", json={"text": "secret"})
    assert r.status_code == 200
    assert all(h["brain"] == "alpha" for h in r.json()["results"])
    r = client.post("/ask", json={"object_name": "secret"})
    assert r.status_code == 200
    # Metadata only discloses allowed brains.
    info = client.get("/info").json()
    assert set(info.get("brains", {})) <= {"alpha"}
    stats = client.get("/stats").json()
    assert set(stats.get("brains", {})) <= {"alpha"}


def test_empty_brains_claim_denies_all_brains(project):
    client = TestClient(srv.app, headers=_headers(brains=[]))
    r = client.post("/recall", json={"text": "secret"})
    assert r.status_code == 200
    assert r.json()["results"] == []
    r = client.post("/ingest", json={"body": "x", "brain": "alpha"})
    assert r.status_code == 403


def test_default_bind_is_loopback():
    assert srv.SERVER_HOST != "0.0.0.0"


def test_cors_wildcard_and_malformed_origins_are_rejected():
    assert srv._parse_cors_origins("*") == []
    assert srv._parse_cors_origins("null") == []
    assert srv._parse_cors_origins("* , https://console.example") == [
        "https://console.example"]
    assert srv._parse_cors_origins(
        "http://evil.example/path, https://user:pass@x.example, "
        "https://OK.example/") == ["https://OK.example"]
    assert srv._parse_cors_origins(
        "moz-extension://abc-123, chrome-extension://xyz") == [
        "moz-extension://abc-123", "chrome-extension://xyz"]


def test_cors_middleware_never_allows_credentials_or_wildcard():
    cors = [m for m in srv.app.user_middleware
            if m.cls is CORSMiddleware]
    assert len(cors) == 1
    opts = cors[0].kwargs
    assert opts["allow_credentials"] is False
    assert "*" not in opts["allow_origins"]


def test_cors_preflight_rejects_foreign_origin(project):
    client = TestClient(srv.app)
    headers = {"Origin": "https://evil.example",
               "Access-Control-Request-Method": "GET"}
    r = client.options("/info", headers=headers)
    assert r.headers.get("access-control-allow-origin") is None
    ok = client.options("/info", headers={
        "Origin": "http://localhost:2114",
        "Access-Control-Request-Method": "GET"})
    assert ok.headers.get("access-control-allow-origin") == "http://localhost:2114"
    assert "access-control-allow-credentials" not in {k.lower() for k in ok.headers}
