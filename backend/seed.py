"""
Seed script — runs at container startup (Step 2 of entrypoint.sh).

Static seed: always runs, idempotent (ON CONFLICT DO NOTHING).
Historical seed: runs once only when nav_history is empty.

MOCK DATA — replace with real data after running scripts/fetch_historical.py
"""
import logging
import os
from datetime import date, timedelta
from pathlib import Path

from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.constants import FUNDS, BENCHMARKS
from app.db.session import SessionLocal, engine
from app.db.models import Base, Benchmark, Fund, NavHistory, StockPrice, BenchmarkConstituent, BenchmarkMonthlyReturn

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Static seed data
# ---------------------------------------------------------------------------

BENCHMARK_ROWS = [
    {"index_name": "Nifty 100 TRI",        "index_code": "NIFTY100TRI",    "description": "Nifty 100 Total Return Index"},
    {"index_name": "Nifty Midcap 150 TRI",  "index_code": "NIFTYMID150TRI", "description": "Nifty Midcap 150 Total Return Index"},
    {"index_name": "Nifty 500 TRI",         "index_code": "NIFTY500TRI",    "description": "Nifty 500 Total Return Index"},
]

FUND_ROWS = [
    {
        "scheme_code":  FUNDS["mirae_large_cap"]["scheme_code"],
        "slug":         FUNDS["mirae_large_cap"]["slug"],
        "scheme_name":  "Mirae Asset Large Cap Fund - Direct Plan - Growth",
        "amc_name":     "Mirae Asset Investment Managers (India) Pvt. Ltd.",
        "category":     "Large Cap Fund",
        "plan_type":    "DIRECT GROWTH",
        "inception_date": date(2013, 1, 1),
        "benchmark_key": "nifty_100",
    },
    {
        "scheme_code":  FUNDS["nippon_growth"]["scheme_code"],
        "slug":         FUNDS["nippon_growth"]["slug"],
        "scheme_name":  "Nippon India Growth Fund - Direct Plan - Growth",
        "amc_name":     "Nippon Life India Asset Management Limited",
        "category":     "Mid Cap Fund",
        "plan_type":    "DIRECT GROWTH",
        "inception_date": date(2013, 1, 2),
        "benchmark_key": "nifty_midcap_150",
    },
    {
        "scheme_code":  FUNDS["ppfas_flexi"]["scheme_code"],
        "slug":         FUNDS["ppfas_flexi"]["slug"],
        "scheme_name":  "Parag Parikh Flexi Cap Fund - Direct Plan - Growth",
        "amc_name":     "PPFAS Asset Management Pvt. Ltd.",
        "category":     "Flexi Cap Fund",
        "plan_type":    "DIRECT GROWTH",
        "inception_date": date(2013, 5, 28),
        "benchmark_key": "nifty_500",
    },
]


def seed_static(db: Session) -> dict[str, int]:
    """Insert benchmarks and funds; return {slug: fund_id} mapping."""
    benchmark_id_map: dict[str, int] = {}

    for brow in BENCHMARK_ROWS:
        existing = db.query(Benchmark).filter_by(index_name=brow["index_name"]).first()
        if not existing:
            bm = Benchmark(**brow)
            db.add(bm)
            db.flush()
            benchmark_id_map[brow["index_name"]] = bm.id
        else:
            benchmark_id_map[brow["index_name"]] = existing.id

    fund_id_map: dict[str, int] = {}
    for frow in FUND_ROWS:
        frow = dict(frow)                              # copy — never mutate the module-level list
        bm_name = BENCHMARKS[frow.pop("benchmark_key")]
        bm_id = benchmark_id_map[bm_name]
        existing = db.query(Fund).filter_by(scheme_code=frow["scheme_code"]).first()
        if not existing:
            fund = Fund(**frow, benchmark_id=bm_id)
            db.add(fund)
            db.flush()
            fund_id_map[fund.slug] = fund.id
        else:
            fund_id_map[existing.slug] = existing.id

    db.commit()
    logger.info("Static seed complete: %d benchmarks, %d funds", len(BENCHMARK_ROWS), len(FUND_ROWS))
    return fund_id_map


# ---------------------------------------------------------------------------
# MOCK historical data — Jan–Mar 2024
# MOCK — replace with real data after running scripts/fetch_historical.py
# ---------------------------------------------------------------------------

