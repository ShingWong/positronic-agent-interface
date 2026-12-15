# PEEP + pai-core — invariant spec

> Status: specified (not hardened; see §10)
> Owner: PEEP owner-agent · Version: 0.1.1 · License: AGPL-3.0-or-later OR LicenseRef-Commercial
> Depends on: `memeng` (positronic-engram) pinned at `54363da` (v0.3.1 + superseded-retrieval fix); SQLite/Turso storage · Consumers: email plugin, opencode/claude plugins, management, mobile/web clients, sure-mail
> Brain: `positronic-agent-interface` (`positronic_* --dir <agent-interface checkout>`)

> **Evidence rule for this document.** `hardened` is used nowhere. `tested`
> means an executable test in this repo exercises the claim and passed in this
> session or is run by CI (`.github/workflows/ci.yml`). `implemented` means the
> code enforces it but no direct test pins it. `specified` means the contract is
> stated here and/or in `api-spec.md` but is **not** fully enforced. A
> `(NOT enforced)` marker is deliberate, not an oversight.

---

## 1. Purpose

PEEP (Positronic Engram Exchange Protocol) is the seam between an agent or mail
host and a polytemporal memory brain. `positronic_ai` is the Python reference
server (verbs, CLI, FastAPI transport); `pai-core` is the portable TypeScript
core that ships the same decisions into Gecko/WebView2 hosts. This spec fixes
the wire contract, time/identity semantics, dedupe, federation, parity,
storage-engine facts, auth/isolation, retention/archive, bounds, versioning and
licensing tightly enough that a second implementation can be judged compliant
without reading the reference implementation's intent.

The scope is the **contract**, not the ranking quality of the engine. Retrieval
quality is `memeng`'s; PEEP only guarantees that what is stored, identified,
fused and returned is well-defined.

## 2. Non-goals

- **Not a memory engine.** PEEP must never own novelty, decay, consolidation
  policy or embedding math. Those stay in `memeng`/the host engine.
- **Not a ranking-quality promise.** RRF order is deterministic given inputs;
  relevance is not a PEEP invariant.
- **Not an MCP server.** There is no MCP transport anywhere (AGENTS.md).
- **Not a multi-tenant identity provider.** PEEP may *consume* an authenticated
  tenant identity (the verified JWT subject and optional `brains` claim); it
  does not mint tokens or manage users.
- **Not a mail-content log.** Bodies and attachments may be stored and
  archived; they must never be written to application logs.
- **Not a legal-hold workflow engine.** Object Lock retention is a storage
  primitive; a case-management "hold" is out of scope except as a reference.
- **Not a replacement for `sure-store`.** See §3 note: this checkout has no
  `sure-store`; the engine contract observed here is `memeng`.

## 3. Owned state / forbidden state

| State | Owner | Notes |
|---|---|---|
| `.positronic/config.json` (profiles, embed, engram_tag, counters, dedup, capture_user) | `positronic_ai` (`config.py`) | single source; validated on every load/save |
| `.positronic/brains/{name}/memory.db` | `memeng` schema, PAI path | PAI opens/closes; never forks the schema |
| `meta.brain_uuid` | PAI writes at init/adopt | stable brain identity; name is only a label |
| episode/tau/episode_id | `memeng` engine (`new_event`) | PAI returns, never invents |
| `episode` table in `pai-core` (sqlite-wasm/Turso) | `pai-core` (`engine-*.ts`) | a **subset mirror**, not the server schema |
| `_meta.brain_uuid` in `pai-core` | `pai-core` (`store.ts`) | same identity contract, different table name |
| S3 archive objects / Object Lock | `positronic_ai/archive.py` | envelope + raw attachments |
| tenant identity / authorization decision | PEEP HTTP transport (`server/auth.py`, `app.py`) | verified HS256 JWT claims: `sub`, `exp`, optional `brains`; tokens are minted by the caller's IdP (PEEP-016) |
| `sure-store` engine contract | **absent from this checkout** | do not write facts as if present |

> **Naming discrepancy (must be resolved, not papered over).** The handover
> brief says “`sure-store` owns the engine contract; `pai-core` owns the brain
> schema.” A repo-wide search finds **no** `sure-store` reference. The actual
> dependency is `memeng @ git+…/positronic-engram.git@54363da` (v0.3.1 +
> the superseded-retrieval fix), imported as `memeng.engine` /
> `memeng.store` / `memeng.models`. This spec therefore records `memeng` as
> the engine of record and files
> `OPEN-PEEP-001`. Any “sure-store fact” in a downstream doc is unverified
> until that link is established.

Forbidden state:

- PEEP must never write an episode into a brain other than the one addressed by
  the request (federation is read-only).
- `pai-core` must never claim to be the server schema; it is a query-time
  mirror and may lag.
- `positronic_ai` must never run a write statement supplied through
  `query --sql` (PEEP-022).
- No component may log `body_text`, `subject`, `sender`, attachment text, or
  `remote_key`.

