"""Regression tests for code-review security and correctness fixes."""
from __future__ import annotations

import tempfile
from pathlib import Path

import pytest

from positronic_ai.brains import init_brain
from positronic_ai.cli import _parse
from positronic_ai.config import load_config, set_key, validate_brain_name
from positronic_ai.engine import close_engine, open_engine
from positronic_ai.objects import object_digest
from positronic_ai.ops import config as op_config
from positronic_ai.ops import delete as op_delete
from positronic_ai.ops import ingest as op_ingest
from positronic_ai.ops import query as op_query
from positronic_ai.ops import recall as op_recall
from positronic_ai.ops import update as op_update
from positronic_ai.threat import score_threat
from positronic_ai.vision import detect_table


def test_validate_brain_name_blocks_traversal():
    for bad in ("..", "../evil", "/etc/passwd", "a/b", "a\\b", ".hidden", "", "x..y"):
        with pytest.raises(ValueError):
            validate_brain_name(bad)
    assert validate_brain_name("kairos") == "kairos"
    assert validate_brain_name("my-brain_1.0") == "my-brain_1.0"


def test_delete_blocks_path_traversal():
    with tempfile.TemporaryDirectory() as d:
        init_brain(d, "kairos", "balanced", "lexical")
        with pytest.raises(ValueError):
            op_delete.run(d, brain="..", force=True)
        assert (Path(d) / ".positronic" / "config.json").exists()


def test_set_key_engine_merges_existing_knobs():
    with tempfile.TemporaryDirectory() as d:
        init_brain(d, "kairos", "balanced", "lexical")
        set_key(d, "engine", {"threshold": 0.2}, brain="kairos")
        set_key(d, "engine", {"dedup_window": 12}, brain="kairos")
        eng = load_config(d)["brains"]["kairos"]["engine"]
        assert eng["threshold"] == 0.2
        assert eng["dedup_window"] == 12


def test_config_capture_user_false_and_engine_json():
    with tempfile.TemporaryDirectory() as d:
        init_brain(d, "kairos", "balanced", "lexical")
        op_config.run(d, key="capture_user", value="true")
        assert load_config(d)["capture_user"] is True
        op_config.run(d, key="capture_user", value="false")
        assert load_config(d)["capture_user"] is False
        op_config.run(d, key="engine", value='{"threshold": 0.25}', brain="kairos")
        assert load_config(d)["brains"]["kairos"]["engine"]["threshold"] == 0.25


def test_query_sql_blocks_write_pragmas_and_runs_readonly():
    with tempfile.TemporaryDirectory() as d:
        init_brain(d, "kairos", "balanced", "lexical")
        with pytest.raises(ValueError):
            op_query.run(d, brain="kairos", sql="PRAGMA writable_schema=ON")
        with pytest.raises(ValueError):
            op_query.run(d, brain="kairos", sql="PRAGMA journal_mode=DELETE")
        with pytest.raises(ValueError):
            op_query.run(d, brain="kairos", sql="-- comment\nDELETE FROM episode")
        res = op_query.run(d, brain="kairos", sql="PRAGMA table_info(episode)")
        assert res["ok"] is True
        assert any(r["name"] == "id" for r in res["results"])


def test_query_and_recall_clamp_negative_k():
    with tempfile.TemporaryDirectory() as d:
        init_brain(d, "kairos", "balanced", "lexical")
        op_ingest.run(d, "alpha invoice payment")
        op_ingest.run(d, "beta invoice payment")
        qres = op_query.run(d, brain="kairos", anchors=True, k=-1)
        assert qres["ok"] is True
        rres = op_recall.run(d, "invoice", k=-5)
        assert len(rres["results"]) <= 1


def test_object_digest_returns_latest_consolidation():
    from positronic_ai.ops import consolidate as op_consolidate
    with tempfile.TemporaryDirectory() as d:
        init_brain(d, "kairos", "balanced", "lexical")
        op_ingest.run(d, "alpha-widget initial design", brain="kairos")
        c1 = op_consolidate.run(d, "old consolidation alpha-widget", brain="kairos")
        c2 = op_consolidate.run(d, "newest consolidation alpha-widget", brain="kairos")
        s, _e = open_engine(d, "kairos")
        try:
            obj = s.conn.execute("SELECT id FROM object LIMIT 1").fetchone()
            assert obj is not None
            oid = obj["id"]
            s.conn.execute(
                "INSERT OR IGNORE INTO object_sighting(object_id, episode_id, channel, confidence) VALUES (?, ?, 'mention', 1.0)",
                (oid, c1["episode_id"]),
            )
            s.conn.execute(
                "INSERT OR IGNORE INTO object_sighting(object_id, episode_id, channel, confidence) VALUES (?, ?, 'mention', 1.0)",
                (oid, c2["episode_id"]),
            )
            s.conn.commit()
            dig = object_digest(s, oid)
            assert dig["latest_consolidation"] is not None
            assert "newest consolidation" in dig["latest_consolidation"]
        finally:
            close_engine(s)


def test_threat_detects_subdomain_punycode():
    v = score_threat(
        sender="alerts@example.com",
        subject="Notice",
        body="Visit https://login.xn--pple-43d.com/verify",
        sender_history_count=5,
    )
    assert v["tag"] == "phishing"
    assert "punycode-link" in v["reasons"]


def test_vision_link_lines_does_not_double_count_headers():
    txt = "From: Alice\nTo: Bob\nhttp://example.com\nhello world\n"
    _, sig = detect_table(txt)
    assert sig["hdr_lines"] == 2
    assert sig["link_lines"] == 1


def test_cli_double_dash_stops_option_parsing():
    args, flags = _parse(["--brain", "kairos", "--", "--sql", "DELETE FROM episode"])
    assert flags["brain"] == ["kairos"]
    assert "sql" not in flags
    assert args == ["--sql", "DELETE FROM episode"]


def test_update_rejects_traversal_job_id():
    with pytest.raises(ValueError):
        op_update.get_log_path("../../etc/passwd")


def test_server_cors_allows_thunderbird_and_localhost_ports():
    import re
    try:
        from positronic_ai.server import app as srv
    except ImportError:
        pytest.skip("fastapi not installed")
    pat = re.compile(srv._CORS_DEFAULT_REGEX)
    assert pat.match("moz-extension://6ed24305-df0a-44ee-a2c2-e7349fee270b")
    assert pat.match("chrome-extension://abcdefghijklmnop")
    assert pat.match("http://127.0.0.1:2114")
    assert pat.match("http://localhost:8080")
    assert not pat.match("https://evil.example")
    assert not pat.match("http://127.0.0.1.evil.example")
    req = srv.AttachRequest(
        messageId="<abc@example.com>", filename="a.pdf", content_b64="YQ=="
    )
    assert (req.message_id or req.messageId) == "<abc@example.com>"
