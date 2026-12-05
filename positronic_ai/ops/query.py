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

"""Query verb — brain read ops (text/cue recall, anchors, objects, sightings, raw SQL).

Faithful Python port of the plugin's TS `query` command (query.ts): each branch
uses the exact same SQL / activate call and returns the same `{ok, brain, results}`
shape (text returns the `{ms, hits, results}` shape).
"""
import json
import logging
import math
import time

from ..config import brain_dir, load_config
from ..engine import close_engine, open_engine

log = logging.getLogger(__name__)

MAX_SQL_ROWS = 10_000
_SQL_TIMEOUT_SEC = 5.0
_RO_PRAGMAS = frozenset({
    "TABLE_INFO", "TABLE_XINFO", "TABLE_LIST", "INDEX_LIST",
    "INDEX_INFO", "INDEX_XINFO", "FOREIGN_KEY_LIST", "DATABASE_LIST",
})

USAGE = ("positronic query <text> --brain <name> --k <n> | --sql <SQL> "
         "| --cue <text> | --anchors | --objects | --sightings "
         "| --object <kind:canonical> [--since <iso> --until <iso>] "
         "| --range [--since <iso> --until <iso>] [--stream <name>] "
         "| --describe")

_ANCHORS_SQL = ("SELECT substr(id,1,12) id,round(tau,2) tau,kind,"
                "substr(subject_norm,1,80) sn FROM episode WHERE is_anchor=1 "
                "ORDER BY tau DESC LIMIT ?")
_SIGHTINGS_SQL = ("SELECT o.canonical_name obj,e.tau,os.channel FROM "
                  "object_sighting os JOIN object o ON os.object_id=o.id "
                  "JOIN episode e ON os.episode_id=e.id ORDER BY e.tau DESC "
                  "LIMIT ?")
_OBJECTS_SQL = ("SELECT id,canonical_name,kind,first_seen_tau,last_seen_tau,"
                "status FROM object ORDER BY first_seen_tau DESC LIMIT ?")

def _round(n, d: int) -> float:
    """Math.round port (half toward +inf), matching query.ts round()."""
    m = 10 ** d
    return math.floor(n * m + 0.5) / m

def _check_readonly(sql: str) -> None:
    """Refuse anything that is not a read before it reaches the connection."""
    import re
    stripped = sql.strip().rstrip(";").strip()
    if ";" in stripped:
        raise ValueError("only single statements are accepted")
    # Strip leading SQL comments so `-- comment\nDELETE` cannot hide the verb.
    no_comments = re.sub(r"^\s*(?:--[^\n]*\n|/\*[\s\S]*?\*/\s*)+", "", stripped)
    first = re.split(r"\s|\(|/", no_comments, maxsplit=1)[0].upper()
    # WITH ... SELECT is a read; WITH ... DELETE/UPDATE is not, so check
    # the whole statement for write keywords outside string literals.
    if first == "WITH":
        nos = re.sub(r"'(?:[^']|'')*'", "''", no_comments)
        if re.search(r"\b(INSERT|UPDATE|DELETE|DROP|CREATE|ALTER|ATTACH|"
                     r"DETACH|REPLACE|VACUUM|PRAGMA)\b", nos, re.IGNORECASE):
            raise ValueError("only reads are accepted (SELECT/WITH..SELECT)")
        return
    if first == "SELECT":
        return
    if first == "EXPLAIN":
        rest = re.sub(r"^EXPLAIN(?:\s+QUERY\s+PLAN)?\s+", "", no_comments,
                      flags=re.IGNORECASE)
        _check_readonly(rest)
        return
    if first == "PRAGMA":
        # Allow only read-only schema introspection PRAGMAs without assignment (=).
        if "=" in no_comments:
            raise ValueError("only read-only schema PRAGMAs are accepted")
        m = re.match(r"^PRAGMA\s+(?:[A-Za-z_][A-Za-z0-9_]*\.)?([A-Za-z_][A-Za-z0-9_]*)",
                     no_comments, re.IGNORECASE)
        if not m or m.group(1).upper() not in _RO_PRAGMAS:
            raise ValueError("only read-only schema PRAGMAs are accepted")
        return
    raise ValueError(f"only reads are accepted (SELECT/WITH..SELECT), "
                     f"got {first or '(empty)'}")