## 4. Public contracts

### 4.1 Verbs

The CLI verb set is fixed by `positronic_ai/cli.py:OPS` (19 verbs):
`init, info, stats, config, brain-test, llm-stat, llm-setup, update, delete,
query, prune, consolidate, ingest, ingest-log, recall, ask, tag, wake, doctor`.
Every verb is `run(...) -> dict`, JSON-serializable, and is the plugin/tool
contract (`api-spec.md`).

The HTTP transport (`positronic_ai/server/app.py`) exposes:
`GET /health, /info, /stats, /vitals`; `POST /ingest, /tag, /attach-text,
/recall, /query, /ask, /brain-test`. It is a thin wrapper: each route delegates
to the matching `ops.<verb>.run`.

`pai-core` exports pure functions and a `LocalBrain`: `planIngest`,
`applyVision`, `normalizeMessageId`, `scoreThreat`, `detectTable`,
`chunkMarkdown`, the skill/tool defs, `LocalBrain`, the `BrainEngine` port and
the sqlite-wasm/Turso engines (`pai-core/src/index.ts`).

### 4.2 Error taxonomy and fail-closed rule

| Surface | Unknown verb/route | Malformed field | Isolation refusal | Rule |
|---|---|---|---|---|
| CLI | usage to stderr, exit 1 (`cli.py:260-262`) | `ValueError` → `{verb}: {error}`, exit 1 (`cli.py:266-268`) | n/a | fail closed |
| HTTP | FastAPI 404 | Pydantic 422 (default envelope) | HTTP **200** with `{error:"mail brain misconfigured", …}` (`app.py:105-110`) | fail closed, but **not one typed envelope** |
| `pai-core` | throws (`Error`) | capability/guard returns refusal string | n/a | fail closed |

The contract **requires** a single machine-readable failure shape
(`{ok:false, code, message}` or an HTTP 4xx with a stable `code`). The repo
does **not** have one today: CLI uses free-form strings and HTTP mixes 404/422
with 200+`error`. This is PEEP-003, status `specified (NOT enforced)`.

### 4.3 Versioning

- `ENGRAM_TAG = "v0.3.1"` (`config.py:31`) is the stamped brain tag;
  `pyproject.toml` pins `memeng @ …@54363da` (v0.3.1 + retrieval fix).
- `positronic_ai.__version__ = "0.1.0"`; `pai-core` package `0.1.1`;
  FastAPI `version="0.1.0"`.
- `info` returns `{version, engram_tag, brains, tiers}`; `update --check`
  reports `engramTagDiff`.
- There is **no** wire API version field or `Accept`/`API-Version` negotiation.
- PEEP “Level 1” exists only in the docstring of
  `tests/test_peep_conformance.py`; there is no RFC file, version, or changelog
  in the repo. This is `OPEN-PEEP-002`.

## 5. Invariants

