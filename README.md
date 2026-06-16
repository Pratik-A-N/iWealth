# iWealth

Wealth management platform for retail investors — mutual fund analysis with AI-generated, plain-language explanations.

Three real funds are loaded out of the box: **Mirae Asset Large Cap**, **Nippon India Growth** (Midcap), and **Parag Parikh Flexi Cap** — each compared against its own benchmark (Nifty 100 / Nifty Midcap 150 / Nifty 500 TRI) using real NAV and index history.

---

## Quick Start — under 5 minutes

**Prerequisite:** Docker + Docker Compose. Nothing else — no local Python, no local Node, no database setup.

```bash
cd iwealth
cp .env.example .env       # optional — see "API keys" below
docker-compose up --build
```

That's it. Open:
- **Frontend:** http://localhost:5173
- **API:** http://localhost:8000 (interactive docs at http://localhost:8000/docs)
- **Health check:** http://localhost:8000/health → `{"status":"ok"}`

### What happens automatically on `docker-compose up --build`

The `backend` container's [`entrypoint.sh`](backend/entrypoint.sh) runs four steps, in order, every time it boots — no separate "now go seed the database" step exists or is needed:

1. **Migrations** — Alembic creates all 9 tables.
2. **Seed** — [`seed.py`](backend/seed.py) inserts the 3 funds/3 benchmarks, then restores **real historical data** (NAV history 2013→present, NSE Bhavcopy stock prices, benchmark constituent weights, and official TRI benchmark returns) from a committed dump at [`backend/data/seed_historical.sql.gz`](backend/data/seed_historical.sql.gz) — a `pg_restore` of a fully-ingested database, included in this repo specifically so a reviewer never has to run the live ingestion pipelines (one of which depends on short-lived, browser-extracted cookies — see *Known Limitations*). If that dump file is ever missing, `seed.py` falls back to 3 months of clearly-marked synthetic mock data instead of failing.
3. **Compute** — `runner.py` computes 1Y/3Y/5Y returns, CAGR, and upside/downside capture ratios for all 3 funds against their real benchmark history, then runs the AI explanation workflow for each fund (see below).
4. **Serve** — `uvicorn` starts the API.

Postgres data is persisted in a named Docker volume (`pgdata`), so a restart (`docker-compose up`, no `--build`) is fast and doesn't re-restore anything.

### API keys (optional, affects only the AI narrative)

The **numbers are real either way** — returns, CAGR, and capture ratios are computed from the bundled real data regardless of whether any API key is set.

The **AI-generated storyboard** (the plain-language explanation) is the one part that needs a live LLM call. Without a key in `.env`, the system does not fail — it generates a clearly-labeled mock storyboard instead (see *Graceful Failure* below). To see the real AI output:

```bash
# in .env
XAI_API_KEY=xai-...          # used when LLM_PROVIDER=grok (default)
ANTHROPIC_API_KEY=sk-ant-... # used when LLM_PROVIDER=anthropic
LLM_PROVIDER=grok            # "grok" | "anthropic" | "openai"
```

You don't need to put a key in `.env` at all to evaluate this, though — the frontend has a **"Try with your own key"** panel on Screen 1 that calls a one-off, never-persisted `/explain` endpoint with a key typed directly into the browser, so a reviewer can see the real generation without editing any files.

---

## Verify it worked

```bash
curl localhost:8000/health
# {"status":"ok"}

curl localhost:8000/funds/mirae-large-cap/metrics
# real returns, capture ratios, and (if a key is set) an AI storyboard

python backend/scripts/verify_data.py
# row counts + date ranges for every table — should show nav_history spanning 2013 → present
```

---

## Stack

| Layer | Tech |
|---|---|
| Language | Python 3.11 |
| Database | PostgreSQL 15 |
| ORM | SQLAlchemy 2.0 + Alembic |
| API | FastAPI |
| AI orchestration | LangGraph (2-node pipeline) + Anthropic / xAI / OpenAI SDKs |
| Frontend | React + Vite + Tailwind + Recharts |
| Container | Docker + docker-compose |

See [`DESIGN_DOCUMENT.md`](DESIGN_DOCUMENT.md) for the full architecture, schema rationale, AI workflow design, and scalability analysis.

---

## The AI Workflow Fails Gracefully — It Never Silently Returns a Bad Explanation

Every explanation goes through `classify → reason (LLM) → generate (LLM) → quality check → retry-if-needed`, implemented in [`backend/app/ai/workflow.py`](backend/app/ai/workflow.py), [`graph.py`](backend/app/ai/graph.py), and [`quality.py`](backend/app/ai/quality.py). Three failure modes are each handled deliberately, not left to chance:

1. **No API key configured.** The pipeline never even attempts a network call — it returns a structurally valid, clearly-labeled mock storyboard (`[Mock] Set an LLM API key to see real explanations.`) immediately. The system boots and serves correct metrics regardless.

