# iWealth — M1: Database & Infrastructure

> **Single source of truth:** All decisions are locked. Do not change without updating the master index.
> See cross-references at bottom of this document for related specs.

## Scope
Build the complete database schema, Docker setup, migrations, and seed pipeline.
On completion: `docker-compose up --build` works, all 9 tables exist, seed data loads.

---

## Section 01 — Project Infrastructure 🔒

### 01.1 Language & Runtime 🔒
- **Python 3.11** — stable, broad library support for financial data (pandas, SQLAlchemy, async)

### 01.2 Containerisation & Delivery 🔒
- **Docker + docker-compose** — single command setup, reviewer never installs anything manually
- **Three services:**
  - `db` → PostgreSQL 15
  - `backend` → FastAPI app (`depends_on: db` with healthcheck)
  - `frontend` → React
- **Seed script** pre-loads historical data as SQL dump so reviewer skips 30-min ingestion on first run
- **Race condition handling** → healthcheck + retry loop on app startup (PostgreSQL not ready immediately)
- **Reviewer command:** `docker-compose up --build` → everything running in under 5 minutes

### 01.3 Database Engine 🔒
- **PostgreSQL 15** inside Docker
- **ORM:** SQLAlchemy 2.0 — engine-agnostic, one connection string change to swap to cloud later
- **Migrations:** Alembic — auto-generates migration files, runs automatically on container start

### 01.4 Folder Structure 🔒

**Monorepo — one repo, one GitHub link, one docker-compose command.**

```
iwealth/                              ← repo root
  backend/
    app/
      __init__.py
      ingestion/
        __init__.py
        amfi.py            ← NAV history fetcher + parser (90-day window loop)
        mcwb.py            ← MCWB zip fetcher + parser (column rename handling)
        bhavcopy.py        ← NSE Bhavcopy fetcher (pre/post Jul 2024 switcher)
        runner.py          ← orchestrates all three, writes to ingestion_log
      metrics/
        __init__.py
        returns.py         ← 1Y/3Y/5Y absolute return + CAGR
        rolling.py         ← rolling 12-month return series
        capture.py         ← upside/downside capture ratio
        benchmark.py       ← monthly benchmark return reconstruction
        calculator.py      ← orchestrates all metrics, writes to metrics_cache
      ai/
        __init__.py
        mappings.py        ← analogical mapping layer (visible, not buried in prompts)
        prompts.py         ← prompt templates per scenario
        workflow.py        ← classify → select prompt → call LLM → quality check
        quality.py         ← output quality checker + retry logic
      api/
        __init__.py
        routes/
          __init__.py
          funds.py         ← GET /funds, GET /fund/{id}/metrics, GET /fund/{id}/history
          health.py        ← GET /health (docker healthcheck)
        schemas.py         ← Pydantic request/response models
        errors.py          ← error shapes + handlers
      db/
        __init__.py
        models.py          ← SQLAlchemy ORM models (all 9 tables)
        session.py         ← engine, session factory, get_db dependency
        migrations/
          env.py
          versions/
          alembic.ini
      core/
        __init__.py
        config.py          ← env vars (DB_URL, ANTHROPIC_API_KEY)
        logging.py         ← structured logging setup
        constants.py       ← BHAVCOPY_FORMAT_CHANGE, FUNDS dict, BENCHMARKS dict
    tests/
      test_ingestion/
        test_amfi.py
        test_bhavcopy.py
        test_mcwb.py
      test_metrics/
        test_returns.py
        test_capture.py
        test_benchmark.py
      test_api/
        test_funds.py
    data/
      seed_historical.sql.gz   ← compressed pg dump (pre-fetched historical data)
    scripts/
      fetch_historical.py      ← one-time script to generate seed dump
      verify_data.py           ← sanity check: row counts + date ranges per table
    seed.py                    ← static seed + historical restore logic
    entrypoint.sh              ← alembic upgrade head → seed.py → uvicorn
    Dockerfile
    requirements.txt
    .env.example               ← template with all required env vars
    pytest.ini
  frontend/
    src/
      components/
      pages/
      services/                ← API client
    public/
    package.json
    Dockerfile
  docker-compose.yml           ← orchestrates db + backend + frontend
  README.md                    ← 5-minute setup guide
  .env.example                 ← root-level env vars for docker-compose
  .gitignore
```

KEY DECISIONS:
- __init__.py in every folder — proper Python packages, no silent import breaks
- constants.py — single source of truth for BHAVCOPY_FORMAT_CHANGE, fund scheme codes
- tests/ mirrors app/ structure exactly — test_capture.py tests metrics/capture.py
- scripts/ — fetch_historical.py documents how seed dump was generated
- verify_data.py — reviewer sanity check + dev debugging tool
- .env.example — reviewer knows exactly which vars are needed, no secrets committed

