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

"""No embedding URL is invented by config or init; the spelling is natural."""
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from positronic_ai.config import load_config, set_key

ROOT = Path(__file__).resolve().parents[1]


def _cfg_path(d):
    return Path(d) / ".positronic" / "config.json"


def test_load_config_does_not_invent_an_address(tmp_path):
    cfg = load_config(tmp_path)
    assert cfg["embed"] == {}
    assert "local_url" not in cfg["embed"]
    assert "vision_url" not in cfg["embed"]


def test_repeated_saves_do_not_add_an_address(tmp_path):
    set_key(tmp_path, "live", True)
    set_key(tmp_path, "live", False)
    saved = json.loads(_cfg_path(tmp_path).read_text())
    assert "local_url" not in saved["embed"]
    assert "vision_url" not in saved["embed"]


def test_save_config_preserves_a_chosen_address(tmp_path):
    set_key(tmp_path, "local_url", "http://192.0.2.19:8090")
    set_key(tmp_path, "dedup", True)
    assert load_config(tmp_path)["embed"]["local_url"] == (
        "http://192.0.2.19:8090")


def test_init_local_leaves_address_out_and_warns(tmp_path, monkeypatch):
    monkeypatch.delenv("POSITRONIC_BGE_URL", raising=False)
    from positronic_ai.wizard import init_run
    out = init_run(tmp_path, brains=[
        {"name": "mail", "profile": "long_term", "embed": "local"}])
    assert out["ok"] is True
    saved = json.loads(_cfg_path(tmp_path).read_text())
    assert "local_url" not in saved["embed"]
    assert "POSITRONIC_BGE_URL" in out["warning"]


def test_init_lexical_has_no_embedding_warning(tmp_path, monkeypatch):
    monkeypatch.delenv("POSITRONIC_BGE_URL", raising=False)
    from positronic_ai.wizard import init_run
    out = init_run(tmp_path, brains=[
        {"name": "mail", "profile": "long_term", "embed": "lexical"}])
    assert "warning" not in out


def test_dotted_and_short_key_are_the_same_key(tmp_path):
    set_key(tmp_path, "embed.local_url", "http://192.0.2.19:8090")
    assert load_config(tmp_path)["embed"]["local_url"] == (
        "http://192.0.2.19:8090")
    set_key(tmp_path, "local_url", "http://192.0.2.20:8090")
    assert load_config(tmp_path)["embed"]["local_url"] == (
        "http://192.0.2.20:8090")


def test_embedder_resolves_env_then_config_then_legacy(tmp_path, monkeypatch):
    from positronic_ai.config import embedding_url

    monkeypatch.setenv("POSITRONIC_BGE_URL", "http://env-host:8090")
    assert embedding_url({"embed": {"local_url": "http://cfg:8090"}}) == (
        "http://env-host:8090")  # env wins, as the health probe reports

    monkeypatch.delenv("POSITRONIC_BGE_URL", raising=False)
    assert embedding_url({"embed": {"local_url": "http://cfg:8090"}}) == (
        "http://cfg:8090")

    # Runtime legacy fallback keeps pre-URL brains working; it is never
    # written to a config file, which is what the reporter cares about.
    assert embedding_url({}) == "http://localhost:8090"


def test_unknown_key_error_names_accepted_spellings(tmp_path):
    with pytest.raises(ValueError) as exc:
        set_key(tmp_path, "embed.loc_url", "http://x")
    assert "embed.local_url" in str(exc.value)
    assert "accepted:" in str(exc.value)


def test_cli_accepts_dotted_embed_key(tmp_path):
    env = dict(os.environ)
    parts = [str(ROOT), env.get("PYTHONPATH", "")]
    env["PYTHONPATH"] = os.pathsep.join(p for p in parts if p)
    py = sys.executable

    def run(*args):
        return subprocess.run([py, "-m", "positronic_ai", *args],
                              cwd=str(tmp_path), env=env,
                              capture_output=True, text=True, check=False)

    assert run("init", "--brain", "mail", "--embed", "lexical").returncode == 0
    r = run("config", "embed.local_url", "http://192.0.2.19:8090", "--json")
    assert r.returncode == 0, r.stderr
    assert json.loads(_cfg_path(tmp_path).read_text())["embed"]["local_url"] == (
        "http://192.0.2.19:8090")