| ID | Statement | Type | Enforcement | Evidence | Status |
|---|---|---|---|---|---|
| `PEEP-001` | The verb set and route table are stable; adding a verb is additive; removing/renaming one is a breaking change requiring a PEEP version bump. | compat | `cli.py:OPS`, `app.py` route table | `api-spec.md`, `tests/test_cli.py` | specified |
| `PEEP-002` | An unknown CLI verb exits non-zero and prints usage; it never dispatches a fallback verb. | safety | `cli.py:260-262` | `cli.py:260-262` (no direct test) | implemented |
| `PEEP-003` | A malformed/unknown request fails closed with one stable, typed error envelope; no partial write and no silent default. | safety | CLI: exception boundary; HTTP: FastAPI 404/422; isolation: 200+`error` | `app.py:105-110`, `cli.py:266-268` | specified (NOT enforced) |
| `PEEP-004` | Every successful verb result is JSON-serializable and contains no Python exception object, DB handle, or secret. | safety | `json.dumps(..., default=str)` (`cli.py:245-251`); FastAPI serialization | `tests/test_peep_conformance.py` (hits), `tests/test_cli.py` | tested |
| `PEEP-005` | `tau` is strictly monotonic per brain for every accepted write; a rejected/duplicate write does not advance it. | correctness | `memeng.new_event` (server); `LocalBrain.nextTau` +0.1 (`store.ts:146-149`) | `pai-core/tests/store-conformance.test.ts:165-178` (durable engine); `test_peep_conformance.py` (presence) | tested (core) / implemented (server) |
| `PEEP-006` | `episode_id` is unique within a brain and stable for the lifetime of the episode; re-reading never re-mints it. | correctness | `memeng` id; `crypto.randomUUID` (`store.ts:72-80`) | `store-conformance.test.ts:111-128`; `test_ingest_kind_dedup.py` | tested |
| `PEEP-007` | For a fixed ordered brain list and a fixed per-brain hit order, fusion output is byte-deterministic; ties have an explicit, documented tiebreak. | correctness | sort by `-rrf_score` (`recall.py:128`) | `test_recall.py:100-110` (sorted scores) | specified (tiebreak undocumented) |
| `PEEP-008` | A normalized non-empty `message_id` is a hard, brain-wide dedupe gate: it is checked for **every** `kind`, before any write, regardless of intervening events. | safety | `ingest.py:35-54,89-94`; `store.ts:163-167` | `tests/test_ingest_kind_dedup.py` (pass); `store-conformance.test.ts` | tested |
| `PEEP-009` | Body dedupe is scoped: only `kind='message'`, only when dedupe is enabled, only when no `message_id` is present, and only against the most recent episode of the same `role`. It never dedupes across roles or kinds. | safety | `ingest.py:96-106` | `test_auto.py:59-79,154-163` (pass) | tested |
| `PEEP-010` | A skipped (duplicate/hard-gate/live=false) write does not advance `counters.since_consolidate`/`since_prune` and does not trigger auto-consolidate/prune. | correctness | early return before `_advance_counters` (`ingest.py:89-106,174-175`) | `test_auto.py` (accepted writes); code order | implemented |
| `PEEP-011` | Every federated recall hit carries the source brain name (`brain`), and two brains returning the same `episode_id` merge into one hit with summed RRF. | safety | `recall.py:112-122` | `test_recall.py:100-110` (pass) | tested |
| `PEEP-012` | RRF is `Σ_b 1/(60 + rank_b)` with 0-based rank; results are sorted descending; the top-k cut is applied only after fusion. | correctness | `recall.py:112-129` | `test_recall.py:109-110`; `test_peep_conformance.py` | tested |
| `PEEP-013` | Federation/`recall`/`ask` never write episode content to a brain other than the one being read; a failing brain is skipped, never written. | safety | read-only `activate`/`SELECT`; skip on exception (`recall.py:109-111`, `ask.py:62-64`) | `tests/test_isolation.py` (cross-brain read) | implemented (DDL caveat, §7) |
| `PEEP-014` | `pai-core` and the server return the same shape for shared operations, or the divergence is enumerated in §5.1. | compat | parity tests on pure fns; **no** data-shape parity test | `pai-core/tests/parity.test.ts` | specified (divergences exist) |
| `PEEP-015` | The storage schema has one source per engine; dialect differences are explicit, not hidden. | compat | `engine-sqlite.ts:31-59`, `engine-turso.ts:51-85`; server schema in `memeng` | `store-conformance.test.ts` | specified (DDL duplicated) |
| `PEEP-016` | Every read/write is authenticated and authorized before touching a brain; an unauthenticated caller cannot read or write. | security | Bearer HS256 JWT dependency on every route except `/health`; optional `brains` claim scoping; loopback bind default; explicit CORS allowlist, `allow_credentials=false` | `positronic_ai/server/auth.py`, `app.py`; `tests/test_server_auth.py` | tested (CI) |
| `PEEP-017` | A pinned mail server serves exactly one brain; a client-supplied brain is ignored; a set-but-unusable pin refuses rather than fanning out. | security | `app.py:91-131,328-392` | `tests/test_isolation.py` (CI) | tested (CI target) |
| `PEEP-018` | `remote_key` and S3 credentials never appear in a verb response or an application log. | security | `ops/config.py:33-45`; env-only S3 creds | `ops/config.py`; grep: no content logging | implemented |
| `PEEP-019` | Retention is an explicit per-brain profile (`balanced|archival|long_term|short_term`), validated on load/save; `archival` requires `confirm`; `live=false` disables message ingest and prune. | safety | `config.py:29,65-111`; `ops/config.py:70-74`; `ingest.py:82-83` | `test_config.py`, `test_auto.py`, `test_prune.py` | tested |
| `PEEP-020` | `archived:true` is returned only when the envelope **and every attachment** have an unexpired Object Lock, verified by `head_object`; a missing/expired lock yields `archived:false` with a reason. | safety | `archive.py:120-140,195-211` | `tests/test_archive.py:73-124` (pass in CI) | tested (CI) |
| `PEEP-021` | Archive keys are bounded, path-safe segments; re-archiving the same mail is idempotent; archive references never place mail body text in logs. | privacy | `archive.py:57-82,143-211`; no content logging | `test_archive.py:129-170`; grep | tested (CI) |
| `PEEP-022` | `query --sql` accepts exactly one read-only statement (`SELECT`/`WITH…SELECT`/`EXPLAIN`/`PRAGMA`); anything else is refused before execution. | safety | `query.py:62-83,230-239` | `test_query.py` | tested |
| `PEEP-023` | Uploads are bounded: ≤3 attachments, ≤8 MiB decoded each, ≤12 MiB encoded each, ≤50 000 chars extracted text total, filename ≤120 chars. | safety | `app.py:49-66,236-297`; `archive.py:53-54` | `test_server_ingest.py` (CI) | tested (CI) |
| `PEEP-024` | `engram_tag` is pinned and reported; a brain's embed profile is stamped in `meta` and a silent model/dim change is refused. | compat | `config.py:31`; `engine.py:91-160` | `test_config.py`, `test_embed_profiles.py` | tested |
| `PEEP-025` | The software is dual-licensed AGPL-3.0-or-later **or** a commercial waiver; every contribution requires the CLA. | licensing | `LICENSE`, `pyproject.toml:9`, `package.json:5`, file headers; `CLA.md` | files | implemented |
| `PEEP-026` | `capture_user=false` (the default) prevents user-role messages from being stored. | privacy | `ops/ingest.run` refuses `role="user"` before opening the engine when `capture_user` is false (no write, no counter advance) | `positronic_ai/ops/ingest.py`; `tests/test_auto.py::test_capture_user_false_gates_user_role_ingest` | tested (CI) |
| `PAI-001` | `planIngest` is pure: it decides (dedupe shape, conversion, table routing, threat, features) and writes nothing; hosts execute the plan. | safety | `ingest.ts:87-153` | `pai-core/tests/ingest.test.ts` | implemented (tests not in CI) |
| `PAI-002` | `normalizeMessageId` is byte-identical to the server's `normalize_message_id` (trim; strip one outer `<>`; empty for falsy). | compat | `messageId.ts:29-36`; `ingest.py:35-42` | `parity.test.ts:94-101` | tested (local; not CI) |
| `PAI-003` | `LocalBrain.ingest` checks the `message_id` index before insert and returns the original `episode_id` on duplicate. | safety | `store.ts:163-167` | `store.test.ts:92-113`, `store-conformance.test.ts:111-128` | tested (local; not CI) |
| `PAI-004` | `LocalBrain` tau is monotonic from `MAX(tau)` on open; `brain_uuid` is stable across reopen on a durable engine. | correctness | `store.ts:102-119,146-149` | `store-conformance.test.ts:165-178` | tested (local; not CI) |
| `PAI-005` | Every shipped engine passes the same conformance behaviours (open, dedupe, recall columns, threat, reopen). | compat | `BrainEngine` port; sqlite-wasm + Turso | `store-conformance.test.ts` | tested (local; Turso skipped if absent) |
| `PAI-006` | `LocalBrain.recall` returns `{episode_id, subject, snippet, message_id, sender, threat_tag, tau, wall, rrf_score}` with sanitized FTS input. | compat | `store.ts:201-218` | `store.test.ts` | implemented |
| `PAI-007` | The SQL tool accepts only a single `SELECT`; multi-statement and non-SELECT input is refused. | safety | `skill.ts:266-270` | `pai-core/tests/skill.test.ts:57-73` | tested (local; not CI) |
| `PAI-008` | Core bounds hold: k≤200, ≤30 formatted episodes, ≤4 full bodies, attachments ≤3, chunk ≤7000 chars (2× hard cut), compose recipients ≤50. | safety | `skill.ts:258`, `ingest.ts:112`, `chunk.ts:35-77`, `compose.ts:290-296` | `pai-core` tests (partial) | implemented |
| `PAI-009` | `pai-core` core has no runtime network calls and only the sqlite-wasm runtime dep; Turso is an optional peer. | safety | `package.json:36-46` | `package.json` | implemented |
| `PAI-010` | Every `pai-core` source file carries the dual-license header; the package declares the same SPDX expression. | licensing | file headers; `package.json:5` | files | implemented |