def _exec_readonly_sql(db_path, sql: str) -> list[dict]:
    """Execute validated read-only SQL on an isolated RO SQLite connection."""
    import sqlite3
    _check_readonly(sql)
    ro = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    ro.row_factory = sqlite3.Row
    deadline = time.monotonic() + _SQL_TIMEOUT_SEC
    ro.set_progress_handler(lambda: 1 if time.monotonic() > deadline else 0, 10_000)
    try:
        ro.execute("PRAGMA query_only = ON")
        cur = ro.execute(sql)
        rows = cur.fetchmany(MAX_SQL_ROWS)
        return [dict(r) for r in rows]
    finally:
        ro.set_progress_handler(None, 0)
        ro.close()

def _human(parsed) -> str:
    if isinstance(parsed, list):
        if not parsed:
            return "(no results)"
        lines = []
        for i, h in enumerate(parsed, 1):
            tau = h.get("tau") if h.get("tau") is not None else h.get("first_seen_tau", 0)
            tau = tau if tau is not None else 0
            subject = (h.get("subject_norm") or h.get("canonical_name") or "")[:60]
            lines.append(f"  {i}. τ={_round(tau, 2)} {subject}")
        return "\n".join(lines)
    return json.dumps(parsed, default=str)[:200]

_DESCRIBE_TABLES = ("episode", "object", "object_sighting",
                    "object_relation", "stream", "domain")

_DESCRIBE_EXAMPLES = [
    ("find a delivery by sender",
     ("SELECT id FROM episode WHERE level='event' AND "
      "features_json LIKE '%MAIL FROM%' AND "
      "features_json LIKE '%@example.com%' "
      "ORDER BY wall DESC LIMIT 5")),
    ("offender sessions for one class",
     ("SELECT json_extract(features_json,'$.identity_canonical') AS sess, "
      "COUNT(*) n FROM episode WHERE level='event' AND "
      "json_extract(features_json,'$.event_class')='sasl_login_failed' "
      "GROUP BY sess ORDER BY n DESC LIMIT 10")),
    ("window narrative",
     ("SELECT wall, substr(COALESCE(subject_norm,''),1,80) sn FROM episode "
      "WHERE level='event' AND wall >= '2026-09-28T04:55' AND "
      "wall <= '2026-09-28T05:00' ORDER BY wall ASC LIMIT 20")),
]


def _describe_store(s) -> dict:
    """The pairing map: tables, columns, JSON conventions, counts, examples.

    The pairing LLM writes its own SQL; this is what lets it. Columns come
    from PRAGMA (the truth, not a hardcoded list that drifts). features_json
    keys come from a 50-episode sample -- cheap and representative, because
    conventions differ per corpus (message vs body_text) and the sample
    shows what is actually here, not what some schema once declared.
    Counts are GROUP BYs the store answers in milliseconds.
    """
    tables = {}
    for t in _DESCRIBE_TABLES:
        try:
            cols = [r["name"] for r in s.conn.execute(
                f"PRAGMA table_info({t})").fetchall()]
        except Exception:  # noqa: BLE001
            log.debug("describe: table absent, skipping")
            continue
        if cols:
            tables[t] = cols
    keys: dict[str, int] = {}
    try:
        for (fj,) in s.conn.execute(
                "SELECT features_json FROM episode LIMIT 50").fetchall():
            try:
                f = json.loads(fj or "{}")
            except ValueError:
                log.debug("describe: skipping unparseable features_json")
                continue
            for kk in f:
                keys[kk] = keys.get(kk, 0) + 1
    except Exception:  # noqa: BLE001
        log.debug("describe: feature-key sample failed, continuing")
    counts: dict[str, list] = {}
    for label, q in (
            ("episodes_by_level",
             ("SELECT level, COUNT(*) n FROM episode GROUP BY level")),
            ("objects_by_kind",
             ("SELECT kind, COUNT(*) n FROM object GROUP BY kind")),
            ("streams",
             ("SELECT stream, COUNT(*) n FROM episode GROUP BY stream "
              "ORDER BY n DESC LIMIT 10"))):
        try:
            counts[label] = [dict(r) for r in
                             s.conn.execute(q).fetchall()]
        except Exception:  # noqa: BLE001 -- advisory, never fatal
            counts[label] = []
    return {"tables": tables,
            "features_json_keys (50-episode sample)": dict(
                sorted(keys.items(), key=lambda kv: -kv[1])),
            "counts": counts,
            "examples": [{"purpose": p, "sql": q}
                         for p, q in _DESCRIBE_EXAMPLES]}


