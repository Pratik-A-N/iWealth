# iWealth — M2: Data Ingestion

> **Single source of truth:** All decisions are locked. Do not change without updating the master index.
> See cross-references at bottom of this document for related specs.

## Scope
Build all three ingestion pipelines and the incremental refresh runner.
On completion: nav_history, stock_prices, benchmark_constituents, benchmark_monthly_returns all populated.

## Depends On
- [M1 — Database & Infrastructure](M1_database_infrastructure.md) — all tables must exist

## Key Constants (from M0)
- `BHAVCOPY_FORMAT_CHANGE = date(2024, 7, 8)`
- `AMFI_USER_AGENT` — required on every AMFI request
- `FUNDS` dict — scheme_codes and inception_dates
- See [M0 — Master Index](M0_master_index.md) for full constants

---

## Section 02 — Data Ingestion Layer 🔒

### 02.1 Fund Selection & Scheme Codes 🔒
> See Fund Selection table above. All three are Direct Growth plans.

### 02.2 Benchmark Mapping 🔒
- Mirae Asset Large Cap → **Nifty 100 TRI**
- Nippon India Growth Fund → **Nifty Midcap 150 TRI**
- Parag Parikh Flexi Cap → **Nifty 500 TRI**
- All benchmarks used as TRI (Total Return Index) — includes dividends reinvested. Reason: fund NAV includes dividends; comparing against Price Index would give fund artificial alpha.

### 02.3 AMFI NAV Ingestion Pipeline 🔒

**Critical behaviour:** endpoint returns ALL active funds — not per-fund.
One call per 90-day window covers all 3 scheme codes simultaneously. Do NOT loop per fund.

**Pipeline (amfi.py):**
- URL format: `frmdt=DD-MMM-YYYY&todt=DD-MMM-YYYY` — use `date.strftime('%d-%b-%Y')`
- Headers: `{"User-Agent": AMFI_USER_AGENT}` on every request — 403 without it
- Window size: 89 days (not 90 — stay safely within limit)
- Retry: 3× with 2s/4s/8s backoff on any HTTP error
- Each window response wrapped in a DB transaction — full commit or full rollback

**Parser logic:**
- Split response by newline
- Skip blank lines + lines with ≠ 6 semicolon-separated fields (header/category rows)
- Filter rows: `row[0] in {FUNDS["mirae_large_cap"]["scheme_code"], ...}` — exact match
- Parse date: `datetime.strptime(row[5].strip(), "%d-%b-%Y").date()`
- Insert: `ON CONFLICT (fund_id, date) DO NOTHING` — safe to re-run

**First run vs incremental (runner.py):**
```
start_date = ingestion_log.last_fetched_date + 1 day  (if exists)
           = fund.inception_date                        (if first run)
end_date   = today
```

**After each successful window:**
- Write to `ingestion_log`: source='amfi_nav', last_fetched_date=window_end, status='success'
- On failure: write status='failed', error_message=str(e), continue to next window

### 02.4 MCWB Zip File Ingestion 🔒

**URL pattern — placeholder, must verify via browser devtools:**
```python
# constants.py
MCWB_URL_PATTERN = "https://www.niftyindices.com/IndexConstituent/MCWB_{month}_{year}.zip"
# TO VERIFY: open niftyindices.com → Reports → Index Reports → Monthly reports
# trigger a manual download → inspect network tab → capture actual URL pattern
```

**Parser logic (mcwb.py):**
- Download zip → extract Excel file inside
- Read with pandas
- Filter sheets/rows to our 3 indexes: "Nifty 100", "Nifty Midcap 150", "Nifty 500"
- Column rename handling (both old and new names must work):
  - `"Industry"` OR `"Basic Industry"` → `industry` column
  - `"Free Float Market Capitalisation"` OR `"Index Market Capitalisation"` → skip, not needed
- Filter: drop rows where `Symbol == "DUMMY"`
- Store `month_year` as first day of month: `date(year, month, 1)`
- Weight stored as decimal: divide by 100 if stored as percentage in source
- `ON CONFLICT (benchmark_id, symbol, month_year) DO NOTHING`

**Cadence:** fetch monthly — one file per month per index going back to fund inception dates (Jan 2013)

**Retry + logging:** same pattern as AMFI — 3× backoff, write to ingestion_log per month fetched

### 02.5 NSE Bhavcopy Ingestion 🔒