### 5.1 Local/remote parity — explicit divergence list

Shared **decision** functions are parity-tested on vectors: `chunkMarkdown`,
`scoreThreat`, `detectTable`, `normalizeMessageId`
(`pai-core/tests/parity.test.ts`). That is the whole of the automated parity.
There is **no** test that compares an ingest or recall *result shape* between
`pai-core` and the server. The following divergences are intentional today and
must be treated as the contract until a parity suite pins them.

| # | Operation | Server (`positronic_ai`) | `pai-core` | Consequence |
|---|---|---|---|---|
| D1 | Ingest return | `{tau, encoded, episode_id, embedded, embed_reason?, vision_used, brain, body_chars, body_convert, archive?, threat?}` | `{episode_id, tau, duplicate, threat}` | a host cannot use one parser for both |
| D2 | Duplicate return | `{duplicate:true, skipped:true, tau:null, episode_id, by:"message_id"}` | `{episode_id, tau:0, duplicate:true, threat:"clean"}` | `skipped`/`by` absent; `tau` 0 vs null |
| D3 | Recall hit | `{brain, episode_id, tau, snippet, rrf_score, kind, salience, fallback, message_id, sender, threat_tag, threat_reasons, wall, subject}` | `{episode_id, subject, snippet, message_id, sender, threat_tag, tau, wall, rrf_score}` | core lacks `brain`/`kind`/`salience`/`fallback`/`total`/`object` |
| D4 | Recall fusion | cross-brain RRF; `total`; `object` digest | single brain; rank-derived `1/(60+i+1)`; no `total`, no `object` | core is not federated |
| D5 | Body dedupe | scoped body/role dedupe (PEEP-009) | **absent** | repeated bodies may store in core |
| D6 | Tau values | `memeng` surprise clock (`tau_per_surprise`) | fixed +0.1 per write | tau is not portable across implementations |
| D7 | Storage schema | full `memeng` schema (stream/level/embed/object/…) | `episode` subset + `_meta` | a core DB is not a server DB |
| D8 | Threat config | per-brain `threat` spec overrides | stock scorer only | custom categories do not port |
| D9 | HTML/attachments | pandoc/regex + server extractors; 3/8 MiB caps | host-injected capabilities; 3 attachments, no byte caps | conversion fidelity differs |
| D10 | `ask`/dossier | full τ-ordered dossier + digest | no `ask` implementation | core hosts must add it |
| D11 | Archive | S3 Object Lock + proof | none | core has no archive |