def _human_describe(info) -> str:
    lines = []
    for t, cols in info["tables"].items():
        lines.append(f"{t}({', '.join(cols)})")
    lines.append("features_json keys: "
                 + ", ".join(info["features_json_keys (50-episode sample)"]))
    for label, rows in info["counts"].items():
        parts = []
        for r in rows[:8]:
            name = r.get("level", r.get("kind", r.get("stream")))
            parts.append(f"{name}={r.get('n')}")
        lines.append(f"{label}: " + ", ".join(parts))
    lines.append("examples:")
    for ex in info["examples"]:
        lines.append(f"  -- {ex['purpose']}: {ex['sql']}")
    return "\n".join(lines)


def _human_object(res) -> str:
    """One identity's life in a glance: count, span, handoffs.

    Unknown identity is a fact about the data, not a failure -- the engine
    returns found:False for exactly this reason, and the human line says so
    instead of echoing an empty list.
    """
    kind, canonical = res.get("kind"), res.get("canonical")
    if not res.get("found"):
        return f"(unknown identity {kind}:{canonical})"
    eps = res.get("episodes") or []
    walls = [ep.get("wall") for ep in eps if ep.get("wall")]
    span = f"{walls[0][:10]}..{walls[-1][:10]}" if walls else "?"
    lines = [f"{kind} {canonical}: {len(eps)} episodes, {span}"]
    for label in ("carried_by", "carried"):
        names = res.get(label) or []
        if names:
            lines.append(f"  {label}: {', '.join(names[:8])}")
    return "\n".join(lines)