### 01.5 Configuration Management 🔒

Two-layer config — fixed constants vs environment-dependent settings.

**Layer 1 — `core/constants.py` (never changes between environments):**
```python
from datetime import date

BHAVCOPY_FORMAT_CHANGE = date(2024, 7, 8)

FUNDS = {
    "mirae_large_cap": {"scheme_code": "119598", "name": "Mirae Asset Large Cap Fund",
                        "slug": "mirae-large-cap", "inception_date": "2013-01-01"},
    "nippon_growth":   {"scheme_code": "118825", "name": "Nippon India Growth Fund",
                        "slug": "nippon-growth",   "inception_date": "2013-01-02"},
    "ppfas_flexi":     {"scheme_code": "122639", "name": "Parag Parikh Flexi Cap Fund",
                        "slug": "ppfas-flexi",     "inception_date": "2013-05-28"},
}
# NOTE: scheme_codes are placeholders — verify against live NAVAll.txt before first run
# NOTE: slugs and inception_dates used by seed.py to populate funds table

BENCHMARKS = {
    "nifty_100":        "Nifty 100 TRI",
    "nifty_midcap_150": "Nifty Midcap 150 TRI",
    "nifty_500":        "Nifty 500 TRI",
}

AMFI_NAV_WINDOW_DAYS = 90      # max days per AMFI request
AMFI_USER_AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/95.0"
```

**Layer 2 — `core/config.py` (environment-dependent, validated on startup):**
```python
from pydantic_settings import BaseSettings

class Settings(BaseSettings):
    db_url: str                          # required — no default
    anthropic_api_key: str = ""          # optional at startup — fails gracefully on AI calls
    log_level: str = "INFO"
    env: str = "development"

    class Config:
        env_file = ".env"

settings = Settings()   # fails immediately if required vars missing
```

**.env.example (committed to repo, no real secrets):**
```
DB_URL=postgresql://iwealth:iwealth@db:5432/iwealth
ANTHROPIC_API_KEY=your_key_here
LOG_LEVEL=INFO
ENV=development
```

NOTE: Scheme codes in constants.py are placeholders — exact codes to be verified
against live NAVAll.txt before implementation begins.

### 01.6 Logging & Error Handling Conventions 🔒

**Logging — standard Python logging module:**
```python
# core/logging.py
logging.basicConfig(
    stream=sys.stdout,       # Docker captures stdout automatically
    level=getattr(logging, settings.log_level),
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s"
)
# Every module: logger = logging.getLogger(__name__)
```

**Three-layer error handling:**

LAYER 1 — Ingestion (network failures, bad data):
- Retry with exponential backoff: 3 attempts at 2s, 4s, 8s for all external HTTP calls
- 404 from NSE Bhavcopy = non-trading day → WARNING, skip, continue (not an error)
- Malformed response → validate headers before parsing, fail fast with clear message
- Bulk DB inserts wrapped in transactions → full commit or full rollback, no partial writes
- All failures written to ingestion_log with status='failed' + error_message
- Pipeline never crashes fully — one bad date/batch skips and continues

LAYER 2 — Metrics (computation edge cases):
- Insufficient history (fund < 5Y old) → return None for that metric + insufficient_history: true
- No DOWN months → return None for downside_capture (not a crash)
- No UP months → return None for upside_capture
- Missing benchmark month (stock price gap) → skip month, increment months_skipped counter
- Division by zero in capture ratio → explicit check: if benchmark_avg == 0: return None
- All None returns are intentional signals, never silent failures

LAYER 3 — API (user-facing errors):
```python
# Consistent error shape across all endpoints — errors.py
{
    "error": "ERROR_CODE",
    "message": "Human readable explanation",
    "status_code": 404
}
```

FULL API ERROR CODE LIST:
| Code | HTTP | Trigger |
|---|---|---|
| FUND_NOT_FOUND | 404 | Invalid fund identifier |
| INVALID_DATE_RANGE | 400 | end_date < start_date |
| DATE_OUT_OF_RANGE | 400 | Date before Apr 2006 or in future — includes available_from + available_to |
| METRICS_NOT_READY | 503 | metrics_cache empty on first boot |
| AI_SERVICE_UNAVAILABLE | 503 | Anthropic API down or key expired mid-session |

