# iWealth — M3: Metrics Computation

> **Single source of truth:** All decisions are locked. Do not change without updating the master index.
> See cross-references at bottom of this document for related specs.

## Scope
Build all metric computation functions and the calculator orchestrator.
On completion: metrics_cache populated with returns, capture ratios, rolling returns for all 3 funds.

## Depends On
- [M1 — Database & Infrastructure](M1_database_infrastructure.md) — tables and models
- [M2 — Data Ingestion](M2_data_ingestion.md) — nav_history, stock_prices, benchmark data populated

## Key Schema References (from M1)
- `metrics_cache` — all computed metrics written here
- `benchmark_monthly_returns` — read by returns and capture ratio functions
- `nav_history` — read by returns and rolling returns functions
- See [M1 — Database & Infrastructure](M1_database_infrastructure.md) for full schema

---

## Section 04 — Metrics Computation Layer 🔒

### 04.1 Absolute Returns (1Y, 3Y, 5Y) 🔒

- **1Y** = absolute return — SEBI mandated for ≤1 year
- **3Y/5Y** = CAGR — SEBI mandated for >1 year
- `actual_years = (end_date - start_date).days / 365.25` — actual days, not assumed integer
- `relativedelta` not `timedelta` — leap year safe
- Date alignment: walk backwards max 7 days to nearest trading day (SEBI standard)
- Returns `None` + `insufficient_history: true` if no NAV found within 7 days
- Benchmark CAGR: compound monthly returns, aligned to same months as fund

```python
# returns.py — key implementation decisions captured here
def get_nearest_nav(fund_id, target_date, session):
    for days_back in range(7):
        check_date = target_date - timedelta(days=days_back)
        nav = session.query(NavHistory).filter_by(fund_id=fund_id, date=check_date).first()
        if nav:
            return nav.nav
    raise InsufficientHistoryError(f"No NAV found near {target_date}")

def return_1y(fund_id, as_of_date, session):
    end_nav   = get_nearest_nav(fund_id, as_of_date, session)
    start_nav = get_nearest_nav(fund_id, as_of_date - relativedelta(years=1), session)
    return (end_nav - start_nav) / start_nav

def fund_cagr(fund_id, as_of_date, years, session):
    end_date, start_date = as_of_date, as_of_date - relativedelta(years=years)
    actual_years = (end_date - start_date).days / 365.25
    return (get_nearest_nav(fund_id, end_date, session) /
            get_nearest_nav(fund_id, start_date, session)) ** (1 / actual_years) - 1

def benchmark_cagr(benchmark_id, start_date, end_date, session):
    start_month = date(start_date.year, start_date.month, 1)  # align to fund months
    end_month   = date(end_date.year, end_date.month, 1)
    rows = session.query(BenchmarkMonthlyReturns).filter(
        BenchmarkMonthlyReturns.benchmark_id == benchmark_id,
        BenchmarkMonthlyReturns.month_year.between(start_month, end_month)
    ).all()
    cumulative = 1.0
    for row in rows:
        cumulative *= (1 + row.monthly_return)
    actual_years = (end_date - start_date).days / 365.25
    return cumulative ** (1 / actual_years) - 1
```

### 04.2 Rolling 12-Month Returns 🔒

- For every month in history, compute 12-month return ending that month (~150 points for 13Y fund)
- Monthly frequency — consistent with benchmark granularity
- Both fund + benchmark in same JSONB array — always charted together
- Skip months where benchmark data missing, increment `months_skipped`
- First point = 13 months after inception

