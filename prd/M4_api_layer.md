# iWealth — M4: API Layer

> **Single source of truth:** All decisions are locked. Do not change without updating the master index.
> See cross-references at bottom of this document for related specs.

## Scope
Build all FastAPI endpoints, Pydantic schemas, and error handling.
On completion: all 4 endpoints return correct data, auto-docs at /docs.

## Depends On
- [M1 — Database & Infrastructure](M1_database_infrastructure.md) — models and session
- [M3 — Metrics Computation](M3_metrics_computation.md) — metrics_cache must be populated

## Response Shape Contract
All response shapes are verified against locked schema. Do not modify field names without
updating both the schema (M1) and the frontend (M6).

---

## Section 05 — API Layer 🔒

### 05.1 Framework Choice 🔒
- **FastAPI** — auto docs at /docs, Pydantic validation, async-native, same ecosystem as pydantic_settings
- Reviewer opens localhost:8000/docs → interactive endpoint testing, no Postman needed
- Async endpoints support concurrent HTTP calls during ingestion (minutes not hours)

### 05.2 Endpoint: GET /funds 🔒

**Response shape:**
```json
{
  "funds": [
    {
      "slug": "mirae-large-cap",
      "scheme_code": "119598",
      "scheme_name": "Mirae Asset Large Cap Fund Direct Growth",
      "amc_name": "Mirae Asset",
      "category": "Large Cap",
      "benchmark": "Nifty 100 TRI",
      "inception_date": "2013-01-01",
      "is_active": true
    }
  ]
}
```
Query: SELECT f.*, b.index_name as benchmark FROM funds f JOIN benchmarks b ON f.benchmark_id = b.id WHERE f.is_active = true

### 05.3 Endpoint: GET /funds/{slug}/metrics 🔒

Supports both slug ("mirae-large-cap") and scheme_code ("119598") — slug tried first.

**Response shape (all fields verified against locked schema):**
```json
{
  "fund": {
    "slug": "mirae-large-cap",
    "scheme_name": "Mirae Asset Large Cap Fund Direct Growth",
    "benchmark": "Nifty 100 TRI"
  },
  "as_of_date": "2026-06-13",
  "returns": {
    "fund_1y": 0.0577,
    "fund_3y": 0.1373,
    "fund_5y": 0.1263,
    "benchmark_1y": 0.0412,
    "benchmark_3y": 0.1201,
    "benchmark_5y": 0.1089,
    "insufficient_history": false
  },
  "capture_ratios": {
    "upside": 1.187,
    "downside": 0.857,
    "months_skipped": 0
  },
  "rolling_returns": [
    {"month": "2015-01-01", "fund": 0.142, "benchmark": 0.118},
    {"month": "2015-02-01", "fund": 0.156, "benchmark": 0.124}
  ],
  "explanation": {
    "text": "...",
    "edge_case_type": "normal",
    "explanation_status": "ready",
    "explanation_quality": "high"
  }
}
```

- All numeric returns as decimals: `0.0577` = 5.77%
- All capture ratios as decimals: `1.187` = 118.7%
- `explanation_quality` derived from `retry_count`: 0→high, 1-2→medium, >2→low_confidence
- `explanation_status` derived from row existence in `ai_explanations`

### 05.4 Endpoint: GET /funds/{slug}/history 🔒

Returns monthly frequency only — last trading day NAV per month + benchmark return for same month.
Daily NAV available in raw tables but not exposed — monthly is the right granularity for comparison charts.
TRADEOFF (document in design doc): daily NAV lost in API response but available in DB for future use.

**Query params:** ?from=YYYY-MM-DD&to=YYYY-MM-DD (optional, defaults to full history)

**Response shape:**
```json
{
  "fund": {
    "slug": "mirae-large-cap",
    "scheme_name": "Mirae Asset Large Cap Fund Direct Growth"
  },
  "date_range": {
    "from": "2019-01-01",
    "to": "2024-10-31",
    "available_from": "2013-01-01",
    "available_to": "2026-06-13"
  },
  "history": [
    {
      "month": "2019-01-01",
      "nav": 45.2341,
      "benchmark_return": 0.0312
    }
  ]
}
```

- `available_from/to` from `MIN/MAX(nav_history.date)` — shows actual data range
- `history[].month` = last trading day of each month via `MAX(date)` group
- Errors: `from > to` → 400, date before 2006 → 400 with `available_from`, invalid fund → 404

### 05.5 Error Handling Contract 🔒

All errors return consistent shape — defined in app/api/errors.py:
```json
{
  "error": "ERROR_CODE",
  "message": "Human readable explanation",
  "status_code": 404
}
```

FULL ERROR CODE REGISTRY:
| Code | HTTP | Endpoint | Trigger |
|---|---|---|---|
| FUND_NOT_FOUND | 404 | /funds/{slug}/* | slug or scheme_code not in DB |
| INVALID_DATE_RANGE | 400 | /history | end_date < start_date |
| DATE_OUT_OF_RANGE | 400 | /history | date before fund inception_date — use available_from from response, not hardcoded Apr 2006 |
| METRICS_NOT_READY | 503 | /metrics | metrics_cache empty on first boot |
| AI_SERVICE_UNAVAILABLE | 503 | /metrics | Anthropic API down or key expired |

PARTIAL SUCCESS (HTTP 200 with null fields + flags):
| Flag | Location | Meaning |
|---|---|---|
| insufficient_history: true | returns object | Fund history too short for this period |
| explanation_status: "pending" | explanation object | AI not yet generated |
| explanation_quality: "low_confidence" | explanation object | Max retries exceeded |
| months_skipped: N | capture_ratios object | N months missing from capture ratio |

NOTE: Partial success always returns HTTP 200 — client decides how to handle null fields.
Full failures (wrong input, service down) return 4xx/5xx.

---



---
## Cross-references
- [M0 — Master Index](M0_master_index.md) — project overview, fund selection, all decisions
- [M1 — Database & Infrastructure](M1_database_infrastructure.md) — schema, docker, migrations
- [M2 — Data Ingestion](M2_data_ingestion.md) — AMFI, MCWB, Bhavcopy pipelines
- [M3 — Metrics Computation](M3_metrics_computation.md) — returns, capture ratios, caching
- [M4 — API Layer](M4_api_layer.md) — FastAPI endpoints, response shapes, error codes
- [M5 — AI Workflow](M5_ai_workflow.md) — mappings, prompts, quality checks, costs
- [M6 — Frontend](M6_frontend.md) — React screens, tech stack, design decisions
