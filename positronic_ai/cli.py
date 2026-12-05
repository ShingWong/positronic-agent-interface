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

"""CLI — verb dispatch over ops.*; console script entry is `main`."""
import json
import os
import sys

from . import ops

OPS = {
    "init": ops.init.run,
    "info": ops.info.run,
    "stats": ops.stats.run,
    "config": ops.config.run,
    "brain-test": ops.brain_test.run,
    "llm-stat": ops.llm_stat.run,
    "llm-setup": ops.llm_setup.run,
    "update": ops.update.run,
    "delete": ops.delete.run,
    "query": ops.query.run,
    "prune": ops.prune.run,
    "consolidate": ops.consolidate.run,
    "ingest": ops.ingest.run,
    "ingest-log": ops.ingest_log.run,
    "recall": ops.recall.run,
    "ask": ops.ask.run,
    "tag": ops.tag.run,
    "wake": ops.wake.run,
    "doctor": ops.doctor.run,
}

USAGE = "positronic <verb> [args]\nverbs: " + " | ".join(OPS)

_VALUE_FLAGS = {"brain", "k", "sql", "cue", "text", "arousal", "tier",
                "status", "tail", "pin", "value", "key", "profile", "embed",
                "auto-consolidate", "auto-prune", "role", "consolidation",
                "context", "tag", "episode-id", "episode", "message-id",
                "axis", "wall-now", "object", "since", "until", "stream",
                "schema", "file", "domain", "limit", "from-db"}


def _parse(argv) -> tuple[list[str], dict]:
    args, flags = [], {}
    i, n = 0, len(argv)
    while i < n:
        a = argv[i]
        if a == "--":
            args.extend(argv[i + 1:])
            break
        if not a.startswith("--"):
            args.append(a)
            i += 1
            continue
        name = a[2:]
        if "=" in name:
            k, v = name.split("=", 1)
            if k == "brain":
                flags.setdefault("brain", []).append(v)
            else:
                flags[k] = v
        elif name == "brain":
            if i + 1 < n and not argv[i + 1].startswith("--"):
                flags.setdefault("brain", []).append(argv[i + 1])
                i += 1
            else:
                flags.setdefault("brain", []).append("")
        elif name in _VALUE_FLAGS:
            if i + 1 < n and not argv[i + 1].startswith("--"):
                flags[name] = argv[i + 1]
                i += 1
            else:
                flags[name] = None
        else:
            flags[name] = True
        i += 1
    return args, flags


def _brain(flags: dict) -> str | None:
    names = flags.get("brain") or []
    return names[-1] if names else None


def _flag(flags: dict, name: str) -> bool:
    v = flags.get(name)
    if isinstance(v, str):
        return v.lower() not in ("false", "0", "no", "off", "")
    return bool(v)


def _int(flags: dict, name: str, default=None) -> int | None:
    v = flags.get(name)
    return default if v in (None, True, False) else int(v)


def _float(flags: dict, name: str, default=None) -> float | None:
    v = flags.get(name)
    return default if v in (None, True, False) else float(v)


def _text(args: list[str], flags: dict) -> str | None:
    t = flags.get("text")
    if t not in (None, True, False):
        return t
    return " ".join(args) or None


