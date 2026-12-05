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

"""Init wizard — help text + config merge (port of plugin wizard.ts)."""
import logging
from pathlib import Path

from .brains import adopt_brain, init_brain
from .config import ENGRAM_TAG, brain_dir, load_config, save_config, validate_brain_name

log = logging.getLogger(__name__)

HELP = """Pick how your brain remembers:

**Name** — what to call this brain (default: kairos). Use one brain per project or one per concern (e.g. mail, research).

**Profile — how long to remember (retention):**
  • balanced — forgets stale stuff after weeks (good default; E7 keeps ~35% at horizon)
  • long_term — remembers months (good for mail/archive)
  • archival — never forgets (good for legal/knowledge base; grows forever)
  • short_term — forgets in days (good for experiments/scratch)

**Embed — how to find things:**
  • lexical — fast text search, no setup (works everywhere)
  • local — semantic search on your machine (needs BGE-M3 llama.cpp :8090)
  • remote — semantic search via API key (needs remote_url + key)

**Live — ingest this chat live (default: yes):**
  • --live (default) — every session message is remembered automatically (live ingestion)
  • --no-live — don't ingest; only manual /positronic:remember or brain-test writes

Examples:
  positronic init                                    # kairos, balanced, lexical, live=yes
  positronic init --brain mail --profile long_term --embed local
  positronic init --brain research --profile archival --embed remote --force
  positronic init --no-live                          # disable live ingestion (add --live to re-enable)

Next: run with a specific --brain/--profile/--embed to create. If a brain already exists you will be warned to add --force (data will be lost)."""


def _config_path(project_dir) -> Path:
    return Path(project_dir) / ".positronic" / "config.json"


def _existing_names(project_dir, answers: list) -> list:
    """Names whose brain dir + memory.db already exist on disk."""
    found = []
    for a in answers:
        db = brain_dir(project_dir, a["name"]) / "memory.db"
        if db.exists():
            found.append(a["name"])
    return found


def init_run(dir, *, brains=None, force=False, live=None,
             auto_consolidate=None, auto_prune=None) -> dict:
    """Run the init wizard; returns {ok, warning?, brains, created, existing, configPath, live?}.

    No brains → help text (no side-effects). Existing brain without force →
    warning. Otherwise init_brain per brain and merge config preserving keys.
    """
    answers = brains
    cfg_path = str(_config_path(dir))
    if not answers:
        return {
            "ok": False, "warning": HELP, "brains": {},
            "created": [], "existing": [], "configPath": cfg_path,
        }

    existing = _existing_names(dir, answers)
    if existing and not force:
        warning = (
            f"Existing brain(s) will be OVERWRITTEN and data will be LOST: "
            f"{', '.join(existing)}. Re-run with --force or confirm:true to proceed."
        )
        new_brains = {a["name"]: {"profile": a["profile"], "embed": a["embed"]} for a in answers}
        return {
            "ok": False, "warning": warning, "brains": new_brains,
            "created": [], "existing": existing, "configPath": cfg_path,
        }

    new_brains = {}
    for a in answers:
        # Adopt, don't create: --from-db names an existing store for this
        # brain. One flag, one brain -- spreading a single file across
        # several names is ambiguous, so the CLI rejects that combination
        # before it gets here.
        if a.get("from_db"):
            adopt_brain(dir, a["name"], a["profile"], a["from_db"],
                        a["embed"])
        else:
            init_brain(dir, a["name"], a["profile"], a["embed"])
        import sqlite3 as _sql
        try:
            _c = _sql.connect(str(brain_dir(dir, a["name"]) / "memory.db"))
            try:
                _u = _c.execute(
                    "SELECT v FROM meta WHERE k='brain_uuid'").fetchone()
            finally:
                _c.close()
        except Exception:  # noqa: BLE001 (init_brain already wrote it)
            _u = None
        new_brains[a["name"]] = {"profile": a["profile"], "embed": a["embed"],
                                 "uuid": (_u[0] if _u else None)}

    try:
        existing_cfg = load_config(dir)
    except Exception:  # noqa: BLE001  (config absent → fresh init)
        log.warning("init: config unreadable — starting fresh")
        existing_cfg = {}
    live_val = live if live is not None else existing_cfg.get("live", True)
    prev_auto = existing_cfg.get("auto") or {}
    auto = {
        "consolidate_every": auto_consolidate if auto_consolidate is not None
                              else prev_auto.get("consolidate_every", 0),
        "prune_every": auto_prune if auto_prune is not None
                        else prev_auto.get("prune_every", 0),
    }
    merged_brains = dict(existing_cfg.get("brains") or {})
    for bname, bentry in new_brains.items():
        prev_entry = dict(merged_brains.get(bname) or {})
        prev_entry.update(bentry)
        merged_brains[bname] = prev_entry
    merged = {
        **existing_cfg,
        "brains": merged_brains,
        "live": live_val,
        # No invented address: an embed section exists only when somebody
        # actually set a URL. Offline init stays valid.
        "embed": existing_cfg.get("embed") or {},
        "engram_tag": existing_cfg.get("engram_tag") or ENGRAM_TAG,
        "auto": auto,
    }
    save_config(dir, merged)

    out = {
        "ok": True, "brains": new_brains, "created": list(new_brains.keys()),
        "existing": existing, "configPath": cfg_path, "live": live_val,
        "auto": auto,
    }
    # A semantic brain with no reachable server would silently fall back to
    # lexical at query time. Warn at the point the mistake is made — never
    # fail: init must work offline on machines with no embedding tier.
    if any(a.get("embed") not in (None, "lexical") for a in answers):
        from .ops import doctor  # local: ops.init imports this module
        state, _url, _source = doctor._bge(dir)
        if state in ("unset", "down"):
            msg = (f"embedding backend is {state} — set embed.local_url or "
                   "$POSITRONIC_BGE_URL for semantic search; init stays "
                   "offline-safe")
            log.warning("init: %s", msg)
            out["warning"] = msg
    return out