PARTIAL DATA FLAGS (HTTP 200 with null fields):
| Flag | Meaning |
|---|---|
| insufficient_history: true | Not enough NAV history for this metric period |
| explanation_status: "pending" / "ready" / "low_confidence" | AI explanation state |
| months_skipped: N | N months excluded from capture ratio due to missing data |

AI LAYER SPECIFIC:
- 30 second timeout on all Anthropic API calls
- Retry once on timeout, then fallback to cached explanation if available
- Max retries exceeded → return last attempt with explanation_quality: "low_confidence"
- Never silently fail — always return something with a status flag

STARTUP FAILURES:
- Alembic migration fails → container exits non-zero + clear error in logs, app never starts
- seed_historical.sql.gz missing → clear message: "Run scripts/fetch_historical.py to regenerate"
- ANTHROPIC_API_KEY missing → pydantic_settings fails at startup with explicit field error

---


---

## Section 03 — Database Schema 🔒

### 03.1 Engine 🔒
> PostgreSQL 15 — see Section 01.3

### 03.2 Core Tables & Schema 🔒

#### Decision: Store raw stock prices 🔒
Store in own `stock_prices` table — time-series data at this scale cannot live in memory, fetch once and recompute locally anytime.

#### Table: `benchmarks` 🔒
```sql
benchmarks
──────────
id            SERIAL PRIMARY KEY
index_name    VARCHAR(100) NOT NULL UNIQUE   -- "Nifty 100 TRI"
index_code    VARCHAR(50)                    -- "NIFTY100TRI"
description   VARCHAR(255)
```
Three rows on seed: Nifty 100 TRI, Nifty Midcap 150 TRI, Nifty 500 TRI.

#### Table: `funds` 🔒
```sql
funds
─────
id                      SERIAL PRIMARY KEY
scheme_code             VARCHAR(10) NOT NULL UNIQUE  -- from AMFI col 1 e.g. "119598"
slug                    VARCHAR(50) NOT NULL UNIQUE  -- human readable URL identifier e.g. "mirae-large-cap"
isin_growth             VARCHAR(20)                  -- AMFI col 2 (ISIN Div Payout/Growth)
isin_div_reinvestment   VARCHAR(20)                  -- AMFI col 3
scheme_name             VARCHAR(255) NOT NULL        -- AMFI col 4 full name
amc_name                VARCHAR(100)                 -- parsed from AMC section header row
category                VARCHAR(100)                 -- parsed from category section header row
plan_type               VARCHAR(20)                  -- parsed from scheme_name string (DIRECT/REGULAR, GROWTH/IDCW)
benchmark_id            INTEGER REFERENCES benchmarks(id)
inception_date          DATE
is_active               BOOLEAN DEFAULT TRUE      -- soft delete, never hard-delete historical data
created_at              TIMESTAMP DEFAULT NOW()
```
NOTE: amc_name and category are NOT columns in AMFI data — they are section header rows.
Parser must track "current AMC" and "current category" while walking the file.
NOTE: slug is defined in constants.py FUNDS dict — not from AMFI. Treat as permanent once published.
Slug convention: lowercase hyphenated e.g. "mirae-large-cap", "nippon-growth", "ppfas-flexi".

#### Table: `nav_history` 🔒
```sql
nav_history
───────────
id          BIGSERIAL PRIMARY KEY
fund_id     INTEGER NOT NULL REFERENCES funds(id)
date        DATE NOT NULL
nav         NUMERIC(12, 4) NOT NULL       -- exact decimal, never FLOAT for financial data
created_at  TIMESTAMP DEFAULT NOW()

UNIQUE (fund_id, date)                    -- prevents duplicate ingestion + acts as index
```
DECISIONS:
- BIGSERIAL not SERIAL — future-proofs for 400+ funds × 20 years
- NUMERIC(12,4) not FLOAT — exact decimal arithmetic, no binary rounding errors
- Raw NAV only — no derived columns. Derived values computed in metrics layer.
- UNIQUE(fund_id, date) — one NAV per fund per day, doubles as query index

#### Table: `stock_prices` 🔒
```sql
stock_prices
────────────
id            BIGSERIAL PRIMARY KEY
symbol        VARCHAR(20) NOT NULL     -- "HDFCBANK" from SYMBOL column (verified)
series        VARCHAR(5)               -- "EQ" — filter to EQ only, stored for audit
date          DATE NOT NULL            -- parsed from DATE (pre Jul 2024) or DATE1 (post Jul 2024)
close_price   NUMERIC(12, 2) NOT NULL  -- from CLOSE (pre Jul 2024) or CLOSE_PRICE (post Jul 2024)
created_at    TIMESTAMP DEFAULT NOW()

UNIQUE (symbol, date)
```
VERIFIED COLUMN NAMES FROM ACTUAL PAYLOADS:
- Pre  Jul 8 2024: file=.zip, url=archives.nseindia.com,   date col=DATE,  close col=CLOSE
- Post Jul 8 2024: file=.csv, url=nsearchives.nseindia.com, date col=DATE1, close col=CLOSE_PRICE
- Filter: SERIES = 'EQ' only — exclude GS, BE, and other series
- Only store symbols that appear in benchmark_constituents — not all 2000+ NSE stocks

