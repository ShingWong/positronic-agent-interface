"""Lazy attachment backfill: append extracted attachment text to an
existing message episode (old mail ingested before the harvester, or
bulk-skipped mail whose attachments were never extracted). Idempotent
via the [Attachment: fname] marker. Reindexes FTS with the same
subject+body formula as ingest so recall surfaces the new text."""

from __future__ import annotations

import base64
import json
import os
import re

from ..config import load_config
from ..engine import close_engine, open_engine
from .ingest import normalize_message_id

MAX_ATTACH_BYTES = 8 * 1024 * 1024
MAX_ATTACH_ENCODED_CHARS = 12 * 1024 * 1024
MAX_ATTACH_TEXT_CHARS = 50_000
_FILENAME_STRIP = re.compile(r"[\x00-\x1f\x7f\[\]]+")


def _safe_filename(name) -> str:
    base = os.path.basename((name or "").strip().replace("\\", "/"))
    base = _FILENAME_STRIP.sub("_", base).strip(" ._")
    return base[:120] or "attachment"


def run(dir, *, brain=None, message_id="", filename="", content_b64="") -> dict:
    from positronic_ai.extract.attach import _extract_by_ext, _extension

    cfg = load_config(dir)
    name = brain or next(iter(cfg.get("brains", {})), None)
    if not name:
        raise ValueError("no brains configured — run positronic init")
    mid = normalize_message_id(message_id)
    if not mid:
        raise ValueError("message_id required")
    fname = _safe_filename(filename)

    s, _e = open_engine(dir, name)
    try:
        row = s.conn.execute(
            "SELECT id, features_json FROM episode WHERE kind='message' "
            "AND json_extract(features_json,'$.message_id') = ? "
            "LIMIT 1", (mid,)).fetchone()
        if row is None:
            return {"ok": False, "reason": "no such message episode"}
        try:
            feats = json.loads(row["features_json"] or "{}")
        except ValueError:
            feats = {}
        marker = f"[Attachment: {fname}]"
        body = feats.get("body_text") or ""
        if marker in body:
            return {"ok": True, "skipped": True, "reason": "already extracted",
                    "episode_id": row["id"]}

        raw_b64 = content_b64 or ""
        if len(raw_b64) > MAX_ATTACH_ENCODED_CHARS:
            return {"ok": False, "reason": "encoded attachment over cap"}
        try:
            data = base64.b64decode(raw_b64, validate=False)
        except Exception as ex:  # noqa: BLE001
            return {"ok": False, "reason": f"bad base64: {ex}"}
        if len(data) > MAX_ATTACH_BYTES:
            return {"ok": False, "reason": "attachment over 8MB cap"}
        try:
            md = _extract_by_ext(data, _extension(fname), fname)
        except Exception as ex:  # noqa: BLE001
            return {"ok": False, "reason": f"extract failed: {ex}"}
        if not (md and md.strip()):
            return {"ok": False, "reason": "no text extracted"}
        md_clean = md.strip()
        if len(md_clean) > MAX_ATTACH_TEXT_CHARS:
            md_clean = md_clean[:MAX_ATTACH_TEXT_CHARS].rstrip() + "\n[truncated]"
        feats["body_text"] = (body + f"\n\n{marker}\n" + md_clean).strip()
        names = feats.get("attachments") or []
        if fname not in names:
            names.append(fname)
        feats["attachments"] = names
        s.conn.execute("UPDATE episode SET features_json=? WHERE id=?",
                       (json.dumps(feats), row["id"]))
        bt = ((feats.get("subject_norm") or "") + " " + feats["body_text"]).strip()
        s.conn.execute("DELETE FROM episode_fts WHERE id=?", (row["id"],))
        if bt:
            s.fts_upsert(str(row["id"]), bt)
        s._commit()
        return {"ok": True, "episode_id": row["id"],
                "chars": len(md_clean), "filename": fname}
    finally:
        close_engine(s)