def _business_days(start: date, end: date):
    """Yield business days between start and end inclusive."""
    d = start
    while d <= end:
        if d.weekday() < 5:  # Mon–Fri
            yield d
        d += timedelta(days=1)


# MOCK — realistic approximate NAVs for Jan–Mar 2024
MOCK_NAV_START = {
    "mirae-large-cap": 97.50,
    "nippon-growth":   360.00,
    "ppfas-flexi":     62.00,
}
MOCK_NAV_DRIFT = {   # daily drift (approx monthly ~2-3% gain period)
    "mirae-large-cap": 0.0012,
    "nippon-growth":   0.0018,
    "ppfas-flexi":     0.0015,
}

MOCK_PERIOD_START = date(2024, 1, 1)
MOCK_PERIOD_END   = date(2024, 3, 31)

# MOCK benchmark constituents — representative subset, weights normalised to sum ~1.0
MOCK_CONSTITUENTS = {
    "Nifty 100 TRI": [
        ("HDFCBANK",  "HDFC Bank Limited",          "Financial Services", 0.120000),
        ("RELIANCE",  "Reliance Industries Limited", "Energy",             0.100000),
        ("INFY",      "Infosys Limited",             "Information Technology", 0.080000),
        ("TCS",       "Tata Consultancy Services",   "Information Technology", 0.075000),
        ("ICICIBANK", "ICICI Bank Limited",          "Financial Services", 0.065000),
    ],
    "Nifty Midcap 150 TRI": [
        ("PERSISTENT", "Persistent Systems Limited",  "Information Technology", 0.025000),
        ("ZYDUSLIFE",  "Zydus Lifesciences Limited",  "Healthcare",             0.022000),
        ("FEDERALBNK", "Federal Bank Limited",        "Financial Services",     0.020000),
        ("ASTRAL",     "Astral Limited",              "Industrials",            0.018000),
        ("KPITTECH",   "KPIT Technologies Limited",   "Information Technology", 0.017000),
    ],
    "Nifty 500 TRI": [
        ("HDFCBANK",  "HDFC Bank Limited",            "Financial Services",     0.080000),
        ("RELIANCE",  "Reliance Industries Limited",  "Energy",                 0.065000),
        ("INFY",      "Infosys Limited",              "Information Technology", 0.050000),
        ("TCS",       "Tata Consultancy Services",    "Information Technology", 0.048000),
        ("ICICIBANK", "ICICI Bank Limited",           "Financial Services",     0.040000),
    ],
}

# MOCK stock prices — representative open prices with daily drift
MOCK_STOCK_START = {
    "HDFCBANK":   1600.00,
    "RELIANCE":   2400.00,
    "INFY":        1500.00,
    "TCS":         3800.00,
    "ICICIBANK":  1050.00,
    "PERSISTENT": 7500.00,
    "ZYDUSLIFE":   800.00,
    "FEDERALBNK":  155.00,
    "ASTRAL":     1850.00,
    "KPITTECH":    800.00,
}
MOCK_STOCK_DRIFT = {sym: 0.001 for sym in MOCK_STOCK_START}  # flat ~0.1%/day MOCK

# MOCK monthly benchmark returns (decimal, not percent)
MOCK_BMR = {
    "Nifty 100 TRI":       {date(2024, 1, 1): 0.024500, date(2024, 2, 1): 0.018200, date(2024, 3, 1): 0.031800},
    "Nifty Midcap 150 TRI":{date(2024, 1, 1): 0.034200, date(2024, 2, 1): 0.026700, date(2024, 3, 1): 0.041500},
    "Nifty 500 TRI":       {date(2024, 1, 1): 0.026100, date(2024, 2, 1): 0.019900, date(2024, 3, 1): 0.034600},
}


_RESTORED_TABLES = [
    "nav_history", "stock_prices", "benchmark_constituents",
    "benchmark_monthly_returns", "metrics_cache", "ai_explanations", "ingestion_log",
]


