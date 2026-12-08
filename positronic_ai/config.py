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

"""Config for .positronic/config.json — full key set, zod-equivalent validation."""
import json
import os
import re
import tempfile
from pathlib import Path

_BRAIN_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")


def validate_brain_name(name) -> str:
    """Ensure a brain name is a single safe directory slug (no traversal)."""
    if not isinstance(name, str) or not name:
        raise ValueError(f"invalid brain name: {name!r}")
    if ".." in name or "/" in name or "\\" in name or not _BRAIN_NAME_RE.fullmatch(name):
        raise ValueError(
            f"invalid brain name {name!r}: must match [A-Za-z0-9][A-Za-z0-9._-]{{0,63}} "
            "with no path separators or '..'")
    return name


def brain_dir(project_dir, name: str) -> Path:
    """Resolve .positronic/brains/<name> and assert containment inside brains root."""
    safe = validate_brain_name(name)
    root = (Path(project_dir) / ".positronic" / "brains").resolve()
    target = (root / safe).resolve()
    if not target.is_relative_to(root) or target == root:
        raise ValueError(f"invalid brain name {name!r}: escapes brains directory")
    return Path(project_dir) / ".positronic" / "brains" / safe

BGE_ENV = "POSITRONIC_BGE_URL"
EXAMPLE_LOCAL_URL = "http://localhost:8090"

ALLOWED_PROFILES = {"balanced", "archival", "long_term", "short_term"}
ALLOWED_EMBEDS = {"lexical", "local", "remote"}
ENGRAM_TAG = "v0.3.1"
CONFIG_KEYS = {"profile", "embed", "embed_model", "threshold", "live",
               "local_url", "eg2_url", "remote_url", "remote_key", "engram_tag",
               "vision_url",
               "consolidate_every", "prune_every", "dedup",
               "since_consolidate", "since_prune", "capture_user"}
# The file path is embed.local_url, so accept the natural dotted spelling as
# well as the short CLI spelling. Both land on the same key.
_EMBED_ALIASES = {"embed.local_url": "local_url",
                  "embed.eg2_url": "eg2_url",
                  "embed.vision_url": "vision_url",
                  "embed.remote_url": "remote_url",
                  "embed.remote_key": "remote_key"}
_ACCEPTED_KEYS = sorted(CONFIG_KEYS | {"engine", "threat"} | set(_EMBED_ALIASES))
# Structural defaults only. No server address here: a URL in a config file
# must mean somebody chose it, never that a default was merged in silently.
_DEFAULT = {"brains": {}, "live": True,
            "embed": {}, "engram_tag": ENGRAM_TAG,
            "auto": {"consolidate_every": 0, "prune_every": 0},
            "counters": {"since_consolidate": 0, "since_prune": 0},
            "dedup": False, "capture_user": False}

def _config_path(project_dir) -> Path:
    return Path(project_dir) / ".positronic" / "config.json"


def embedding_url(cfg: dict, url_key: str = "local_url") -> str:
    """Address the runtime embedder uses: $BGE_ENV, then config, then legacy.

    The health reporter stops at config and says `unset` when no address was
    configured. The embedder keeps the historical localhost as a last resort
    so brains made before URLs were configurable still encode. That fallback
    is never materialised into a config file.
    """
    env = os.environ.get(BGE_ENV)
    if env and env.strip().lower() != "off":
        return env
    embed_cfg = cfg.get("embed") or {}
    return (embed_cfg.get(url_key) or embed_cfg.get("local_url")
            or EXAMPLE_LOCAL_URL)

def _merge_defaults(cfg: dict) -> dict:
    for k, v in _DEFAULT.items():
        if k not in cfg:
            cfg[k] = json.loads(json.dumps(v))
        elif isinstance(v, dict) and isinstance(cfg[k], dict):
            for kk, vv in v.items():
                cfg[k].setdefault(kk, json.loads(json.dumps(vv)))
    return cfg

def load_config(project_dir) -> dict:
    p = _config_path(project_dir)
    if not p.exists():
        return json.loads(json.dumps(_DEFAULT))
    data = json.loads(p.read_text())
    _merge_defaults(data)
    _validate(data)
    return data

