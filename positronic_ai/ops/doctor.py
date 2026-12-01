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

"""Doctor verb — health tiers (engram/bge/llama/lexical), port of plugin doctor.ts.

Each tier is probed the same way the TS command does: engram via PYTHONPATH
import of memeng.store, bge via a 2s urllib health probe, llama via binary
existence, lexical always ok (FTS5).

The bge tier probes the server the embedder would use: `$POSITRONIC_BGE_URL`
first, then the project's `embed.local_url` from `.positronic/config.json`
(comma/space-separated lists are probed in order, like the embedder's own URL
fallback). With neither set the tier is `unset`, not `down`: no address is
invented, and the report carries the probed `bge_url` and its `bge_source` so a
reader can reconcile the result with reality. DEFAULT_LOCAL_URL is only the
documented example of a local server, never a fallback.
"""
import json
import logging
import os
import shutil
import urllib.request
from pathlib import Path

from ..config import BGE_ENV, EXAMPLE_LOCAL_URL, load_config
from ..embed import _as_url_list

log = logging.getLogger(__name__)

DEFAULT_LOCAL_URL = EXAMPLE_LOCAL_URL  # documented example, not a fallback
BGE_URL = DEFAULT_LOCAL_URL + "/health"
BGE_TIMEOUT = 2
_LEGACY_WARNED = False
# llama-server is an optional local model server, so it is never on PATH by
# default and cannot be assumed to exist. The old LLAMA_FALLBACK constant
# hardcoded one developer's ~/.tmp build tree: a username in shipped public
# package code, pointing at a directory that disappears on any rebuild. Probe
# PATH plus whatever POSITRONIC_LLAMA_SERVER names instead.
LLAMA_ENV = "POSITRONIC_LLAMA_SERVER"

def run(dir=None) -> dict:
    """Probe each tier; returns {tiers, bge_url, bge_source}.

    `dir` is the project directory. Pass it (the CLI already has the cwd) so
    the bge probe reads that project's `embed.local_url`. bge_url is the URL
    actually probed (null when unset); bge_source is env | config | unset.
    """
    state, url, source = _bge(dir)
    return {
        "tiers": {
            "engram": _engram(),
            "bge": state,
            "llama": _llama(),
            "lexical": "ok",  # FTS5 always works
        },
        "bge_url": url,
        "bge_source": source,
    }

def _engram() -> str:
    # memeng is a declared dependency, so the import *is* the test — it works
    # from a wheel, a venv or a source checkout at any path. This used to be
    # gated on a hardcoded ENGINE_SRC/memeng/store.py existing first, which
    # reported "missing" on any machine where memeng was installed correctly
    # but not at that one absolute path, and "ok" where the import would have
    # failed anyway. The module docstring already said this was a PYTHONPATH
    # import probe; the path check contradicted it.
    try:
        import memeng.store  # noqa: F401
        return "ok"
    except Exception:  # noqa: BLE001  (health probe — any import failure = missing)
        log.warning("doctor: memeng import failed")
        return "missing"

def _bge_targets(dir=None) -> tuple[list[str], str]:
    """(base URLs, source). Source is env | config | unset.

    An unset address stays unset. Silently substituting the localhost default
    here is what made every brain on a LAN-only host look configured and just
    "down", with no address in the report to explain why.
    """
    env = os.environ.get(BGE_ENV)
    if env and env.strip().lower() != "off":
        urls = _as_url_list(env)
        if urls:
            return urls, "env"
    if dir is None:
        return [], "unset"
    try:
        cfg = load_config(dir)
    except Exception:  # noqa: BLE001  (config absent/unreadable → unset, not a guess)
        log.warning("doctor: config unreadable — embedding URL unset")
        return [], "unset"
    raw = (cfg.get("embed") or {}).get("local_url")
    urls = _as_url_list(raw) if raw else []
    return (urls, "config") if urls else ([], "unset")


def _bge_base_urls(dir=None) -> list[str]:
    """Base URLs the embedder would use for this project (source discarded)."""
    return _bge_targets(dir)[0]


def _warn_legacy_default() -> None:
    """Log once when an old config still carries the historical localhost URL.

    Non-destructive: an existing config file is never rewritten. Init must
    work offline, so this is a warning, not a failure.
    """
    global _LEGACY_WARNED
    if _LEGACY_WARNED:
        return
    _LEGACY_WARNED = True
    log.warning(
        "embedding URL is the built-in localhost default and nothing answers "
        "there; set embed.local_url or $POSITRONIC_BGE_URL")

def _health_url(base: str) -> str:
    url = str(base).strip().rstrip("/")
    return url if url.endswith("/health") else url + "/health"

def _bge(dir=None) -> tuple[str, str | None, str]:
    """Return (state, url, source) for the bge tier.

    state is ok | down | unset. `url` is the URL actually probed (the one that
    answered for ok, the last one attempted for down, None for unset), so a
    report never says "down" without naming the address it tried.
    """
    urls, source = _bge_targets(dir)
    if not urls:
        return "unset", None, "unset"
    last = None
    for base in urls:
        url = _health_url(base)
        last = url
        try:
            with urllib.request.urlopen(url, timeout=BGE_TIMEOUT) as resp:
                body = json.loads(resp.read().decode("utf-8", "replace"))
            if body.get("status") == "ok":
                return "ok", url, source
        except Exception:  # noqa: BLE001  (health probe — any probe failure = down)
            log.warning("doctor: bge health probe failed (%s)", url)
    if source == "config" and str(urls[0]).strip() == DEFAULT_LOCAL_URL:
        _warn_legacy_default()
    return "down", last, source

def _llama() -> str:
    exe = os.environ.get(LLAMA_ENV) or "llama-server"
    if shutil.which(exe) or Path(exe).is_file():
        return "ok"
    return "missing"