#### Table: `benchmark_constituents` 🔒
```sql
benchmark_constituents
──────────────────────
id              BIGSERIAL PRIMARY KEY
benchmark_id    INTEGER NOT NULL REFERENCES benchmarks(id)
symbol          VARCHAR(20) NOT NULL     -- NSE symbol, joins to stock_prices.symbol
company_name    VARCHAR(255)             -- "HDFC Bank Limited"
industry        VARCHAR(100)             -- handles both "Industry" and "Basic Industry" column renames
weight          NUMERIC(8, 6) NOT NULL   -- 0.081234 = 8.1234% (6 decimal places)
month_year      DATE NOT NULL            -- stored as first of month: 2024-10-01
created_at      TIMESTAMP DEFAULT NOW()

UNIQUE (benchmark_id, symbol, month_year)
```
VERIFIED COLUMN NAMES FROM MCWB FILES:
- Company Name → company_name
- Symbol → symbol (NSE trading symbol)
- Industry / Basic Industry → industry (parser maps both names to same column)
- Weight column → weight (stored as decimal 0.081234 not percentage 8.1234)
- DELIBERATELY SKIPPED: Index Market Capitalisation, Free Float Market Capitalisation, ISIN — not needed
- Filter: rows where symbol = 'DUMMY' must be dropped (appear during index rebalancing)
- month_year convention: always store as first day of month for clean SQL date range queries

#### Table: `benchmark_monthly_returns` 🔒
```sql
benchmark_monthly_returns
─────────────────────────
id              BIGSERIAL PRIMARY KEY
benchmark_id    INTEGER NOT NULL REFERENCES benchmarks(id)
month_year      DATE NOT NULL            -- first of month: 2024-10-01
monthly_return  NUMERIC(10, 6) NOT NULL  -- 0.028543 = 2.8543% (decimal not percentage)
created_at      TIMESTAMP DEFAULT NOW()

UNIQUE (benchmark_id, month_year)
```
DECISIONS:
- One row per benchmark per month — derived from benchmark_constituents × stock_prices
- Stored for query performance — avoids re-joining 1.5M stock_prices rows on every API call
- monthly_return stored as decimal (0.028543) not percentage (2.8543) — consistent with weight

#### Table: `metrics_cache` 🔒
```sql
metrics_cache
─────────────
id                    BIGSERIAL PRIMARY KEY
fund_id               INTEGER NOT NULL REFERENCES funds(id)
computed_at           TIMESTAMP NOT NULL
as_of_date            DATE NOT NULL             -- "today" used for trailing return calculations

return_1y             NUMERIC(10, 6)            -- absolute return, 1 year trailing
return_3y             NUMERIC(10, 6)            -- CAGR, 3 year trailing
return_5y             NUMERIC(10, 6)            -- CAGR, 5 year trailing
benchmark_return_1y   NUMERIC(10, 6)
benchmark_return_3y   NUMERIC(10, 6)
benchmark_return_5y   NUMERIC(10, 6)

upside_capture        NUMERIC(10, 6)            -- e.g. 1.187 = 118.7% upside capture
downside_capture      NUMERIC(10, 6)            -- e.g. 0.857 = 85.7% downside capture
months_skipped        INTEGER DEFAULT 0          -- months excluded from capture ratio (missing data)

rolling_returns       JSONB                     -- [{month, fund, benchmark}] both series together

UNIQUE (fund_id, as_of_date)
```
DECISIONS:
- Cache latest snapshot only (as_of_date = today) — fast for API default response
- Historical date range requests compute on-the-fly from nav_history + benchmark_monthly_returns
- rolling_returns as JSONB — stores BOTH fund + benchmark per month:
  [{"month": "2015-01-01", "fund": 0.142, "benchmark": 0.118}, ...]
  Always fetched together for charting — no benefit to separating
- Invalidation: if max(nav_history.date) for this fund > as_of_date → recompute