def _validate(cfg: dict) -> None:
    from memeng.engine import MemoryEngine
    engine_knobs = set(MemoryEngine.default_config())
    for name, b in cfg.get("brains", {}).items():
        validate_brain_name(name)
        prof = b.get("profile")
        if prof and prof not in ALLOWED_PROFILES:
            raise ValueError(f"unknown retention profile: {prof}")
        emb = b.get("embed")
        if emb and emb not in ALLOWED_EMBEDS:
            raise ValueError(f"unknown embed choice: {emb}")
        # Per-brain engine knobs. Rejecting unknown names is the whole point:
        # memeng silently ignores a key it does not read, so a typo would
        # otherwise be a setting that appears to work and does not.
        nested = b.get("engine") or {}
        if not isinstance(nested, dict):
            raise ValueError(  # noqa: TRY004 (CLI catches ValueError)
                f"brains.{name}.engine must be an object")
        unknown = sorted(set(nested) - engine_knobs)
        if unknown:
            raise ValueError(
                f"brains.{name}.engine has unknown knob(s): {unknown}. "
                f"Known knobs: {sorted(engine_knobs)}")
        thr = b.get("threshold")
        if thr is not None and not (0.0 <= float(thr) <= 1.0):
            raise ValueError(f"brains.{name}.threshold must be in [0,1]")
        if b.get("threat") is not None:
            from .threat import validate_spec_override
            validate_spec_override(b["threat"], brain=name)
    live = cfg.get("live")
    if live is not None and not isinstance(live, bool):
        raise ValueError("live must be a boolean")
    auto = cfg.get("auto") or {}
    for k in ("consolidate_every", "prune_every"):
        v = auto.get(k, 0)
        if not isinstance(v, int) or isinstance(v, bool) or v < 0:
            raise ValueError(f"auto.{k} must be a non-negative integer")
    counters = cfg.get("counters") or {}
    for k in ("since_consolidate", "since_prune"):
        v = counters.get(k, 0)
        if not isinstance(v, int) or isinstance(v, bool) or v < 0:
            raise ValueError(f"counters.{k} must be a non-negative integer")
    dedup = cfg.get("dedup")
    if dedup is not None and not isinstance(dedup, bool):
        raise ValueError("dedup must be a boolean")
    capture_user = cfg.get("capture_user")
    if capture_user is not None and not isinstance(capture_user, bool):
        raise ValueError("capture_user must be a boolean")

def save_config(project_dir, cfg: dict) -> None:
    _validate(cfg)
    _merge_defaults(cfg)
    p = _config_path(project_dir)
    p.parent.mkdir(parents=True, exist_ok=True)
    prev_stat = None
    try:
        prev_stat = p.stat()
    except OSError:
        prev_stat = None
    payload = json.dumps(cfg, indent=2)
    fd, tmp_name = tempfile.mkstemp(prefix=".config-", suffix=".tmp", dir=str(p.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(payload)
            fh.flush()
        if prev_stat is not None:
            try:
                os.chmod(tmp_name, prev_stat.st_mode & 0o777)
            except OSError:
                pass
            if hasattr(os, "chown"):
                try:
                    os.chown(tmp_name, prev_stat.st_uid, prev_stat.st_gid)
                except OSError:
                    pass
        os.replace(tmp_name, p)
    except Exception:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise

def get_brains(project_dir) -> dict:
    return load_config(project_dir).get("brains", {})

def set_key(project_dir, key: str, value, *, brain: str | None = None) -> dict:
    """Set one config key; returns {changed, before, after}.

    `embed.local_url` and `local_url` are accepted spellings of the same key;
    the dotted form matches the path in .positronic/config.json.
    """
    key = _EMBED_ALIASES.get(key, key)
    cfg = load_config(project_dir)
    before = json.loads(json.dumps(cfg))
    if key in ("profile", "embed", "embed_model", "threshold", "engine", "threat"):
        if not brain:
            raise ValueError(
                "brain required for per-brain key: "
                "profile|embed|embed_model|threshold|engine|threat")
        if brain not in cfg["brains"]:
            raise ValueError(f"unknown brain {brain}")
        if key == "profile" and value not in ALLOWED_PROFILES:
            raise ValueError(f"unknown profile {value}")
        if key == "embed" and value not in ALLOWED_EMBEDS:
            raise ValueError(f"unknown embed choice {value}")
        if key == "embed_model":
            from .embed import EMBED_MODELS, known_models
            if value not in EMBED_MODELS:
                raise ValueError(
                    f"unknown embed_model {value!r}; known: {known_models()}")
        if key == "threshold":
            value = float(value)
        if key == "engine":
            # Merge, so setting one knob does not erase the others.
            patch = value or {}
            if not isinstance(patch, dict):
                raise ValueError("engine must be an object of knob -> value")
            merged = dict(cfg["brains"][brain].get("engine") or {})
            merged.update(patch)
            value = merged
        if key == "threat":
            cfg["brains"][brain]["threat"] = value
            value = cfg["brains"][brain]["threat"]
        cfg["brains"][brain][key] = value
    elif key == "live":
        cfg["live"] = bool(value)
    elif key == "local_url":
        cfg.setdefault("embed", {})["local_url"] = value
    elif key == "eg2_url":
        cfg.setdefault("embed", {})["eg2_url"] = value
    elif key == "vision_url":
        cfg.setdefault("embed", {})["vision_url"] = value
    elif key == "remote_url":
        cfg.setdefault("embed", {})["remote_url"] = value
    elif key == "remote_key":
        cfg.setdefault("embed", {})["remote_key"] = value
    elif key == "engram_tag":
        cfg["engram_tag"] = value
    elif key in ("consolidate_every", "prune_every"):
        cfg.setdefault("auto", {})[key] = int(value)
    elif key == "dedup":
        cfg["dedup"] = bool(value)
    elif key == "capture_user":
        cfg["capture_user"] = bool(value)
    elif key in ("since_consolidate", "since_prune"):
        cfg.setdefault("counters", {})[key] = int(value)
    else:
        raise ValueError(f"unknown key {key} "
                         f"(accepted: {' | '.join(_ACCEPTED_KEYS)})")
    save_config(project_dir, cfg)
    return {"changed": [key], "before": before, "after": load_config(project_dir)}