# =====================================================================
# Project Positronic — Polytemporal Cognitive Engram Memory Substrate
# Copyright (C) 2026 Shing Wong. All Rights Reserved.
# =====================================================================
# This program is DUAL-LICENSED. You may redistribute and/or modify it
# under the terms of the GNU Affero General Public License as published by
# the Free Software Foundation, either version 3 of the License, or (at your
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

"""Doctor verb — resolution and reporting of the embedding URL.

The tier used to hardcode http://localhost:8090/health, so a brain pointed at
a LAN embedding server reported "down" while every encode worked. An absent
URL is now `unset` (not `down`), and every verdict names the address probed
and where it came from.
"""
import json

import positronic_ai
from positronic_ai.ops import doctor

HEALTH_OK = json.dumps({"status": "ok"}).encode()


class _Resp:
    def __init__(self, payload: bytes = HEALTH_OK):
        self._payload = payload

    def read(self):
        return self._payload

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def _project(tmp_path, local_url: str | None):
    """A real project: init a brain, then set or clear embed.local_url."""
    from positronic_ai.brains import init_brain
    init_brain(tmp_path, "sure-mail", "long_term", "local")
    cfg_path = tmp_path / ".positronic" / "config.json"
    cfg = json.loads(cfg_path.read_text())
    cfg["embed"] = {} if local_url is None else {"local_url": local_url}
    cfg_path.write_text(json.dumps(cfg))
    return cfg_path


def _record(monkeypatch, ok=True):
    """Patch urlopen to log every probed URL; answer ok or refuse."""
    seen: list[str] = []

    def fake(url, timeout=None, *args, **kwargs):
        seen.append(url)
        if not ok:
            raise OSError("connection refused")
        return _Resp()

    monkeypatch.setattr(doctor.urllib.request, "urlopen", fake)
    return seen


def test_bge_probes_configured_local_url(tmp_path, monkeypatch):
    monkeypatch.delenv("POSITRONIC_BGE_URL", raising=False)
    _project(tmp_path, "http://192.0.2.19:8090")
    seen = _record(monkeypatch)
    assert doctor._bge(tmp_path) == (
        "ok", "http://192.0.2.19:8090/health", "config")
    assert seen == ["http://192.0.2.19:8090/health"]


def test_bge_down_names_the_probed_url(tmp_path, monkeypatch):
    monkeypatch.delenv("POSITRONIC_BGE_URL", raising=False)
    _project(tmp_path, "http://192.0.2.19:8091")
    _record(monkeypatch, ok=False)
    assert doctor._bge(tmp_path) == (
        "down", "http://192.0.2.19:8091/health", "config")


def test_bge_walks_the_configured_url_list(tmp_path, monkeypatch):
    monkeypatch.delenv("POSITRONIC_BGE_URL", raising=False)
    _project(tmp_path, "http://192.0.2.19:8091, http://192.0.2.19:8090")
    seen: list[str] = []
    answers = {"http://192.0.2.19:8091/health": False,
               "http://192.0.2.19:8090/health": True}

    def fake(url, timeout=None, *args, **kwargs):
        seen.append(url)
        if not answers.get(url):
            raise OSError("connection refused")
        return _Resp()

    monkeypatch.setattr(doctor.urllib.request, "urlopen", fake)
    assert doctor._bge(tmp_path) == (
        "ok", "http://192.0.2.19:8090/health", "config")
    assert seen == ["http://192.0.2.19:8091/health",
                    "http://192.0.2.19:8090/health"]


def test_bge_unset_without_a_project(tmp_path, monkeypatch):
    monkeypatch.delenv("POSITRONIC_BGE_URL", raising=False)
    seen = _record(monkeypatch)
    assert doctor._bge(None) == ("unset", None, "unset")
    assert seen == []  # no invented localhost probe


def test_bge_unset_with_config_but_no_url_writes_nothing(tmp_path, monkeypatch):
    monkeypatch.delenv("POSITRONIC_BGE_URL", raising=False)
    cfg_path = _project(tmp_path, None)
    before = cfg_path.read_text()
    seen = _record(monkeypatch)
    assert doctor._bge(tmp_path) == ("unset", None, "unset")
    assert seen == []
    assert cfg_path.read_text() == before  # reporting never mutates config


def test_bge_env_override_wins(tmp_path, monkeypatch):
    _project(tmp_path, "http://192.0.2.19:8090")
    monkeypatch.setenv("POSITRONIC_BGE_URL", "http://elsewhere:9090")
    seen = _record(monkeypatch)
    assert doctor._bge(tmp_path) == (
        "ok", "http://elsewhere:9090/health", "env")
    assert seen == ["http://elsewhere:9090/health"]


def test_bge_health_url_keeps_an_explicit_health_path(tmp_path, monkeypatch):
    monkeypatch.delenv("POSITRONIC_BGE_URL", raising=False)
    _project(tmp_path, "http://192.0.2.19:8090/health")
    seen = _record(monkeypatch)
    assert doctor._bge(tmp_path) == (
        "ok", "http://192.0.2.19:8090/health", "config")
    assert seen == ["http://192.0.2.19:8090/health"]


def test_doctor_run_reports_url_and_source(tmp_path, monkeypatch):
    monkeypatch.delenv("POSITRONIC_BGE_URL", raising=False)
    _project(tmp_path, "http://192.0.2.19:8090")
    _record(monkeypatch)
    out = doctor.run(tmp_path)
    assert out["tiers"]["bge"] == "ok"
    assert out["bge_url"] == "http://192.0.2.19:8090/health"
    assert out["bge_source"] == "config"


def test_llm_stat_reports_url_source_and_human_line(tmp_path, monkeypatch):
    monkeypatch.delenv("POSITRONIC_BGE_URL", raising=False)
    _project(tmp_path, "http://192.0.2.19:8091")
    _record(monkeypatch, ok=False)
    out = positronic_ai.ops.llm_stat.run(tmp_path)
    assert out["bge"] == "down"
    assert out["bge_url"] == "http://192.0.2.19:8091/health"
    assert out["bge_source"] == "config"
    assert out["pooling"] == "unknown"
    assert "http://192.0.2.19:8091/health, from config" in out["human"]


def test_info_mirrors_url_and_source(tmp_path, monkeypatch):
    monkeypatch.delenv("POSITRONIC_BGE_URL", raising=False)
    _project(tmp_path, "http://elsewhere:9090")
    monkeypatch.setenv("POSITRONIC_BGE_URL", "http://elsewhere:9090")
    _record(monkeypatch)
    out = positronic_ai.ops.info.run(tmp_path)
    assert out["tiers"]["bge"] == "ok"
    assert out["bge_url"] == "http://elsewhere:9090/health"
    assert out["bge_source"] == "env"