#### Table: `ai_explanations` 🔒
```sql
ai_explanations
───────────────
id              BIGSERIAL PRIMARY KEY
fund_id         INTEGER NOT NULL REFERENCES funds(id)
generated_at    TIMESTAMP NOT NULL
as_of_date      DATE NOT NULL             -- metrics snapshot this explanation was generated from
explanation     TEXT NOT NULL             -- full plain-language explanation
edge_case_type  VARCHAR(50)               -- 'weak_signal', 'benchmark_hugger', 'normal'
model_used      VARCHAR(50)               -- "claude-sonnet-4-6"
input_tokens    INTEGER
output_tokens   INTEGER
retry_count     INTEGER DEFAULT 0

UNIQUE (fund_id, as_of_date)
```
DECISIONS:
- edge_case_type — queryable without re-running AI
- model_used — know which explanations need regeneration after model upgrade
- token counts — feeds cost tracking requirement (Assignment 2D)
- retry_count — surfaces prompt quality issues in production

#### Table: `ingestion_log` 🔒
```sql
ingestion_log
─────────────
id                SERIAL PRIMARY KEY
source            VARCHAR(50) NOT NULL  -- 'amfi_nav', 'bhavcopy', 'mcwb'
fund_id           INTEGER REFERENCES funds(id)  -- NULL for bhavcopy and mcwb (not fund-specific)
last_fetched_date DATE NOT NULL         -- "I have data up to this date"
status            VARCHAR(20) NOT NULL  -- 'success', 'failed', 'partial'
error_message     TEXT                  -- populated on failure for debugging
created_at        TIMESTAMP DEFAULT NOW()
```
DECISIONS:
- Required for incremental refresh — "where did I stop last time?"
- fund_id nullable — bhavcopy and mcwb fetches are not per-fund
- status + error_message — enables retry logic without re-fetching already-fetched data

### 03.3 Indexing Strategy 🔒

Only 2 explicit indexes needed. Everything else comes free from UNIQUE constraints already defined.

**Explicit indexes:**
```sql
-- stock_prices: symbol first (always filter by symbol), date DESC (most recent first)
CREATE INDEX idx_stock_prices_symbol_date
ON stock_prices (symbol, date DESC);

-- ingestion_log: find last successful fetch per source+fund quickly
CREATE INDEX idx_ingestion_log_source_fund
ON ingestion_log (source, fund_id, created_at DESC);
```

**Free indexes from UNIQUE constraints:**
| Table | Columns covered |
|---|---|
| `nav_history` | (fund_id, date) |
| `benchmark_constituents` | (benchmark_id, symbol, month_year) |
| `benchmark_monthly_returns` | (benchmark_id, month_year) |
| `metrics_cache` | (fund_id, as_of_date) |
| `ai_explanations` | (fund_id, as_of_date) |
| `funds` | scheme_code |
| `benchmarks` | index_name |

DECISION RATIONALE:
- metrics_cache and ai_explanations are 3 rows each — full scan is faster than index overhead
- stock_prices (1.5M rows) and ingestion_log are the only tables needing explicit indexes
- All query patterns filter by the leftmost column of their index — no index is wasted

### 03.4 Migration & Seed Strategy 🔒

Fully automatic — reviewer runs one command, everything else happens in sequence.

**Boot sequence (entrypoint.sh):**
```
docker-compose up --build
    → PostgreSQL starts (healthcheck waits until ready)
    → entrypoint.sh runs:
        Step 1: alembic upgrade head        → creates all 9 tables
        Step 2: python seed.py              → static + historical seed
        Step 3: python runner.py            → compute metrics + AI explanations from seed data
        Step 4: uvicorn main:app            → API starts
```

**Step 2 detail — seed.py logic:**
```python
# Static seed (always runs, idempotent)
INSERT INTO benchmarks ... ON CONFLICT DO NOTHING   # 3 rows
INSERT INTO funds ...      ON CONFLICT DO NOTHING   # 3 rows

# Historical seed (runs once only)
if nav_history is empty:
    pg_restore from data/seed_historical.sql.gz     # pre-fetched dump
else:
    skip  # already loaded, never overwrite
```

**Repo structure for seed data:**
```
data/
  seed_historical.sql.gz   ← compressed pg dump (~50-100MB)
                              contains: nav_history, stock_prices,
                              benchmark_constituents, benchmark_monthly_returns
```

DECISIONS:
- ON CONFLICT DO NOTHING — seed is safe to re-run, never duplicates
- Empty check before pg_restore — never overwrites existing data
- Historical dump committed to repo — reviewer skips 30-min ingestion wait
- Reviewer command: docker-compose up --build → everything live in under 5 minutes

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