def _run(verb, dir, args, flags) -> dict:
    if verb == "init":
        names = flags.get("brain") or []
        profile = flags.get("profile") or "balanced"
        embed = flags.get("embed") or "lexical"
        from_db = flags.get("from-db")
        if "from-db" in flags and from_db in (None, True, False):
            raise ValueError("--from-db needs a path to a memory.db")
        if from_db not in (None, True, False) and len(names) != 1:
            raise ValueError(
                "--from-db names one store for one brain: pass exactly one "
                f"--brain, got {len(names)}")
        brains = [{"name": n, "profile": profile, "embed": embed,
                   **({"from_db": from_db} if from_db not in
                      (None, True, False) else {})} for n in names]
        live = None
        if "live" in flags:
            live = _flag(flags, "live")
        elif _flag(flags, "no-live"):
            live = False
        ac = _int(flags, "auto-consolidate", None)
        ap = _int(flags, "auto-prune", None)
        return OPS["init"](dir, brains=brains, force=_flag(flags, "force"),
                           live=live, auto_consolidate=ac, auto_prune=ap)
    if verb == "info":
        return OPS["info"](dir)
    if verb == "wake":
        return OPS["wake"](dir)
    if verb == "stats":
        return OPS["stats"](dir, brain=_brain(flags))
    if verb == "config":
        key = flags.get("key") or (args[0] if args else None)
        value = flags.get("value")
        if value is None and len(args) > 1:
            value = args[1]
        return OPS["config"](dir, key=key, value=value, brain=_brain(flags),
                             confirm=_flag(flags, "confirm"),
                             show_secrets=_flag(flags, "show-secrets"))
    if verb == "brain-test":
        return OPS["brain-test"](dir, brain=_brain(flags),
                                 k=_int(flags, "k", 3))
    if verb == "llm-stat":
        return OPS["llm-stat"](dir)
    if verb == "llm-setup":
        tier = flags.get("tier") or (args[0] if args else "3")
        return OPS["llm-setup"](tier)
    if verb == "update":
        return OPS["update"](check=_flag(flags, "check"), pin=flags.get("pin"),
                             status=flags.get("status"),
                             tail=_int(flags, "tail"), dir=dir)
    if verb == "delete":
        return OPS["delete"](dir, brain=_brain(flags),
                             force=_flag(flags, "force"))
    if verb == "query":
        cons = flags.get("consolidation")
        if cons not in (None, "only", "first"):
            raise ValueError(
                f"consolidation must be 'only' or 'first', got {cons!r}")
        return OPS["query"](dir, brain=_brain(flags), text=_text(args, flags),
                            sql=flags.get("sql"), cue=flags.get("cue"),
                            objects=_flag(flags, "objects"),
                            anchors=_flag(flags, "anchors"),
                            sightings=_flag(flags, "sightings"),
                            k=_int(flags, "k", 8), consolidation=cons,
                            context_window=_int(flags, "context", 0),
                            describe=_flag(flags, "describe"),
                            object_ref=flags.get("object"),
                            range_=_flag(flags, "range"),
                            since=flags.get("since"),
                            until=flags.get("until"),
                            stream=flags.get("stream"))
    if verb == "prune":
        return OPS["prune"](dir, brain=_brain(flags),
                            decay_axis=flags.get("axis", "tau"),
                            wall_now=_float(flags, "wall-now", None))
    if verb == "consolidate":
        return OPS["consolidate"](dir, _text(args, flags), brain=_brain(flags),
                                  arousal=_float(flags, "arousal", 0.4))
    if verb == "ingest":
        role = flags.get("role")
        if role in (None, True, False):
            role = "assistant"
        return OPS["ingest"](dir, _text(args, flags), brain=_brain(flags),
                             arousal=_float(flags, "arousal", 0.5),
                             dedup=(_flag(flags, "dedup") if "dedup" in flags else None),
                             role=role)
    if verb == "ingest-log":
        return OPS["ingest-log"](dir, schema=flags.get("schema"),
                                 file=flags.get("file"),
                                 brain=_brain(flags),
                                 domain=flags.get("domain"),
                                 stream=flags.get("stream"),
                                 since=flags.get("since"),
                                 until=flags.get("until"),
                                 limit=_int(flags, "limit", None),
                                 dry_run=_flag(flags, "dry-run"),
                                 skip_validate=_flag(flags,
                                                     "skip-validate"))
    if verb == "recall":
        cons = flags.get("consolidation")
        if cons not in (None, "only", "first"):
            raise ValueError(
                f"consolidation must be 'only' or 'first', got {cons!r}")
        return OPS["recall"](dir, _text(args, flags), k=_int(flags, "k", 8),
                             consolidation=cons,
                             context_window=_int(flags, "context", 0))
    if verb == "ask":
        return OPS["ask"](dir, " ".join(args) or flags.get("text") or "")
    if verb == "tag":
        return OPS["tag"](dir, brain=_brain(flags),
                          episode_id=flags.get("episode-id") or flags.get("episode"),
                          message_id=flags.get("message-id"),
                          tag=(args[0] if args else flags.get("tag")))
    if verb == "doctor":
        return OPS["doctor"](dir)
    raise ValueError(f"unhandled verb {verb}")


def _emit(out, use_json: bool) -> None:
    if use_json:
        print(json.dumps(out, indent=2, default=str))
    elif isinstance(out, dict) and isinstance(out.get("human"), str):
        print(out["human"])
    else:
        print(json.dumps(out, indent=2, default=str))


def main(argv=None) -> int:
    argv = list(argv) if argv is not None else sys.argv[1:]
    if not argv:
        print(USAGE, file=sys.stderr)
        return 1
    verb = argv[0]
    if verb not in OPS:
        print(USAGE, file=sys.stderr)
        return 1
    args, flags = _parse(argv[1:])
    try:
        out = _run(verb, os.getcwd(), args, flags)
    except Exception as ex:  # noqa: BLE001  (CLI boundary — any verb error surfaces as exit 1)
        print(f"{verb}: {ex}", file=sys.stderr)
        return 1
    _emit(out, bool(flags.get("json")))
    return 0