```python
# rolling.py
def rolling_12m_returns(fund_id, benchmark_id, session):
    nav_rows = session.query(NavHistory).filter_by(fund_id=fund_id).order_by(NavHistory.date).all()
    monthly_navs = {}
    for row in nav_rows:
        monthly_navs[date(row.date.year, row.date.month, 1)] = row.nav  # last date wins

    results = []
    for end_month in sorted(monthly_navs.keys()):
        start_month = date(end_month.year - 1, end_month.month, 1)
        if start_month not in monthly_navs:
            continue
        fund_return  = (monthly_navs[end_month] / monthly_navs[start_month]) - 1
        bench_return = benchmark_period_return(benchmark_id, start_month, end_month, session)
        if bench_return is None:
            continue
        results.append({"month": end_month.isoformat(),
                         "fund": round(fund_return, 6),
                         "benchmark": round(bench_return, 6)})
    return results  # → stored as JSONB in metrics_cache.rolling_returns
```

### 04.3 Benchmark Monthly Return Reconstruction 🔒

- Formula: `Σ (constituent_weight × stock_monthly_return)` for all constituents
- Last trading day = `MAX(date)` per month from `stock_prices` — never hardcoded
- Skip missing stocks silently — log WARNING if >10% constituents missing
- Returns `None` if no constituent data — never `0.0` (misleading)

```python
# benchmark.py
def reconstruct_benchmark_monthly_return(benchmark_id, month_year, session):
    constituents = session.query(BenchmarkConstituents).filter_by(
        benchmark_id=benchmark_id, month_year=month_year).all()
    if not constituents:
        return None

    end_date   = last_trading_day(month_year.year, month_year.month, session)
    prev_month = month_year - relativedelta(months=1)
    start_date = last_trading_day(prev_month.year, prev_month.month, session)
    if not end_date or not start_date:
        return None

    weighted_return, skipped = 0.0, 0
    for c in constituents:
        end_p   = get_stock_price(c.symbol, end_date, session)
        start_p = get_stock_price(c.symbol, start_date, session)
        if not end_p or not start_p:
            skipped += 1
            continue
        weighted_return += c.weight * ((end_p - start_p) / start_p)

    if skipped > len(constituents) * 0.1:
        logger.warning("Month %s: %d/%d constituents missing", month_year, skipped, len(constituents))
    return weighted_return
```

### 04.4 Upside / Downside Capture Ratios 🔒

- **Method:** geometric mean — Morningstar standard, more accurate than arithmetic for compounding
- UP months = benchmark > 0, DOWN months = benchmark < 0, zero months excluded
- Returns `None` not `0` when insufficient data — honest signal
- Stored as decimal: `1.187` = 118.7%

```python
# capture.py
def geometric_mean(returns):
    if not returns:
        return None
    cumulative = 1.0
    for r in returns:
        cumulative *= (1 + r)
    return cumulative ** (1 / len(returns)) - 1

def capture_ratios(fund_id, benchmark_id, session):
    monthly_fund      = get_fund_monthly_returns(fund_id, session)
    monthly_benchmark = get_benchmark_monthly_returns(benchmark_id, session)
    aligned    = [(f, b) for m, f in monthly_fund.items()
                  if (b := monthly_benchmark.get(m)) is not None]
    up_months  = [(f, b) for f, b in aligned if b > 0]
    down_months= [(f, b) for f, b in aligned if b < 0]

    upside   = (geometric_mean([f for f,b in up_months]) /
                geometric_mean([b for f,b in up_months])) if up_months else None
    downside = (geometric_mean([f for f,b in down_months]) /
                geometric_mean([b for f,b in down_months])) if down_months else None
    return upside, downside, len(monthly_fund) - len(aligned)
```

### 04.5 Metrics Caching Strategy 🔒
- Cache latest snapshot only — one row per fund in `metrics_cache`
- Invalidation: `max(nav_history.date) > metrics_cache.as_of_date` → recompute
- Historical date ranges compute on-the-fly from raw tables
- `calculator.py` order: benchmark reconstruction → returns → rolling → capture ratios → single transaction write
- `calculator.py` must explicitly write `months_skipped` (returned from capture.py) to metrics_cache
- Triggered automatically after each successful ingestion batch via `runner.py`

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
