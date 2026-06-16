# iWealth — M0: Master Index & Project Overview

> **This is the entry point.** Start here. Every other milestone doc links back to this.
> All decisions are locked — see individual milestone docs for implementation details.

---

## Project Overview

iWealth is a wealth management platform for retail investors. This system:
- Fetches real mutual fund NAV data and benchmark constituent data
- Computes meaningful performance metrics (returns, capture ratios, rolling returns)
- Generates plain-language AI explanations a retail investor can understand
- Presents analysis across 3 screens (fund analysis, comparison, portfolio)

**Reviewer command:** `docker-compose up --build` → everything live in under 5 minutes

---

## Fund Selection 🔒

| Fund | Category | Plan | Inception | Benchmark | AUM |
|---|---|---|---|---|---|
| Mirae Asset Large Cap Fund | Large Cap | Direct Growth | Apr 2008 | Nifty 100 TRI | ₹35,000+ Cr |
| Nippon India Growth Fund | Midcap | Direct Growth | Oct 1995 | Nifty Midcap 150 TRI | ₹39,000+ Cr |
| Parag Parikh Flexi Cap Fund | Flexi Cap | Direct Growth | May 2013 | Nifty 500 TRI | ₹1,40,000+ Cr |

**Justification:** Three different AMCs, three different market cap mandates, three analytically distinct profiles:
- Mirae Asset → drifting alpha signal post-2022 (tests weak outperformance edge case)
- Nippon India → high upside AND downside capture (tests asymmetric capture ratio)
- Parag Parikh → international allocation, low benchmark correlation (tests benchmark divergence)

---


---

## Tech Stack (locked)

| Layer | Choice | Reason |
|---|---|---|
| Language | Python 3.11 | Stable, broad financial library support |
| Database | PostgreSQL 15 (Docker) | Production-grade, time-series performance |
| ORM | SQLAlchemy 2.0 + Alembic | Engine-agnostic, auto migrations |
| API | FastAPI | Auto docs, Pydantic validation, async |
| Frontend | React + Vite + Tailwind + Recharts | Modern, lightweight |
| Container | Docker + docker-compose | Single command setup |
| AI | Claude Sonnet 4.6 via Anthropic API | ~$0.0066/call |

---

## Milestone Build Order (dependency chain)

```
M1 (DB + Infra) → M2 (Ingestion) → M3 (Metrics) → M4 (API) → M5 (AI) → M6 (Frontend)
                                                              ↗
                                                    M4 also feeds M6
```

| Doc | Title | Claude Code Task | Depends On |
|---|---|---|---|
| [M1](M1_database_infrastructure.md) | Database & Infrastructure | Tables, Docker, seed | None |
| [M2](M2_data_ingestion.md) | Data Ingestion | AMFI, MCWB, Bhavcopy | M1 |
| [M3](M3_metrics_computation.md) | Metrics Computation | Returns, capture ratios | M2 |
| [M4](M4_api_layer.md) | API Layer | FastAPI endpoints | M3 |
| [M5](M5_ai_workflow.md) | AI Workflow | Mappings, prompts, quality | M4 |
| [M6](M6_frontend.md) | Frontend | React screens | M4 |

---

## Global Constants (shared across all milestones)

```python
# app/core/constants.py
BHAVCOPY_FORMAT_CHANGE = date(2024, 7, 8)
AMFI_NAV_WINDOW_DAYS   = 90
AMFI_USER_AGENT        = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/95.0"

FUNDS = {
    "mirae_large_cap": {"scheme_code": "119598", "name": "Mirae Asset Large Cap Fund",
                        "slug": "mirae-large-cap", "inception_date": "2013-01-01"},
    "nippon_growth":   {"scheme_code": "118825", "name": "Nippon India Growth Fund",
                        "slug": "nippon-growth",   "inception_date": "2013-01-02"},
    "ppfas_flexi":     {"scheme_code": "122639", "name": "Parag Parikh Flexi Cap Fund",
                        "slug": "ppfas-flexi",     "inception_date": "2013-05-28"},
}
# NOTE: scheme_codes are placeholders — verify against live NAVAll.txt before first run

BENCHMARKS = {
    "nifty_100":        "Nifty 100 TRI",
    "nifty_midcap_150": "Nifty Midcap 150 TRI",
    "nifty_500":        "Nifty 500 TRI",
}
```

---

## Audit Log
- 25 cross-section checks performed — 18 clean, 7 fixed
- All schema fields verified against real AMFI/NSE payloads
- All metric formulas verified against SEBI regulations + Morningstar methodology
- Key tradeoff: history endpoint returns monthly not daily (document in design doc)
- Key deferral: DB-backed analogy mappings deferred — file-based for MVP

## Open Questions Log

| # | Question | Status |
|---|---|---|
| 1 | Store raw stock prices in own table or discard after computing monthly returns? | 🔒 Store in own table |
| 2 | Folder structure — how to organise src, data, tests, config, scripts | 🔒 Locked in 01.4 |
| 3 | Metrics: precompute or on-the-fly for historical ranges? | 🔒 Cache latest, compute historical on-the-fly |
| 4 | API framework: FastAPI vs Flask | 🔒 FastAPI |
| 5 | funds.is_active flag needed? | 🔒 Yes — BOOLEAN DEFAULT TRUE added |
| 6 | ingestion_log table needed for incremental refresh? | 🔒 Yes — added |

## Schema Audit Log

Audit performed against full assignment text. Results:
- ✅ All data source fields covered (AMFI, MCWB, Bhavcopy, NAVAll.txt)
- ✅ All 4 metric types covered (returns 1Y/3Y/5Y, rolling 12M, benchmark returns, capture ratios)
- ✅ All API endpoint data needs covered
- ✅ No over-engineering — every table maps to a direct requirement
- ⚠️  GAP RESOLVED: metrics_cache date range → hybrid approach (cache latest, compute historical on-the-fly)
- ⚠️  GAP RESOLVED: ingestion_log added for incremental refresh marker
- ⚠️  GAP RESOLVED: funds.is_active added for future-proofing
- ℹ️  KNOWN LIMITATION: benchmark_monthly_returns has no audit trail back to constituent prices — acceptable for MVP

---

## Milestone Docs
- [M1 — Database & Infrastructure](M1_database_infrastructure.md)
- [M2 — Data Ingestion](M2_data_ingestion.md)
- [M3 — Metrics Computation](M3_metrics_computation.md)
- [M4 — API Layer](M4_api_layer.md)
- [M5 — AI Workflow](M5_ai_workflow.md)
- [M6 — Frontend](M6_frontend.md)