def run(dir, *, brain=None, text=None, sql=None, cue=None,
        objects=False, anchors=False, sightings=False, k=8,
        consolidation=None, context_window=0, object_ref=None,
        range_=False, since=None, until=None, stream=None,
        describe=False) -> dict:
    brain = brain or next(iter(load_config(dir).get("brains", {})), None) or "kairos"
    k = max(1, int(k)) if k is not None else 8
    try:
        s, e = open_engine(dir, brain)
    except FileNotFoundError as ex:
        msg = str(ex)
        return {"ok": False, "error": msg, "human": msg}

    try:
        if describe:
            info = _describe_store(s)
            out = {"ok": True, "brain": brain, **info}
            out["human"] = _human_describe(info)
            return out
        if sql:
            db_path = brain_dir(dir, brain) / "memory.db"
            rows = _exec_readonly_sql(db_path, sql)
        elif object_ref:
            if ":" not in object_ref:
                raise ValueError(
                    f"--object must be kind:canonical, got {object_ref!r}")
            kind, canonical = object_ref.split(":", 1)
            res = e.recall_object(kind, canonical, stream=stream,
                                  since=since, until=until, limit=k)
            if res.get("found"):
                out = {"ok": True, "brain": brain, **res}
                out["human"] = _human_object(res)
                return out
            from ..objects import candidate_objects
            cands = candidate_objects(s, canonical, kind=kind)
            if len(cands) == 1:
                c = cands[0]
                res = e.recall_object(c["kind"], c["canonical_name"],
                                      stream=stream, since=since, until=until,
                                      limit=k)
                out = {"ok": True, "brain": brain,
                       "resolved_from": object_ref, **res}
                out["human"] = (f"(resolved {object_ref} → "
                                f"{c['kind']}:{c['canonical_name']})\n"
                                + _human_object(res))
                return out
            if not cands:
                cands = candidate_objects(s, canonical)
                note = (f"no {kind} matching {canonical!r}") if cands else None
            else:
                note = None
            listed = [{"kind": c["kind"], "canonical": c["canonical_name"]}
                      for c in cands[:10]]
            out = {"ok": True, "brain": brain, "found": False,
                   "kind": kind, "canonical": canonical, "episodes": [],
                   "candidates": listed}
            if note:
                out["note"] = note + "; did you mean one of these?"
                out["human"] = f"(unknown identity {kind}:{canonical}; " \
                               f"did you mean: " \
                               + ", ".join(f"{c['kind']}:{c['canonical']}"
                                           for c in listed) + "?)"
            elif listed:
                out["human"] = f"(ambiguous {kind}:{canonical}; did you mean: " \
                               + ", ".join(f"{c['kind']}:{c['canonical']}"
                                           for c in listed) + "?)"
            else:
                out["human"] = f"(unknown identity {kind}:{canonical})"
            return out
        elif range_:
            ids = s.episodes_in_range(stream=stream, since=since, until=until,
                                      limit=k)
            rows = []
            for eid in ids:
                ep = s.get_episode(eid)
                if ep is None:
                    continue
                feats = ep.features or {}
                rows.append({
                    "episode_id": eid,
                    "wall": ep.wall.isoformat() if hasattr(ep.wall, "isoformat")
                            else str(ep.wall),
                    "tau": ep.tau,
                    "stream": ep.stream,
                    "subject_norm": ep.subject_norm
                                    or (feats.get("body_text")
                                        or feats.get("message") or "")[:80],
                })
        elif anchors:
            rows = [dict(r) for r in s.conn.execute(_ANCHORS_SQL, (k,)).fetchall()]
        elif sightings:
            rows = [dict(r) for r in s.conn.execute(_SIGHTINGS_SQL, (k,)).fetchall()]
        elif objects:
            rows = [dict(r) for r in s.conn.execute(_OBJECTS_SQL, (k,)).fetchall()]
        elif cue:
            cue_d = {"text": cue}
            if stream:
                cue_d["stream"] = stream
            rows = e.activate(cue_d, k=k, consolidation=consolidation,
                              context_window=context_window)
        else:
            qtext = (text or "").strip()
            if not qtext:
                return {"ok": True, "help": True, "usage": USAGE,
                        "human": ("usage: positronic query <text> | --sql <SQL> "
                                  "| --cue <text> | --anchors | --objects | "
                                  "--sightings | --object <kind:canonical> | "
                                  "--range | --describe [--brain kairos] [--k 8] "
                                  "[--since <iso> --until <iso>] "
                                  "[--stream <name>] "
                                  "[--consolidation only|first]")}
            t0 = time.perf_counter()
            cue_d = {"text": qtext}
            if stream:
                cue_d["stream"] = stream
            hits = e.activate(cue_d, k=k, consolidation=consolidation,
                              context_window=context_window)
            ms = (time.perf_counter() - t0) * 1000
            out = {"ok": True, "brain": brain, "ms": _round(ms, 2),
                   "hits": len(hits), "results": hits}
            out["human"] = _human(out["results"])
            return out

        out = {"ok": True, "brain": brain, "results": rows}
        out["human"] = _human(rows)
        return out
    finally:
        close_engine(s)