**Verdict:** parity is **partial and decision-level**, not data-plane. PEEP-014
is satisfied only because this divergence list is explicit. A future parity
suite should compare D1–D3 against a golden fixture.

### 5.2 Invariant detail — the load-bearing ones

```yaml
id: PEEP-008
statement: >
  A normalized, non-empty message_id is a hard gate over the whole brain. The
  normalization is trim + strip one outer pair of angle brackets. The gate is
  consulted for every event kind and before any expensive extraction, and a
  hit returns the original episode id with duplicate=true.
type: safety
enforcement:
  - positronic_ai/ops/ingest.py:35-54 (normalize_message_id, _dup_result)
  - positronic_ai/ops/ingest.py:89-94 (gate before write)
  - positronic_ai/ops/ingest.py:57-75 (find_duplicate cheap probe)
  - pai-core/src/store.ts:163-167 (indexed lookup)
evidence:
  - tests/test_ingest_kind_dedup.py::test_message_kind_dedupes_on_message_id
  - tests/test_ingest_kind_dedup.py::test_consolidation_kind_dedupes_on_message_id
  - pai-core/tests/store-conformance.test.ts::ingests, dedups by message-id, counts
status: tested
failure: duplicate verdict; no write, no counter advance; no error
```

```yaml
id: PEEP-012
statement: >
  Federated recall fuses per-brain hit lists with reciprocal-rank fusion:
  score(e) = sum over brains b of 1/(60 + rank_b(e)), rank 0-based. It sorts
  descending and truncates to k only after fusion. It must never sum raw
  scores from different engines or re-rank before fusion.
type: correctness
enforcement:
  - positronic_ai/ops/recall.py:112-129
evidence:
  - tests/test_recall.py::test_recall_shared_word_fuses_both_brains
  - tests/test_recall.py::test_recall_alpha_hits_kairos
status: tested
failure: a failing brain is skipped with a warning; the rest still fuse
```

```yaml
id: PEEP-013
statement: >
  A federated read must never write episode content into a brain it is not
  reading. recall/ask call only activate/SELECT; a brain that raises is
  skipped. Opening a store may run idempotent schema DDL, which is not an
  episode write, but is still a write to the file.
type: safety
enforcement:
  - positronic_ai/ops/recall.py:109-111,139-141
  - positronic_ai/ops/ask.py:62-64
evidence:
  - tests/test_isolation.py (cross-brain read isolation)
status: implemented
failure: skip + warning log; never a partial cross-brain write
```

```yaml
id: PEEP-016
statement: >
  No read or write may occur before the caller is authenticated and authorized
  for the requested brain. An unauthenticated caller must not be able to list,
  read, write, tag, or delete a brain. Every route except GET /health requires
  a Bearer HS256 JWT signed with POSITRONIC_JWT_SECRET (>=32 bytes) with an
  unexpired exp and non-empty sub. An optional brains claim restricts every
  route to those brains. The default bind is 127.0.0.1; CORS uses an explicit
  allowlist (wildcard rejected) with allow_credentials=false.
type: security
enforcement:
  - positronic_ai/server/auth.py (decode_jwt, claim_brains)
  - positronic_ai/server/app.py (require_auth dependency, _check_brain_allowed,
    _scoped_brains, _parse_cors_origins, SERVER_HOST default)
evidence:
  - tests/test_server_auth.py
status: tested
failure: 401 unauthorized / 403 forbidden / 503 auth-unavailable; no data
```

## 6. Bounds and concurrency

