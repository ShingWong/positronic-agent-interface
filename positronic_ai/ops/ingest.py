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

"""Ingest verb — write a raw observation into the live brain as an Event."""
import json
from datetime import datetime, timezone

from memeng.models import Event

from ..config import load_config, save_config
from ..engine import close_engine, open_engine


def normalize_message_id(raw) -> str:
    """Normalize an RFC Message-ID for dedup: strip whitespace and <>."""
    if not raw:
        return ""
    mid = str(raw).strip()
    if mid.startswith("<") and mid.endswith(">") and len(mid) > 2:
        mid = mid[1:-1].strip()
    return mid


def _dup_result(conn, mid: str) -> dict | None:
    """The duplicate verdict for a normalised message id, or None."""
    row = conn.execute(
        "SELECT id FROM episode "
        "WHERE json_extract(features_json,'$.message_id') = ? "
        "LIMIT 1", (mid,)).fetchone()
    if row is None:
        return None
    return {"duplicate": True, "skipped": True, "tau": None,
            "episode_id": row["id"], "by": "message_id"}


def find_duplicate(dir, message_id, *, brain=None, kind="message") -> dict | None:
    """Cheap message_id probe for callers that do expensive work first.

    The HTTP ingest path extracts attachment text (minutes, per part) before
    calling run(); without this probe a replayed message pays that cost and
    then throws the result away.
    """
    mid = normalize_message_id(message_id)
    if kind != "message" or not mid:
        return None
    cfg = load_config(dir)
    name = brain or next(iter(cfg.get("brains", {})), None)
    if not name:
        return None
    s, _ = open_engine(dir, name)
    try:
        return _dup_result(s.conn, mid)
    finally:
        close_engine(s)


def run(dir, text, *, brain=None, kind="message", arousal=0.5, subject=None,
        dedup=None, role="assistant", sender=None, date=None,
        message_id=None, threat=True, attachment_names=None) -> dict:
    cfg = load_config(dir)
    if cfg.get("live") is False and kind == "message":
        return {"encoded": False, "reason": "live=false"}
    # Privacy gate: capture_user defaults to false and must actually refuse
    # user-role content before it touches the engine (no write, no counters).
    if role == "user" and not cfg.get("capture_user", False):
        return {"encoded": False, "skipped": True,
                "reason": "capture_user=false"}
    name = brain or next(iter(cfg.get("brains", {})), None)
    if not name:
        raise ValueError("no brains configured — run positronic init")
    text = "" if text is None else str(text)
    s, e = open_engine(dir, name)
    closed = False
    try:
        mid = normalize_message_id(message_id)
        if mid:
            dup = _dup_result(s.conn, mid)
            if dup is not None:
                return dup

        dedup_eff = cfg.get("dedup") if dedup is None else dedup
        if kind == "message" and dedup_eff and not mid:
            row = s.conn.execute(
                "SELECT features_json FROM episode WHERE kind='message' "
                "AND json_extract(features_json,'$.role') = ? "
                "ORDER BY tau DESC LIMIT 1", (role,)).fetchone()
            if row is not None:
                last = json.loads(row["features_json"]).get("body_text")
                if last == text:
                    return {"duplicate": True, "skipped": True, "tau": None}

        subj = subject or text[:80]
        body = text
        vision_used = False
        vision_error = ""
        table_sig: dict = {}
        if kind == "message":
            import os as _os
            from ..vision import detect_table, maybe_restructure
            tbl, table_sig = detect_table(text)
            if tbl:
                env_vurl = _os.environ.get("POSITRONIC_VISION_URL", "").strip()
                vurl = ((cfg.get("embed") or {}).get("vision_url")
                        or (env_vurl if env_vurl.lower() != "off" else ""))
                if vurl:
                    try:
                        body, vision_used = maybe_restructure(text, vurl)
                    except Exception as ex:  # noqa: BLE001 (vision down: keep raw, FTS still works)
                        vision_error = str(ex)[:200]
        features = {"subject_norm": subj, "body_text": body,
                    "arousal": arousal, "role": role}
        # Telemetry: always store table signals so detection can be reviewed
        # and the threshold refined from real mail.
        if table_sig:
            features["table_sig"] = table_sig
        if vision_used:
            features["vision_restructured"] = True
            features["body_raw"] = text
        if vision_error:
            features["vision_error"] = vision_error
        if sender:
            features["sender"] = str(sender)
        if date:
            features["date"] = str(date)
        if mid:
            features["message_id"] = mid
        if attachment_names:
            features["attachments"] = list(attachment_names)
        verdict = {"tag": "clean", "reasons": []}
        if threat and kind == "message" and sender:
            hist = s.conn.execute(
                "SELECT COUNT(*) c FROM episode WHERE kind='message' "
                "AND json_extract(features_json,'$.sender') = ?",
                (str(sender),)).fetchone()
            from ..threat import score_threat, spec_from_config
            bcfg = (cfg.get("brains") or {}).get(name) or {}
            spec = spec_from_config(bcfg)
            if spec.get("disabled"):
                verdict = {"tag": "clean", "reasons": [], "scores": {}}
            else:
                verdict = score_threat(sender, subj, body,
                                       (hist["c"] if hist else 0), spec=spec)
            features["threat_tag"] = verdict["tag"]
            features["threat_reasons"] = verdict["reasons"]
        r = e.new_event(Event(stream=f"positronic:{name}", kind=kind,
                              persons=["p_kairos"], wall=datetime.now(timezone.utc),
                              features=features))
        out = {"tau": r.tau, "encoded": bool(r.verdict.encoded), "episode_id": str(r.episode_id)}
        out["vision_used"] = vision_used
        if vision_error:
            out["vision_error"] = vision_error
        emb = getattr(e, "_embedder", None)
        out["embedded"] = bool(emb)
        if not emb:
            out["embed_reason"] = "no embedder bound (init --embed local + local_url)"
        # Release our write connection BEFORE the auto hooks below: they open the
        # same brain again (consolidate -> ingest, prune -> engine), and two open
        # writers on one file is how this verb used to hand "database is locked"
        # to whatever ran next in the same process.
        close_engine(s)
        closed = True
    finally:
        if not closed:
            close_engine(s)
    if kind == "message":
        _advance_counters(dir, name)
    if verdict["tag"] != "clean" or verdict["reasons"]:
        out["threat"] = verdict
    return out


def _advance_counters(dir, brain) -> None:
    cfg = load_config(dir)
    counters = cfg.setdefault("counters", {"since_consolidate": 0, "since_prune": 0})
    counters["since_consolidate"] += 1
    counters["since_prune"] += 1
    save_config(dir, cfg)
    auto = cfg.get("auto") or {}
    if int(auto.get("consolidate_every") or 0) > 0 and \
            counters["since_consolidate"] >= int(auto["consolidate_every"]):
        from .consolidate import run as consolidate_run
        consolidate_run(dir, "auto consolidation", brain=brain, arousal=0.2)
        counters["since_consolidate"] = 0
    if int(auto.get("prune_every") or 0) > 0 and \
            counters["since_prune"] >= int(auto["prune_every"]):
        from .prune import run as prune_run
        prune_run(dir, brain=brain)
        counters["since_prune"] = 0
    save_config(dir, cfg)