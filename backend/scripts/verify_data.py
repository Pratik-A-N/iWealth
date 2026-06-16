"""
Sanity check: row counts and date ranges per table.
Run: python backend/scripts/verify_data.py
"""
import sys
import os

# Allow running from repo root or backend/
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from app.db.session import SessionLocal
from app.db.models import (
    Benchmark, Fund, NavHistory, StockPrice,
    BenchmarkConstituent, BenchmarkMonthlyReturn,
    MetricsCache, AIExplanation, IngestionLog,
)

REQUIRED_BENCHMARKS = 3
REQUIRED_FUNDS = 3


def check(label: str, actual: int, minimum: int, exact: bool = False) -> bool:
    ok = (actual == minimum) if exact else (actual >= minimum)
    status = "OK" if ok else "FAIL"
    print(f"  [{status}] {label}: {actual} rows (expected {'exactly' if exact else 'at least'} {minimum})")
    return ok


def main() -> None:
    db = SessionLocal()
    failures = 0
    try:
        print("\n=== iWealth data verification ===\n")

        # Static tables — exact counts required
        failures += 0 if check("benchmarks", db.query(Benchmark).count(), REQUIRED_BENCHMARKS, exact=True) else 1
        failures += 0 if check("funds",      db.query(Fund).count(),      REQUIRED_FUNDS,      exact=True) else 1

        # Historical tables — at least 1 row required
        for Model, label in [
            (NavHistory,             "nav_history"),
            (StockPrice,             "stock_prices"),
            (BenchmarkConstituent,   "benchmark_constituents"),
            (BenchmarkMonthlyReturn, "benchmark_monthly_returns"),
        ]:
            failures += 0 if check(label, db.query(Model).count(), 1) else 1

        # Date ranges for nav_history
        from sqlalchemy import func
        result = db.query(
            func.min(NavHistory.date), func.max(NavHistory.date)
        ).first()
        if result and result[0]:
            print(f"  [INFO] nav_history date range: {result[0]} → {result[1]}")
        else:
            print("  [WARN] nav_history is empty — no date range available")

        # Metrics / AI tables — zero rows is OK at M1 (populated in M3/M5)
        print(f"  [INFO] metrics_cache rows: {db.query(MetricsCache).count()} (populated in M3)")
        print(f"  [INFO] ai_explanations rows: {db.query(AIExplanation).count()} (populated in M5)")
        print(f"  [INFO] ingestion_log rows: {db.query(IngestionLog).count()} (populated in M2)")

        print()
        if failures == 0:
            print("All checks passed.")
        else:
            print(f"{failures} check(s) FAILED.")
            sys.exit(1)

    finally:
        db.close()


if __name__ == "__main__":
    main()