**Config-based format switcher (bhavcopy.py):**
```python
def get_bhavcopy_config(fetch_date):
    if fetch_date < BHAVCOPY_FORMAT_CHANGE:  # date(2024, 7, 8) from constants.py
        return {
            "url": f"https://archives.nseindia.com/content/historical/EQUITIES/"
                   f"{fetch_date.year}/{fetch_date.strftime('%b').upper()}/"
                   f"cm{fetch_date.strftime('%d%b%Y').upper()}bhav.csv.zip",
            "format": "zip",
            "date_col": "DATE",
            "close_col": "CLOSE",
        }
    else:
        return {
            "url": f"https://nsearchives.nseindia.com/products/content/"
                   f"sec_bhavdata_full_{fetch_date.strftime('%d%m%Y')}.csv",
            "format": "csv",
            "date_col": "DATE1",
            "close_col": "CLOSE_PRICE",
        }
```

**Symbol pre-filtering:**
- Before fetching, query `benchmark_constituents` for all unique symbols
- Only store rows where `SYMBOL IN (unique_symbol_set)` — not all 2000+ NSE stocks
- Filter `SERIES == 'EQ'` — exclude GS, BE, and other series

**Date range:** Jan 2013 (earliest fund inception) → today (~3,250 daily files)
→ This is why seed dump exists — reviewer never fetches this cold

**404 handling:** NSE returns 404 for weekends + public holidays
→ Log as WARNING, skip date, continue — not an error

**Retry + logging:** 3× backoff on non-404 errors, write to ingestion_log per date fetched
- `ON CONFLICT (symbol, date) DO NOTHING` — safe to re-run

### 02.6 Incremental Refresh Strategy 🔒

**runner.py — daily refresh sequence (5 steps in order):**

```python
def run_incremental():
    # Step 1 — AMFI NAV (daily)
    last  = get_last_ingestion("amfi_nav")
    start = last.last_fetched_date + timedelta(days=1) if last else min(fund.inception_dates)
    fetch_amfi_nav(start, today)

    # Step 2 — Bhavcopy (daily)
    last  = get_last_ingestion("bhavcopy")
    start = last.last_fetched_date + timedelta(days=1) if last else date(2013, 1, 1)
    fetch_bhavcopy_range(start, today)

    # Step 3 — MCWB (monthly — only if new month not yet fetched)
    last  = get_last_ingestion("mcwb")
    if last is None or last.last_fetched_date < first_of_current_month:
        fetch_mcwb_month(current_month)

    # Step 4 — Recompute metrics if new NAV available
    for fund in funds:
        if nav_history.max_date(fund) > metrics_cache.as_of_date(fund):
            calculator.compute(fund)

    # Step 5 — Regenerate AI explanation if metrics changed
    for fund in funds:
        if metrics_cache.as_of_date(fund) > ai_explanations.as_of_date(fund):
            workflow.generate(fund)
```

Each step checks `ingestion_log` before deciding start date — nothing re-fetched unnecessarily.
Steps 4 and 5 only run if upstream data actually changed — no unnecessary LLM calls.

### 02.7 Data Validation & Gap Detection 🔒

**scripts/verify_data.py — 5 checks, runs standalone:**

- **Check 1** — Row counts for all 4 raw tables (nav_history, stock_prices, benchmark_constituents, benchmark_monthly_returns)
- **Check 2** — Date range per fund: `MIN(date)` to `MAX(date)` from nav_history
- **Check 3** — Gap detection: flag any fund with >7 consecutive missing trading days
- **Check 4** — Benchmark coverage: date range of benchmark_monthly_returns per index
- **Check 5** — Metrics + explanation currency: `as_of_date` and `explanation_status` per fund

Expected healthy output:
```
nav_history:               ~9,847 rows
stock_prices:          ~1,243,506 rows
benchmark_constituents:   ~47,832 rows
benchmark_monthly_returns:   ~412 rows

mirae-large-cap:  NAV 2013-01-02 → 2026-06-13  ✅
nippon-growth:    NAV 2013-01-02 → 2026-06-13  ✅
ppfas-flexi:      NAV 2013-05-28 → 2026-06-13  ✅

mirae-large-cap:  metrics 2026-06-13, explanation: ready  ✅
nippon-growth:    metrics 2026-06-13, explanation: ready  ✅
ppfas-flexi:      metrics 2026-06-13, explanation: ready  ✅
```

Two audiences: reviewer confirms seed loaded, developer debugs ingestion gaps.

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
