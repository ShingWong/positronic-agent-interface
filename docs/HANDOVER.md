# Handover — PEEP / `pai-core` invariant spec

> From: PEEP owner-agent (subagent) · To: hub / next owner
> Project: `192.0.2.19:/usr/local/devel/positronic/positronic-agent-interface`
> (remote host; run brain calls there)
> Brain: `positronic-agent-interface`
> (`uuid 99acf2cc-b0ed-4008-8b08-c3f72bd24bb3`)
> Wave: 3 · Status: specified; WO-2.6 security blockers implemented 2026-12-15
> Baseline: prior `e340f48`; WO-2.6 security fixes committed 2026-12-15

## Mission (as handed over)

Write the invariant spec for the PEEP wire contract and the portable
`pai-core`: episode identity/tau, dedupe, federation, local/remote parity,
storage, auth, retention/legal hold, errors, versioning, and licensing.

## What I did

1. **Brain-first.** Queried the project brain with the explicit `dir`:
   - `positronic_info` → `{version:0.1.0, engram_tag:v0.3.1, brain uuid
     99acf2cc…, tiers: engram ok / lexical ok / bge down / llama missing}`.
   - `positronic_recall` for “PEEP ingest recall federation tau dedupe
     pai-core” → **0 results**; `positronic_query objects:true` → **empty**.
   - Conclusion: the brain is initialized but empty. I did **not** use the
     sure-master brain. Everything below is from repo evidence.
2. **Read the contract and the code** (not just the docs): `api-spec.md`,
   `DESIGN.md`, `README.md`, `AGENTS.md`, `CLA.md`, `LICENSE`, `docs/`
   (USER-GUIDE, s3-archive, diag-recipes), all of `positronic_ai/` server +
   ops + config + engine + archive, all of `pai-core/src`, and the relevant
   tests.
3. **Ran the executable evidence I could**:
   - 25 passed: `test_peep_conformance`, `test_recall`,
     `test_recall_superseded`, `test_ingest`, `test_ingest_kind_dedup`,
     `test_objects`.
   - 12 passed: `test_auto`.
   - 22 passed / 1 failed in `test_archive` + `test_ingest_kind_dedup`; the
     single failure is `ModuleNotFoundError: boto3` (the `test` extra is not
     installed in this sandbox), not a behaviour failure. CI installs
     `.[test]`.
   - **42 passed / 1 skipped** in `pai-core` (`npm ci && npm test`; 6 files,
     including Turso conformance). The skip is the sqlite-wasm durable-reopen
     case.
   - **Not run:** FastAPI tests (`fastapi` absent here; they run in CI). CI
     runs **pytest only** (`ci.yml:25`), so `pai-core` tests are not CI-backed
     even though they are locally green.
4. **Wrote the spec** against the hub template, with a machine-readable
   companion and this handover.

## Deliverables

| File | Purpose |
|---|---|
| `docs/INVARIANTS.md` | PART-SPEC: purpose, non-goals, owned state, contracts, 36 invariants, parity divergence list, bounds, failure, security/licensing, migration, test plan, open items, changelog |
| `spec/invariants.yaml` | 36 machine-readable invariants (`id/title/statement/type/enforcement/evidence/status/failure`) + 12 `open_items` |
| `docs/HANDOVER.md` | this file |

No source, config, test or build file was modified. Nothing was committed or
pushed. `.positronic/` is initialized and gitignored; no brain writes were made.

## Enforced vs specified (the headline)

**Enforced and tested (in this session or CI):**
message-id hard dedupe (kind-independent), scoped body dedupe, tau presence and
core monotonicity, episode identity, federation source tagging + RRF ordering,
read-only SQL guard, retention profiles, Object Lock proof + archive key
hygiene, upload bounds, `engram_tag`/embed-profile pin.

**Enforced but not directly tested in this session:** duplicate/live=false
counter semantics (code order), cross-brain content non-write, `remote_key`
masking, `pai-core` pure planner.

**Specified but NOT enforced (real gaps):**
- **PEEP-016 — no authn/authz at all.** No middleware/dependency/key/session;
  default bind `0.0.0.0:8080`; CORS `*` with credentials. Anyone who reaches
  the port can read/write any brain.
- **PEEP-026 — `capture_user` is documented as a privacy gate but is never
  read by `ops/ingest.run`.** Role-tagged user content is stored regardless.
- **PEEP-003 — no single typed error envelope.** CLI strings; HTTP mixes
  404/422 with HTTP 200 + `{error}`.
- **PEEP-007 — no explicit RRF tiebreak.**
- **PEEP-014/PEEP-015 — parity/schema are decision-level only; data-plane
  shapes diverge and the `episode` DDL is duplicated per engine.**

## Local/remote parity — result

**Verdict: partial and decision-level, not data-plane.** The only automated
parity is on pure functions (`chunkMarkdown`, `scoreThreat`, `detectTable`,
`normalizeMessageId`) in `pai-core/tests/parity.test.ts`. There is no
ingest/recall result-shape parity test. Eleven explicit divergences (D1–D11)
are listed in `docs/INVARIANTS.md` §5.1. The load-bearing ones:

- ingest return keys differ; duplicate shape differs (`skipped`/`by` absent,
  `tau` 0 vs null);
- recall hit shape differs (core has no `brain`/`kind`/`salience`/`fallback`,
  no `total`, no `object` digest);
- core has no federation, no body dedupe, no `ask`, no archive;
- tau is engine-owned on the server vs fixed +0.1 in core, so tau is not
  portable;
- the core `episode` table is a subset mirror, not the server schema.

I did **not** change behavior to make parity pass. The divergence list is the
deliverable.

## Federation evidence

- Code: `positronic_ai/ops/recall.py:71-141` iterates configured brains (or an
  explicit filter), tags each hit with `brain`, fuses by `1/(60+rank)`, sorts
  descending, truncates after fusion; `ask.py:49-64` scans brains in order and
  returns the first fuzzy object match; a failing brain is skipped, never
  written.
- Tests that passed: `test_recall.py::test_recall_shared_word_fuses_both_brains`
  (both brains present, scores sorted), `test_recall_alpha_hits_kairos`,
  `test_recall_beta_hits_research`, filter/empty cases; `test_isolation.py`
  pins the cross-brain read failure mode (runs in CI; `fastapi` absent here).
- Caveat: federation opens each store, and `SQLiteStore.__init__` runs
  idempotent schema DDL. There is no episode-content write, but “never writes
  at all” is not literally true (`OPEN-PEEP-012`).

## Consumer assumptions (what downstream clients are relying on)

1. The verb contract is the JSON dict from `run(...)`; the traps are the
   divergences in D1–D3, so a client must be written for one implementation,
   not “PAI” generically.
2. `recall` hits always carry `tau`, `wall`, `episode_id`, `brain`,
   `rrf_score`, `snippet` (server). `pai-core` hits lack `brain`/`total`.
3. `message_id` dedupe is brain-wide and kind-independent; a replay must be
   cheap (the server has a `find_duplicate` pre-probe; the HTTP path uses it).
4. The HTTP server is assumed to sit behind an authenticating proxy — nothing
   in the repo provides auth. Do not expose it directly.
5. Brain isolation is assumed to be configured via `POSITRONIC_MAIL_BRAIN`; an
   unpinned instance intentionally fans out and accepts client brain names.
6. The archive is assumed to be a compliance archive; the code only proves “an
   unexpired Object Lock of some mode”, not `COMPLIANCE`
   (`OPEN-PEEP-007`).
7. `capture_user=false` is assumed to protect user content; it does not
   (`OPEN-PEEP-008`).
8. `engram_tag` is assumed to describe the engine; it is a repo constant
   (`v0.3.1`) and `info` reports it, but there is no runtime negotiation.

## Open questions (full list in `spec/invariants.yaml`)

- Is `sure-store` a rename of `memeng` or a different engine? **No
  `sure-store` reference exists in this checkout**; the dependency is
  `memeng`, pinned at `54363da` (v0.3.1 + the superseded-retrieval fix). This is
  the biggest documentation/reality mismatch (`OPEN-PEEP-001`).
- Where is the PEEP RFC and its version? “Level 1” exists only in a test
  docstring (`OPEN-PEEP-002`).
- Authn/authz design and per-tenant scoping (`OPEN-PEEP-005`).
- Should `archived:true` require `COMPLIANCE` (`OPEN-PEEP-007`)?
- Fix or correct `capture_user` (`OPEN-PEEP-008`).
- Data-shape parity fixtures (`OPEN-PEEP-009`); HTTP body/k/fan-out/timeout
  caps (`OPEN-PEEP-010`); RRF tiebreak (`OPEN-PEEP-011`); federation DDL
  (`OPEN-PEEP-012`); schema migration runbook (`OPEN-PEEP-003`); core engine
  migration (`OPEN-PEEP-004`); third-party notices/SBOM (`OPEN-PEEP-006`).

## Top 3 risks / gaps

1. **No authentication or authorization on the HTTP transport.** Default
   `0.0.0.0:8080`, wildcard CORS, arbitrary client-chosen brains, auto-
   provisioning on ingest. Any reachable instance is a full read/write memory
   store. This blocks any network deployment (`PEEP-016`, `OPEN-PEEP-005`).
2. **The privacy gate is a false claim.** `capture_user=false` is documented
   as preventing user-role capture, but `ops/ingest.run` never reads it, so
   user content is stored anyway. A privacy/security review would fail on this
   (`PEEP-026`, `OPEN-PEEP-008`).
3. **Parity and engine naming are assumptions, not contracts.** `pai-core`
   and the server diverge on ingest/duplicate/recall shapes, core has no
   federation/body-dedupe/archive, and the brief’s `sure-store` engine does not
   exist in the repo (`memeng` does). A consumer or a second host that treats
   “PAI” as one contract will break (`PEEP-014`, `OPEN-PEEP-001`,
   `OPEN-PEEP-009`).

## Since the spec (2026-12-01)

The spec was written against a clean tree at `84efe36` with CI red on a
superseded-recall test. Since then:

- **PR #2 `feat/embedding-url-config`** — the embedder no longer invents
  `localhost:8090`. Resolution is `$POSITRONIC_BGE_URL` → `embed.local_url` →
  documented legacy runtime fallback. `doctor`/`info`/`llm-stat` return
  `bge_url` and `bge_source` (`env|config|unset`); `set_key` accepts the dotted
  `embed.*` spellings; `init` warns when a semantic brain has no backend.
- **PR #3 `fix/pin-memeng-retrieval`** — the red test was the dependency pin,
  not the filter: `memeng@v0.3.1` predates the retrieval fix. Pinned to
  `54363da` (v0.3.1 + optional SQLite durability, default unchanged + the
  superseded-retrieval fix).
- **PR #4 `docs/open-peep-013-closed`** — `OPEN-PEEP-013` closed with that
  evidence; OPEN items 13 → 12.
- CI on `main` at `528e134`: green. A clean venv with
  `POSITRONIC_BGE_URL=off`: 252 passed, 3 skipped (the live-BGE tests).

At 2026-12-01, still blocking: no HTTP auth (`PEEP-016`), `capture_user` was
a false privacy gate (`PEEP-026`), and there was no data-plane parity contract.
(WO-2.6 closed PEEP-016 and PEEP-026 — see the 2026-12-15 section below.)

## Files changed (spec pass)

- `docs/INVARIANTS.md` — new
- `spec/invariants.yaml` — new
- `docs/HANDOVER.md` — new

Later code changes are listed under “Since the spec” above; no invariant was
changed by them.

## How to verify

```bash
cd /usr/local/devel/positronic/positronic-agent-interface   # or over ssh
# CI matrix: clean venv, embedding service off
python3 -m venv /tmp/peep-venv
/tmp/peep-venv/bin/pip install -e ".[test]"
POSITRONIC_BGE_URL=off /tmp/peep-venv/bin/python -m pytest -q
# 252 passed, 3 skipped (the live-BGE tests)

(cd pai-core && npm ci && npm test)   # 42 passed, 1 skipped; not in CI
```

## Keeping this current

This is the project's live handover, not a snapshot. On every change that
alters behaviour, a gate, a dependency, a version, or an OPEN item: update the
baseline head, the verification command/result, and the change log here; then
update `sure-master/spec/parts.yaml` and the hub record. Hub
`spec/handovers/` and `spec/reviews/` are snapshots and are not edited for
project progress.

## Since the spec (2026-12-15) — WO-2.6 enterprise security blockers

- **HUB-SEC-001 / PEEP-016 / OPEN-PEEP-005 — closed.** The HTTP transport now
  requires a Bearer HS256 JWT on every route except `GET /health`
  (`positronic_ai/server/auth.py`; dependency on every route in `app.py`).
  Tokens must be signed with `POSITRONIC_JWT_SECRET` (>=32 bytes; unset/short
  fails closed with 503 `auth-unavailable`), carry a non-empty `sub` and an
  unexpired numeric `exp`, and are checked for optional `nbf`/`iat`, issuer and
  audience. An optional `brains` claim is enforced as a per-token allowlist on
  every brain route (403 outside it; multi-brain reads default to the allowed
  set; metadata discloses only allowed brains). Default bind remains
  `127.0.0.1`; `POSITRONIC_SERVER_HOST` is required to override it. CORS is an
  explicit allowlist (`POSITRONIC_CORS_ORIGINS`) that rejects wildcard/malformed
  origins, defaults to the localhost/extension regex, and always sets
  `allow_credentials=false` with GET/POST/OPTIONS and Authorization/Content-Type.
- **HUB-SEC-003 / PEEP-026 / OPEN-PEEP-008 — closed.** `ops/ingest.run` now
  enforces `capture_user`: when false (the default), `role="user"` ingest
  returns `{encoded:false, skipped:true, reason:"capture_user=false"}` before
  opening the engine, writing, advancing counters, or recording a message-id.
  Assistant-role ingest is unchanged, and the HTTP archive path skips gated
  ingests.
- **Regression coverage:** new `tests/test_server_auth.py` (401/503 fail-closed,
  malformed/alg-none/tampered/expired/wrong-signature tokens, per-token brain
  scoping, CORS wildcard rejection, bind default), plus capture_user fail-closed
  tests in `tests/test_auto.py`. Existing server tests send a signed test JWT.
- **Checks run** (remote checkout, system Python 3.13 with FastAPI/pytest):
  `POSITRONIC_BGE_URL=off python3 -m pytest -q` → **304 passed, 4 skipped**.
  Ruff on the new files (`positronic_ai/server/auth.py`,
  `tests/test_server_auth.py`, modified `tests/test_*.py`) is clean; the repo
  has 35 pre-existing findings elsewhere and 2 pre-existing findings in
  `app.py` (not a CI gate).
- Still open and outside WO-2.6: `PEEP-003` typed error envelope,
  `PEEP-007` RRF tiebreak, `PEEP-014` data-plane parity, `OPEN-PEEP-010` HTTP
  body/k/fan-out caps, and the other OPEN items; `pai-core` tests remain local
  only.