def _reset_sequences(db: Session) -> None:
    """
    pg_restore --data-only loads explicit id values via COPY, which does not advance
    each table's identity sequence. Without this, the next ORM insert (e.g. a same-day
    re-run of the AI workflow) would reuse an id already present in the restored data
    and fail on the primary key constraint.
    """
    from sqlalchemy import text
    for table in _RESTORED_TABLES:
        db.execute(text(
            f"SELECT setval(pg_get_serial_sequence('{table}', 'id'), "
            f"COALESCE((SELECT MAX(id) FROM {table}), 1))"
        ))
    db.commit()


def seed_historical(db: Session, fund_id_map: dict[str, int]) -> None:
    """
    Load real historical data from data/seed_historical.sql.gz if present (a pg_dump
    --data-only of nav_history/stock_prices/benchmark_constituents/benchmark_monthly_returns/
    metrics_cache/ai_explanations/ingestion_log from a fully-ingested dev database — see
    README). Falls back to 3 months of synthetic MOCK data if the dump is absent.
    """
    nav_count = db.query(NavHistory).count()
    if nav_count > 0:
        logger.info("nav_history already populated (%d rows) — skipping historical seed", nav_count)
        return

    sql_gz = Path(__file__).parent / "data" / "seed_historical.sql.gz"
    if sql_gz.exists():
        logger.info("Found seed_historical.sql.gz — loading real historical data via pg_restore")
        import subprocess
        db_url = settings.db_url  # postgresql://user:pass@host:port/dbname
        result = subprocess.run(
            ["pg_restore", "--no-owner", "--no-privileges", "-d", db_url, str(sql_gz)],
            capture_output=True, text=True
        )
        if result.returncode != 0:
            logger.warning("pg_restore warnings (may be benign): %s", result.stderr[:500])
        _reset_sequences(db)
        logger.info("Historical restore complete — real data loaded, sequences reset")
        return

    logger.warning(
        "seed_historical.sql.gz not found — inserting MOCK data (Jan–Mar 2024). "
        "Run scripts/fetch_historical.py to generate real data."
    )

    # --- NAV history (MOCK) ---
    for slug, fund_id in fund_id_map.items():
        nav = MOCK_NAV_START[slug]
        for d in _business_days(MOCK_PERIOD_START, MOCK_PERIOD_END):
            db.add(NavHistory(fund_id=fund_id, date=d, nav=round(nav, 4)))
            nav *= (1 + MOCK_NAV_DRIFT[slug])
    db.flush()
    logger.info("MOCK NAV history inserted")

    # --- Benchmark constituents (MOCK) ---
    benchmarks = {bm.index_name: bm.id for bm in db.query(Benchmark).all()}
    for month in [date(2024, 1, 1), date(2024, 2, 1), date(2024, 3, 1)]:
        for bm_name, constituents in MOCK_CONSTITUENTS.items():
            bm_id = benchmarks[bm_name]
            for symbol, company_name, industry, weight in constituents:
                db.add(BenchmarkConstituent(
                    benchmark_id=bm_id,
                    symbol=symbol,
                    company_name=company_name,
                    industry=industry,
                    weight=weight,
                    month_year=month,
                ))
    db.flush()
    logger.info("MOCK benchmark constituents inserted")

    # --- Stock prices (MOCK) ---
    for symbol, start_price in MOCK_STOCK_START.items():
        price = start_price
        for d in _business_days(MOCK_PERIOD_START, MOCK_PERIOD_END):
            db.add(StockPrice(symbol=symbol, series="EQ", date=d, close_price=round(price, 2)))
            price *= (1 + MOCK_STOCK_DRIFT[symbol])
    db.flush()
    logger.info("MOCK stock prices inserted")

    # --- Benchmark monthly returns (MOCK) ---
    for bm_name, monthly_map in MOCK_BMR.items():
        bm_id = benchmarks[bm_name]
        for month, ret in monthly_map.items():
            db.add(BenchmarkMonthlyReturn(
                benchmark_id=bm_id,
                month_year=month,
                monthly_return=ret,
            ))
    db.flush()
    logger.info("MOCK benchmark monthly returns inserted")

    db.commit()
    logger.info("MOCK historical seed complete — 3 months Jan–Mar 2024")


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s | %(levelname)s | %(message)s")
    db = SessionLocal()
    try:
        fund_id_map = seed_static(db)
        seed_historical(db, fund_id_map)
    finally:
        db.close()


if __name__ == "__main__":
    main()
