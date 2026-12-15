# Positronic-Agent-Interface — the frontal-lobe seam

### The polytemporal memory interface your agent actually calls

> **Strategic direction (2026-09-16):** PAI ships as a portable core —
> WASM + sqlite-wasm + OPFS, shared across Thunderbird (Gecko), Outlook
> (WebView2/Chromium), and Personabot. One core, many hosts; each product
> is UI + adapter only. The Python server stays for power users
> (embeddings, vision, multi-device) with the same API shape. Full pivot
> doc: `legacy-plugin-repo/product/PIVOT-WASM.md`.

[![License: AGPL-3.0-or-later OR LicenseRef-Commercial](https://img.shields.io/badge/License-AGPL--3.0--or--later%20OR%20LicenseRef--Commercial-blue.svg)](LICENSE)
[![SQLite Powered](https://img.shields.io/badge/Storage-SQLite-lightgrey)]()
[![Python](https://img.shields.io/badge/Python-3.10%2B-blue)]()
[![Recall](https://img.shields.io/badge/Recall-digest%20%2B%20dossier-brightgreen)]()

`positronic-agent-interface` (PAI) is the seam between an agent and
[`positronic-engram`](https://github.com/ShingWong/positronic-engram) — the thin Python layer both
[opencode](https://github.com/ShingWong/positronic-opencode-plugin) and Claude Code plugins call.
It owns `.positronic/config.json` + `.positronic/brains/{name}/memory.db`, exposes every memory
operation as a code API (`positronic_ai.*`) and a CLI verb (`positronic` / `python -m positronic_ai`),
and delegates all memory logic to `memeng`.

Not a memory engine, not a plugin. A **contract**: the plugins never touch `memeng` directly; every
verb is `run(...) -> dict`, JSON-serializable, ready for a tool call.

---

## Table of Contents

- [Why a separate interface?](#why-a-separate-interface)
- [The polytemporal contract — recall digest, ask depth](#the-polytemporal-contract--recall-digest-ask-depth)
- [Install](#install)
- [Quick start](#quick-start)
- [Verbs](#verbs)
- [Config keys](#config-keys)
- [Memory lifecycle: compaction-driven by default](#memory-lifecycle-compaction-driven-by-default)
- [Federated recall](#federated-recall)
- [Wire it into your agent (CLAUDE.md / AGENTS.md)](#wire-it-into-your-agent-claudemd--agentsmd)
- [Ecosystem](#ecosystem)
- [License](#license)

---

## Why a separate interface?

The memory engine decides what to keep and how to retrieve it. The agent decides what a memory
*means* in the current context. In between sits a thin, stable seam — PAI — so that:

- **The plugins stay thin.** opencode and Claude Code spawn `python -m positronic_ai <verb>` and
  return the JSON. All policy, config, and federation live here, not in each plugin.
- **One interface, two hosts.** opencode slashes (`/positronic:*`), agentic tools
  (`positronic.*`), and the CLI all dispatch to the same `run(...)` functions.
- **The frontal lobe is the agent.** PAI preserves polytemporal structure and hands it over; it
  never pre-judges which memory version answers the query — that's the agent's job.

---

## The polytemporal contract — recall digest, ask depth

The brain stores **polytemporal objects** — one canonical entity, a family of τ-ordered sightings
(messages *and* consolidations pointing at it). PAI preserves and presents that structure:

- `recall "<cue>"` → live RRF episode hits **plus** an `object` block when the cue fuzzy-matches an
  object. The block is a **digest**: `{sighting_count, tau_span, latest_consolidation, oldest_tau}` —
  enough to know depth exists without dumping the data.
- `recall "<cue>" --consolidation only|first` → a **distilled-memory view** when you want conclusions,
  not chatter: `only` returns just consolidation episodes (strict — may return fewer than `k`),
  `first` ranks consolidations ahead of live messages then fills. The consolidation channel is
  kind-scoped, so live chatter can't drown a matching consolidation. Default is full recall —
  needle-in-haystack retrieval is untouched.
- `ask "<object>"` → the **full τ-ordered dossier** — every sighting with its own `tau`/`wall`/`kind`.
  This is the dig-deeper verb: read the headline, then decide how far back to go. Use `ask` for
  *object history*; `--consolidation only` for *session-boundary summaries* — they answer different
  questions.
- **Retrieval normalization:** dossier/digest text falls back to
  `json_extract(features_json,'$.body_text')` when `subject_norm` is NULL (early episodes), and
  object resolution matches hyphen/underscore-normalized names — a spaced cue (`opencode plugin`)
  resolves a hyphenated entity (`positronic-opencode-plugin`).

```bash
positronic recall "prune_merge" --json                    # digest: 30 sightings, tau span, latest consolidation
positronic recall "prune_merge" --consolidation only      # distilled conclusions only
positronic ask "prune_merge" --json                       # full dossier, every sighting in τ order
```

The engine records the family; the agent reasons over it. Same move as opening older commits when
debugging which version caused a bug.

---

## Install

```bash
pip install "git+https://github.com/ShingWong/positronic-agent-interface.git"
```

This installs the `positronic` console script plus the `positronic_ai` package (`memeng` is pulled
in at `v0.3.1`, `positronic-logschema` at the pinned commit in `pyproject.toml`).

---

## Quick start

```bash
positronic init --brain demo           # creates .positronic/config.json + brain db
positronic ingest "first memory here"
positronic recall "first memory"       # federated recall across all brains
positronic stats                       # per-brain episode counts
```

---

## Verbs

| Verb | Purpose |
|------|---------|
| `init` | create `.positronic/config.json` + brains (`--brain NAME`, `--profile`, `--embed lexical\|local\|remote`, `--live/--no-live`, `--force`, `--from-db PATH` to adopt an existing store, `--auto-consolidate N`, `--auto-prune N`) |
| `info` | version, `ENGRAM_TAG`, brains, tiers |
| `stats` | per-brain episode counts (`--brain NAME`) |
| `config` | get/set config keys (`config KEY [VALUE]`, `--brain NAME`, `--value`, `--show-secrets`) |
| `brain-test` | smoke probe `new_event -> activate` on a brain (`--brain NAME`, `--k N`) |
| `llm-stat` | bge/llama tier health (bge probed at the project's `embed.local_url`) |
| `llm-setup` | tier guide (`--tier 1\|2\|3`) |
| `update` | deferred engine update (`--check`, `--status`, `--tail N`, `--pin TAG`) |
| `delete` | delete a brain (`--brain NAME`, `--force`) |
| `query` | query a brain: text, `--sql` (read-only), `--cue`, `--anchors`, `--objects`, `--sightings`, `--object kind:canonical` (substring-resolving identity dossier), `--range` (wall window, oldest first), `--describe` (store map for LLM-written SQL) (`--k N`, `--since/--until`, `--stream`) |
| `prune` | prune a brain's memory (`--brain NAME`, `--axis tau\|wall`, `--wall-now F`) |
| `consolidate` | consolidate episodes (`--arousal F`, `--brain NAME`) |
| `ingest` | ingest an event into a brain (`--arousal F`, `--brain NAME`, `--role`, `--dedup`; message metadata `sender`/`date`/`message_id` persisted, hard-deduped by message-id) |
| `ingest-log` | a log file into a brain under a validated schema (`--schema PATH --file PATH`, `--since/--until`, `--limit N`, `--dry-run`, `--skip-validate`) |
| `recall` | fused recall across federated brains (`--k N`, `--consolidation`, `--context N`) |
| `ask` | answer a question from brain memory |
| `tag` | tag an episode (`--episode-id ID | --message-id ID`, TAG one of: clean, spam, phishing, scam) |
| `wake` | trigger a consolidation marker + prune sweep |
| `doctor` | `{ lexical, bge, llama, engram }` tier check — bge at `embed.local_url` |

Every verb works as `positronic <verb>` or `python -m positronic_ai <verb>`, and returns
JSON-serializable dicts. Full signature + return contract: `api-spec.md`; design rationale:
`DESIGN.md`.

Browser/mail clients can talk REST instead of CLI: `python -m positronic_ai.server`
(FastAPI wrapper over the same verbs, default `127.0.0.1:8080`, bearer-JWT
authenticated except `/health`) — see the HTTP server section in `api-spec.md`.

---

## Config keys

`.positronic/config.json`:

- Per-brain (`brains.<name>`): `profile` (retention), `embed`
  (`lexical` \| `local` \| `remote`), `threshold`, `uuid` (stable brain
  identity, assigned at creation — the name stays as the label).
- Every brain db also stores `uuid` in its `meta` table plus
  `brain_version` (format version, starts at 1) beside the existing
  `schema_version`. Old brains gain them automatically on open.
- Top-level: `live` (bool), `local_url` (one URL or a failover list),
  `remote_url`, `remote_key`, `engram_tag`.
- Lifecycle: `auto.consolidate_every`, `auto.prune_every` (episode counts,
  `0` = disabled — the default), `counters.since_consolidate`,
  `counters.since_prune` (running tallies), `dedup` (bool, skip exact-repeat
  messages), `capture_user` (bool, ingest user-role messages — off by default
  for privacy).

---

## Memory lifecycle: compaction-driven by default

Forgetting and summarization are wired to the agent's **compaction event**,
not to a timer or a prompt counter. When an agent session compacts — opencode
fires `session.compacted`; Claude Code fires `PreCompact` — the plugin:

1. **prunes** the brain (τ-decay demote/expire per the retention profile), and
2. writes a **consolidation marker** (a `kind='consolidation'` episode).

That is the primary lifecycle. It costs nothing when nothing compacts, and it
fires exactly when old context is being summarized away — the natural moment
to forget and to write a summary.

**Why the counters are off by default.** The counter-based auto-triggers
(`auto.consolidate_every` / `auto.prune_every`) are an *opt-in fallback* for
sessions that never compact: long-running, low-churn context where no era
boundary ever fires. They advance on every non-duplicate message ingest and
run the same `consolidate` / `prune` operations at a fixed cadence. They are
**disabled by default** (`0`) because:

- a compaction-driven lifecycle already covers the common case, and
- a blind counter (e.g. every 300/1000 prompts) would fire regardless of
  whether the context actually reached an era boundary, writing redundant
  markers or pruning too eagerly on a quiet session.

To enable, either set them at init or via the config command:

```bash
positronic init --brain kairos --auto-consolidate 300 --auto-prune 1000
positronic config consolidate_every 300
positronic config prune_every 1000
```

`0` disables a trigger. `counters.since_consolidate` / `since_prune` track
messages since the last run and reset when a trigger fires (or when a
compaction-driven prune/consolidate runs via a hook).

**Dedup.** `dedup: true` makes `ingest` skip a message whose `body_text`
matches the most recent episode (string compare), returning
`{duplicate: true, skipped: true}` without writing or advancing counters.
Claude Code enables this per-call (`--dedup` on its `UserPromptSubmit` hook)
because a repeated prompt must not re-ingest itself; opencode leaves it off
since its `chat.message` capture records distinct turns.

---

## Federated recall

```bash
positronic recall "topic"
```

`recall` fuses hits across every configured brain and returns ranked memories.
Use `ask` for a natural-language answer over that memory.

---

## Wire it into your agent (CLAUDE.md / AGENTS.md)

The memory is only worth something if the agent actually reaches for it. The
single highest-leverage setup step is a **one-rule instruction in your
agent's config file**: *query the brain before you re-derive.* Retrieval is
single-digit milliseconds; re-reading a codebase from scratch is not. In our
own repo this rule is the difference between a 3ms recall that surfaces last
week's decisions and a full re-read of the same files.

**opencode** — add to your project's `AGENTS.md`:

    ## Dogfooding: recall before resuming (mandatory)

    Before resuming work in this repo — a new task, a follow-up edit, or an
    executing-plans session — run the brain first to ground in prior decisions:

        positronic recall "<topic>" --json     # or python -m positronic_ai recall ...

    Retrieval is fast (single-digit ms) and surfaces the session decisions live
    ingestion already captured, saving the re-read. This rule binds the main
    agent and every subagent: query/recall before you re-derive.

**Claude Code** — add the same rule to your project's `CLAUDE.md` (or rely on
the `memory` skill bundled with the claude-code plugin, which teaches the
model to run `recall`/`query`/`ask` when it needs prior context):

    ## Memory

    This project has a polytemporal memory brain (`.positronic/`). Before
    answering about prior work, decisions, or history, run
    `python -m positronic_ai recall "<topic>" --json` and use the results.
    Don't guess from scratch — recall is milliseconds.

Key points to convey:

- **Recall, don't re-read.** Ingestion is automatic (live hooks per session);
  retrieval is the cheap operation.
- **Bind every agent.** State the rule so it also applies to subagents —
  a main agent that recalls but whose subagents re-derive wastes the setup.
- **Plan docs too.** Long-running work should carry a recall step in its
  plan (e.g. "before Task 0, `positronic recall "<feature>"` to surface prior
  decisions"). The umbrella `AGENTS.md` in the positronic monorepo is a
  working example of all of the above.

---

## Ecosystem

- **[positronic-engram](https://github.com/ShingWong/positronic-engram)** — the polytemporal memory engine (`memeng`) this interface delegates to; pinned by `ENGRAM_TAG`.
- **[positronic-opencode-plugin](https://github.com/ShingWong/positronic-opencode-plugin)** — the opencode plugin; a thin adapter that spawns `python -m positronic_ai <verb>`.
- **[positronic-claude-code-plugin](https://github.com/ShingWong?tab=repositories)** — the Claude Code plugin; same adapter pattern with `PreCompact` lifecycle hooks.
- **[positronic-research](https://github.com/ShingWong?tab=repositories)** — the paper and benchmark harness behind the engine.
- **This interface** — `positronic_ai/` (`cli.py`, `config.py`, `engine.py`, `objects.py`, `ops/*.py`).

---

## Policy enforcement (differentiator)

Proven 10/10 on adversarial probes (threat, harassment, IP theft,
kickback, backdoor, fraud, credential exposure, scam-victim reply —
τ=5855). Positioning: mail vendors flag **inbound** phishing; we detect
the **employee reply** ("I clicked it, here's my username") — that signal
exists only inside the org mail store. No vendor can cover it.

Notifications are reference-only (subject + one-line explanation + archive
link, never the body — resending would loop the flag). Delivery is
severity-tiered: immediate alert for high priority (violence, IP theft,
backdoor, credential exposure), daily digest for low. Per-category
priority + contact routing is customer-configurable at the org level.

The plugins never touch `memeng` directly — they route into this interface. That keeps the engine
portable and the plugin surface honest.

---

## License

AGPL-3.0-or-later OR LicenseRef-Commercial — see `LICENSE`.