| Bound | Value | Source | Enforced? |
|---|---|---|---|
| HTTP attachments per mail | 3 | `app.py:49` | yes |
| HTTP attachment decoded | 8 MiB each | `app.py:50` | yes |
| HTTP attachment encoded | 12 MiB each | `app.py:51` | yes |
| HTTP extracted attachment text | 50 000 chars total | `app.py:52` | yes |
| Attachment filename | 120 chars, basename, controls/brackets stripped | `app.py:57-66` | yes |
| Archive attachment | 8 MiB each; 16 MiB total per mail | `archive.py:53-54` | yes |
| CLI `query --sql` | one statement; SELECT/WITH…SELECT/EXPLAIN/PRAGMA | `query.py:62-83` | yes |
| HTTP request body | **uncapped** | none | **no** |
| `recall` k (server) | **uncapped** (client integer; sliced after engine call) | `app.py:161`, `recall.py:129` | **no** |
| Federation fan-out | number of configured brains (unbounded) | `recall.py:64-72` | **no** explicit cap |
| Embed/vision/S3 timeout | library defaults; no explicit timeout | `recall.py:100-102`, `ingest.py:120`, `archive.py` | **no** explicit |
| Core recall k | 200 | `skill.ts:258` | yes |
| Core formatted episodes / full bodies | 30 / 4 | `skill.ts:214,233` | yes |
| Core chunk | 7000 chars default; hard cut at 2× | `chunk.ts:35,68` | yes |
| Core attachments | 3 | `ingest.ts:112` | yes |
| Core compose recipients | 50 | `compose.ts:293` | yes |
| Core search candidates | default 50, hard cap 500 | `compose.ts:184` (tool contract) | host-enforced |

Concurrency model:

- **Server:** one SQLite writer per brain at a time. `close_engine` exists
  because two open write transactions on one file deadlock
  (`engine.py:50-71`, AGENTS.md “Engine hygiene”). Read-only SELECTs
  autocommit.
- **Federation:** sequential per-brain loop; no parallel fan-out and therefore
  no cross-brain lock interleaving.
- **`pai-core`:** one writer; callers serialize writes through a single worker
  because OPFS is exclusive-lock (`store.ts:31-33`).
- **Reentrancy:** `ingest` closes its store before auto-consolidate/prune
  reopen it (`ingest.py:169-175`); this is a hard requirement, not a style
  preference.

## 7. Failure and degradation

| Dependency | Failure | Contract | Evidence |
|---|---|---|---|
| a federated brain | open/activate raises | log warning, skip brain; recall still returns the rest | `recall.py:109-111`, `ask.py:62-64` |
| embedder (bge) | down/timeout | lexical-only recall; `embed_reason` explains a missing document embed | `recall.py:100-102`, `ingest.py:165-168` |
| vision LLM | down/error | keep raw body; store `vision_error`; FTS still works | `ingest.py:117-133` |
| HTML converter | pandoc absent/raises | regex tag strip, `body_convert="regex-fallback"` | `app.py:227-235` |
| attachment extractor | one bad/oversized part | skip part; ingest continues; report only extracted names | `app.py:241-277`, `test_server_ingest.py` |
| S3 archive | down/unconfigured/unlocked | ingest succeeds; `archive:{archived:false,error|lock_proof}` | `app.py:296-308`, `archive.py` |
| isolation pin | set but unusable | refuse every read/disclosure with a stable error, HTTP 200 | `app.py:91-110`, `test_isolation.py` |
| missing brain db | absent | `FileNotFoundError`; `query` returns `{ok:false,error}`; federation skips | `engine.py:36-39`, `query.py:219-223` |
| malformed config | bad profile/embed/knob | `ValueError` on load; CLI exit 1 | `config.py:65-111` |
| duplicate message-id | hit | no write, no counter advance; duplicate verdict | `ingest.py:89-94` |

**No silent fallback may violate an invariant.** In particular: a failed
archive must not report `archived:true`; a skipped brain must not be replaced
by another brain's data; an unauthenticated caller is rejected with 401 and
never treated as a default tenant (PEEP-016).

## 8. Security, privacy, data classes, licensing

### Data classes

| Class | Where | Notes |
|---|---|---|
| Mail body / subject / sender / attachment text | `memory.db` `features_json`, FTS, embeddings; S3 envelope + attachments | sensitive personal/business data |
| Message-ID | `features_json.message_id`, S3 key segment | identifier, not secret |
| Brain UUID | `meta.brain_uuid` / `_meta.brain_uuid` | stable identifier |
| API/S3 credentials | env only (`POSITRONIC_S3_*`), `remote_key` in config | secret; masked in responses |
| Threat verdict/reasons | `features_json` | derived; may be sensitive |
| Audit/sightings | object/object_sighting tables | derived |

### Security posture (honest)

- **Authentication:** every route except `GET /health` requires a Bearer
  HS256 JWT (`POSITRONIC_JWT_SECRET`, >=32 bytes; optional issuer/audience
  checks). Missing/invalid tokens return 401; an unconfigured or short secret
  fails closed with 503 `auth-unavailable`. Default bind is `127.0.0.1:8080`.
- **Authorization:** a token's optional `brains` claim restricts every route
  to an explicit brain allowlist (single-brain routes require an allowed name;
  multi-brain reads default to the allowed set; disallowed names return 403).
  Brain isolation via `POSITRONIC_MAIL_BRAIN` is a second independent pin
  (PEEP-017). Tokens without a `brains` claim may address any brain served by
  the instance, so grant-scoped tokens are recommended for multi-brain hosts.