2. **The LLM output fails a quality check.** After generation, `check_quality()` runs five pure-Python checks with no LLM involved — wrong step count, a step missing its `numbers` field, a `numbers` field with no concrete `%`/`₹` figure, banned jargon (`alpha`, `beta`, `tracking error`, `information ratio`, `basis points`, `standard deviation`) leaking into investor-facing text, or a non-empty `bridge` on the final step. On failure, the system does **not** silently return the bad output — it **retries with a modified prompt**: a targeted instruction specific to *why* it failed (`RETRY_INSTRUCTIONS` in `quality.py` — e.g. "Rewrite using only plain language, do not use 'alpha'...") is appended, and the full two-call pipeline runs again. Up to 2 retries. Whatever the *last* attempt produced is what gets stored — even on a third consecutive failure, the system never blocks the API waiting for a perfect answer — but `retry_count` is persisted and surfaced to the frontend as `explanation_quality: "high" | "medium" | "low_confidence"`, so a low-confidence explanation is visibly flagged as such rather than presented with false authority.

3. **The LLM call itself errors** (bad key, network failure, timeout — every call has a 30s timeout). The error is caught, logged, and replaced with the same mock fallback as case 1 for the background/cron generation path — the boot sequence and the API never crash because a third-party provider is down. The one exception is the user-initiated, BYOK `/explain` endpoint, where the error *is* surfaced to the caller (as an HTTP 502) — because that call is interactive with the user's own key, so silently swallowing "your key didn't work" would hide useful information from exactly the person who can fix it.

---

## Cost Awareness

The pipeline makes **two** LLM calls per explanation (a reasoning pass, then a constrained generation pass — see [`DESIGN_DOCUMENT.md`](DESIGN_DOCUMENT.md#ai-workflow-design) for why), not one.

**At the reference model (Claude Sonnet 4.6 — $3/MTok input, $15/MTok output):**

| | Input tokens | Output tokens |
|---|---|---|
| Reasoning call | ~300 | ~120 |
| Generation call | ~1,300 | ~1,200 |
| **Total** | **~1,600** | **~1,320** |

≈ **$0.025 per explanation**, or **~$0.032** averaged with an assumed ~30% retry rate (a retry re-runs the *entire* pipeline, both calls, since the generation step's quality depends on the reasoning step's input).

**At 1,000 calls/day, uncached:** ≈ $32/day ≈ **~$960/month** — this is the number that justifies why explanations are cached. Each fund's explanation is generated once per day (when `metrics_cache.as_of_date` advances) and stored in `ai_explanations`; every page view after that is served from Postgres with zero LLM cost. With caching, **3 funds × 1 regeneration/day ≈ $0.10/day, regardless of how many users view them.** At 400 funds, the same caching strategy keeps daily generation cost to roughly 400 × $0.032 ≈ $13/day (~$390/month) — the lever that matters at that scale is generation *concurrency* (today's `run_all()` generates funds serially), not view traffic.

Note: the project's actual default provider is Grok-3-mini (`LLM_PROVIDER=grok` in `.env.example`), which is meaningfully cheaper per call than the Sonnet reference above — the figures here intentionally use the documented reference model from the original design brief so they're comparable across providers, not the cheapest available default.

---

## Built With AI Assistance

This project was built with **Claude Code** (Anthropic) throughout, and that involvement is substantial enough to disclose specifically rather than gesture at:

- **Implementation was AI-written, architecture was human-specified.** Every milestone (`prd/M0`–`M6_*.md`) was written and locked by the author *before* any code existed — fund selection, schema shape, classifier thresholds, prompt-chain design, and screen layouts are all human decisions recorded in those docs. Claude Code then implemented against each spec in a dedicated session per milestone, following the prompts in [`CLAUDE_CODE_PROMPTS.md`](CLAUDE_CODE_PROMPTS.md). Database models/migrations, the 3 ingestion pipelines, return/CAGR/capture-ratio formulas, FastAPI endpoints, the AI mapping/prompt/quality-check layer, and the React screens were all written by Claude Code, then reviewed and iterated by the author.
- **The AI workflow itself evolved past its original spec during the same Claude-Code-assisted process** — the single-LLM-call, 4-step chain originally specified in `M5_ai_workflow.md` was later restructured into the two-node LangGraph pipeline (separate reasoning and generation calls) described above, with multi-provider (Grok/Anthropic/OpenAI) support added on top.
- **Each milestone had a concrete verification gate** (a `curl` command, a pytest run, a row count) that had to pass before the next session began — AI-written code was checked against pass/fail criteria, not accepted on the basis of looking plausible.
- **This README and `DESIGN_DOCUMENT.md` were also drafted by Claude Code**, by reading the actual current implementation (not the original milestone docs, which had since fallen out of date in places — e.g. the AI workflow's real architecture diverged from what `M5_ai_workflow.md` describes) to keep the documentation accurate to what's actually running.
- The real-data `pg_dump` seed strategy (see *Quick Start*) was identified, implemented, and verified against a fully isolated, throwaway Postgres container — confirming a fresh clone restores the exact same row counts as the source — in this same Claude-Code-assisted session.

---

## Known Limitations

- **Real data ships as a static dump, not live ingestion.** The TRI benchmark pipeline depends on Akamai cookies extracted from a browser session that expire in hours, which makes it unsuitable for an automated reviewer setup. The committed `backend/data/seed_historical.sql.gz` sidesteps this — it's a snapshot (NAV history runs through mid-2026), not a live feed. Refreshing it requires re-running the ingestion pipelines manually with fresh cookies and re-exporting the dump.
- **Screens 2 (Comparison) and 3 (Portfolio) are static placeholders** with real-feeling classification logic (fee-verdict, weak-link detection) but a hardcoded 3-fund dataset, not the live `/metrics` endpoint. Only Screen 1 (Fund Analysis) is fully wired to the live API.