- **Tenant isolation:** when a pin is set and valid, only that brain is served;
  otherwise the optional per-token `brains` claim scopes callers. `/ingest`
  still auto-provisions a named brain when the token is permitted to use it.
- **CORS:** explicit `POSITRONIC_CORS_ORIGINS` allowlist (wildcards and
  malformed origins rejected) or the localhost/extension regex default;
  `allow_credentials=false`; methods limited to GET/POST/OPTIONS and headers
  to Authorization/Content-Type.
- **Secrets:** `remote_key` masked unless `--show-secrets`; S3 creds env-only;
  no content logging found.
- **SQL:** the only raw-SQL surface (`query --sql`) is read-only and single
  statement; `pai-core` repeats the guard for its tool.
- **Path traversal:** brain names are slugged (`sanitize_brain`, 40 chars);
  archive segments are slugged and digest-suffixed; attachment filenames are
  reduced to basenames.
- **`capture_user`:** defaults to `false` and is enforced by
  `ops/ingest.run`: `role="user"` ingest returns
  `{encoded:false, skipped:true, reason:"capture_user=false"}` before any
  write, dedupe insert, or counter advance. Set it to `true` to opt in.
- **Do not claim “hardened”.** Nothing here is penetration-tested.

### Licensing (explicit)

- Dual license: **AGPL-3.0-or-later OR LicenseRef-Commercial**
  (`LICENSE`, `pyproject.toml:9`, `pai-core/package.json:5`, every source
  header).
- The commercial waiver exists specifically to exempt multi-tenant/MSP use
  from AGPLv3 §13 network copyleft. A deployment that offers the service over
  a network and does not want §13 obligations needs the commercial waiver.
- **CLA required** (`CLA.md`): contributions assign copyright to Shing Wong,
  with an AGPL license back; submitting a PR/commit accepts the CLA. This is
  what preserves the dual-license option.
- Third-party components (`memeng`, `sqlite-wasm`, optional Turso, `boto3`,
  `fastapi`) need a third-party notices review before a commercial
  distribution; none is present in-repo (`OPEN-PEEP-006`).

## 9. Compatibility and migration

- **Engine pin:** `memeng` at commit `54363da` (v0.3.1 + the superseded-
  retrieval fix). Bumping it is a deliberate, reviewed change; `update
  --check` surfaces `engramTagDiff`.
- **Distributions:** `positronic_ai 0.1.0`, `pai-core 0.1.1`. They version
  independently; there is no shared wire version, so a consumer must pin both.
- **Brain identity:** `meta.brain_uuid` is minted at init/adopt and preserved
  across reopen. `adopt_brain` copies (never moves) a source DB, verifies the
  `episode` table, runs migrations on open, and mints a UUID if absent.
- **Schema:** `memeng.init_database` migrates on open (engine-owned). The repo
  has no explicit migration/rollback runbook; `brain_version`/`schema_version`
  are described in README but written by the engine, not by PAI
  (`OPEN-PEEP-003`).
- **Embedding:** the profile is stamped in `meta.embed_profile`; a silent
  model or dimension change raises before any write (`engine.py:91-160`).
- **`pai-core`:** sqlite-wasm and Turso schemas are independent DDL; there is
  no migration between them. A host chooses one at open time
  (`OPEN-PEEP-004`).
- **Deprecation window:** none defined. Additive verbs are safe; renames are
  breaking. PEEP has no version field to negotiate (`OPEN-PEEP-002`).

## 10. Test plan

| Layer | Target | Required for `hardened` |
|---|---|---|
| Unit — wire/errors | `tests/test_cli.py`, `tests/test_query.py` | yes |
| Unit — dedupe | `tests/test_ingest_kind_dedup.py`, `tests/test_auto.py` | yes |
| Unit — tau/id | `tests/test_peep_conformance.py`, `pai-core/tests/store-conformance.test.ts` | yes |
| Unit — federation | `tests/test_recall.py` | yes |
| Integration — isolation | `tests/test_isolation.py` (FastAPI) | yes |
| Adversarial — HTTP authn/authz, JWT, CORS | `tests/test_server_auth.py` | yes |
| Privacy — capture_user gate | `tests/test_auto.py` | yes |
| Integration — HTTP ingest/archive | `tests/test_server_ingest.py`, `tests/test_archive.py` | yes |
| Unit — core parity | `pai-core/tests/parity.test.ts` | yes |
| Conformance — data-shape parity | **missing** (D1–D3) | yes |
| Property/fuzz — message-id, RRF ties, SQL guard | **missing** | yes |
| Adversarial — SSRF, unbounded body/k | **missing** | yes |
| Performance — fan-out, 38k-mail recall | manual runbook only | recommended |

What actually ran in this session:

- `pytest tests/test_peep_conformance.py tests/test_recall.py
  tests/test_recall_superseded.py tests/test_ingest.py
  tests/test_ingest_kind_dedup.py tests/test_objects.py` → **25 passed**.
- `pytest tests/test_auto.py` → **12 passed**.
- `pytest tests/test_archive.py tests/test_ingest_kind_dedup.py` → **22 passed,
  1 failed**; the failure is `ModuleNotFoundError: boto3` (the `test` extra is
  not installed here), not a behaviour failure. CI installs `.[test]`.
- `npm ci && npm test` in `pai-core` → **42 passed, 1 skipped** (the skipped
  case is the sqlite-wasm durable-reopen test; Turso was installed and its
  conformance case ran). This is the first real run behind the `PAI-*` claims.
- **Not run:** FastAPI-dependent tests at spec time (`fastapi` absent then — they
  run in CI). **`pai-core` tests are still not wired into CI** (`ci.yml` runs
  pytest only), so no `PAI-*` claim is CI-backed even though it is now locally
  green.
- **2026-12-15 (WO-2.6):** `POSITRONIC_BGE_URL=off python3 -m pytest -q` →
  **304 passed, 4 skipped** (3 live-BGE tests plus the existing sqlite-wasm
  skip); new auth/CORS tests are ruff-clean (repo has pre-existing ruff
  findings and ruff is not a CI gate). Includes `tests/test_server_auth.py`
  and the `capture_user` gate regressions.

Required for `hardened`: every row above green in CI, plus the missing
data-shape parity, fuzz and adversarial suites. Until then the highest status
in this document is `tested`.

## 11. OPEN items

| ID | Question | Owner | Due |
|---|---|---|---|
| `OPEN-PEEP-001` | Is `sure-store` a rename/successor of `memeng`, or a different engine? Resolve before quoting “sure-store facts”. | architecture | before next spec revision |
| `OPEN-PEEP-002` | Where is the PEEP RFC, and what is its version? “Level 1” appears only in a test docstring. Add a versioned wire doc + `api_version`. | PEEP owner | next revision |
| `OPEN-PEEP-003` | Publish the schema `brain_version`/`schema_version` migration and rollback runbook (currently engine-internal). | engine owner | before 1.0 |
| `OPEN-PEEP-004` | Define a migration path between `pai-core` sqlite-wasm and Turso stores (or state “no migration, re-ingest”). | pai-core owner | before host GA |
| `OPEN-PEEP-005` | **Closed 2026-12-15** — Bearer HS256 JWT auth on every protected route, optional per-token `brains` scoping, loopback bind default, explicit CORS allowlist. | security | closed |
| `OPEN-PEEP-006` | Third-party notices / SBOM for `memeng`, `sqlite-wasm`, Turso, `boto3`, `fastapi`; confirm AGPL compatibility for commercial distribution. | licensing | before commercial ship |
| `OPEN-PEEP-007` | Should `archived:true` require `COMPLIANCE` (not merely any unexpired mode)? Today GOVERNANCE passes `_lock_proof`. | archive owner | before compliance claims |
| `OPEN-PEEP-008` | **Closed 2026-12-15** — `ops/ingest.run` now gates `role="user"` on `capture_user` and fails closed before any write. | ingest owner | closed |
| `OPEN-PEEP-009` | Add a data-shape parity suite for D1–D3 (ingest/duplicate/recall) against golden fixtures. | PEEP owner | next revision |
| `OPEN-PEEP-010` | Cap HTTP body size, `recall.k`, federation fan-out, and add explicit embed/vision/S3 timeouts. | server owner | next patch |
| `OPEN-PEEP-011` | Freeze the RRF tiebreak (e.g. `(-score, episode_id, brain)`) and test it. | recall owner | next revision |
| `OPEN-PEEP-012` | Decide whether federation may run idempotent DDL (open) or must open strictly read-only. | engine owner | next revision |

## 12. Change log

| Date | Change | Version |
|---|---|---|
| 2026-11-30 | Initial invariant spec from repo evidence; brain empty (0 recalls); no `sure-store` found; auth/parity/privacy gaps recorded. | 0.1.0 |
| 2026-12-01 | `OPEN-PEEP-013` closed. Root cause was the dependency pin, not the filter: `memeng@v0.3.1` predates the retrieval fix. Pinned to `54363da`; CI green at `147abab`; a clean venv with `POSITRONIC_BGE_URL=off` gives 252 passed, 3 skipped. | 0.1.1 |
| 2026-12-01 | Handover and engine-pin references refreshed for the real checkout; no invariant changed. | 0.1.1 |
| 2026-12-15 | WO-2.6: PEEP-016 enforced (Bearer HS256 JWT, optional `brains` claim scoping, loopback bind default, explicit CORS allowlist without credentials) and PEEP-026 enforced (`capture_user=false` gates user-role ingest). `tests/test_server_auth.py` + capture_user tests added; OPEN-PEEP-005/008 closed. | 0.1.2 |

