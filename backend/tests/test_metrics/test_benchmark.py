"""Tests for metrics/benchmark.py — monthly return reconstruction."""
from datetime import date

import pytest
from app.db.models import Benchmark, BenchmarkConstituent, BenchmarkMonthlyReturn, StockPrice
from app.metrics.benchmark import (
    benchmark_period_return,
    last_trading_day,
    populate_benchmark_monthly_returns,
    reconstruct_benchmark_monthly_return,
)


# ---------------------------------------------------------------------------
# last_trading_day
# ---------------------------------------------------------------------------

def test_last_trading_day_returns_max_date(seeded_db):
    seeded_db.add(StockPrice(symbol="RELIANCE", series="EQ", date=date(2024, 1, 10), close_price=2400))
    seeded_db.add(StockPrice(symbol="RELIANCE", series="EQ", date=date(2024, 1, 25), close_price=2600))
    seeded_db.add(StockPrice(symbol="RELIANCE", series="EQ", date=date(2024, 1, 15), close_price=2500))
    seeded_db.commit()

    assert last_trading_day(2024, 1, seeded_db) == date(2024, 1, 25)


def test_last_trading_day_no_data_returns_none(seeded_db):
    assert last_trading_day(2024, 1, seeded_db) is None


def test_last_trading_day_excludes_other_months(seeded_db):
    seeded_db.add(StockPrice(symbol="RELIANCE", series="EQ", date=date(2024, 1, 31), close_price=100))
    seeded_db.add(StockPrice(symbol="RELIANCE", series="EQ", date=date(2024, 2, 1), close_price=200))
    seeded_db.commit()

    result = last_trading_day(2024, 1, seeded_db)
    assert result == date(2024, 1, 31)


# ---------------------------------------------------------------------------
# reconstruct_benchmark_monthly_return
# ---------------------------------------------------------------------------

def _nifty100_id(db):
    return db.query(Benchmark).filter_by(index_name="Nifty 100 TRI").first().id


def test_reconstruct_no_constituents_returns_none(seeded_db):
    result = reconstruct_benchmark_monthly_return(_nifty100_id(seeded_db), date(2024, 1, 1), seeded_db)
    assert result is None


def test_reconstruct_single_constituent_equal_weights(seeded_db):
    bm_id = _nifty100_id(seeded_db)
    month = date(2024, 2, 1)

    seeded_db.add(BenchmarkConstituent(
        benchmark_id=bm_id, symbol="RELIANCE", company_name="Reliance", weight=1.0, month_year=month,
    ))
    # prev month last day = Jan 31, current month last day = Feb 29
    seeded_db.add(StockPrice(symbol="RELIANCE", series="EQ", date=date(2024, 1, 31), close_price=1000))
    seeded_db.add(StockPrice(symbol="RELIANCE", series="EQ", date=date(2024, 2, 29), close_price=1100))
    seeded_db.commit()

    result = reconstruct_benchmark_monthly_return(bm_id, month, seeded_db)
    assert result is not None
    assert abs(result - 0.10) < 1e-9  # 10% return


def test_reconstruct_two_constituents_weighted(seeded_db):
    bm_id = _nifty100_id(seeded_db)
    month = date(2024, 3, 1)

    seeded_db.add(BenchmarkConstituent(
        benchmark_id=bm_id, symbol="HDFCBANK", company_name="HDFC Bank", weight=0.6, month_year=month,
    ))
    seeded_db.add(BenchmarkConstituent(
        benchmark_id=bm_id, symbol="INFY", company_name="Infosys", weight=0.4, month_year=month,
    ))
    # Feb last day (start) and Mar last day (end)
    seeded_db.add(StockPrice(symbol="HDFCBANK", series="EQ", date=date(2024, 2, 29), close_price=1500))
    seeded_db.add(StockPrice(symbol="HDFCBANK", series="EQ", date=date(2024, 3, 28), close_price=1575))  # +5%
    seeded_db.add(StockPrice(symbol="INFY", series="EQ", date=date(2024, 2, 29), close_price=1800))
    seeded_db.add(StockPrice(symbol="INFY", series="EQ", date=date(2024, 3, 28), close_price=1908))  # +6%
    seeded_db.commit()

    result = reconstruct_benchmark_monthly_return(bm_id, month, seeded_db)
    expected = 0.6 * 0.05 + 0.4 * 0.06  # 5.4%
    assert result is not None
    assert abs(result - expected) < 1e-9


def test_reconstruct_missing_stock_price_skipped(seeded_db):
    bm_id = _nifty100_id(seeded_db)
    month = date(2024, 4, 1)

    seeded_db.add(BenchmarkConstituent(
        benchmark_id=bm_id, symbol="RELIANCE", weight=0.5, month_year=month,
    ))
    seeded_db.add(BenchmarkConstituent(
        benchmark_id=bm_id, symbol="INFY", weight=0.5, month_year=month,
    ))
    # Only RELIANCE has stock prices — INFY is missing
    seeded_db.add(StockPrice(symbol="RELIANCE", series="EQ", date=date(2024, 3, 28), close_price=1000))
    seeded_db.add(StockPrice(symbol="RELIANCE", series="EQ", date=date(2024, 4, 30), close_price=1050))
    seeded_db.commit()

    # Result is non-None but only includes RELIANCE's contribution
    result = reconstruct_benchmark_monthly_return(bm_id, month, seeded_db)
    assert result is not None
    assert abs(result - 0.025) < 1e-9  # 0.5 * 5%


def test_reconstruct_no_stock_prices_returns_none(seeded_db):
    bm_id = _nifty100_id(seeded_db)
    month = date(2024, 5, 1)

    seeded_db.add(BenchmarkConstituent(
        benchmark_id=bm_id, symbol="RELIANCE", weight=1.0, month_year=month,
    ))
    seeded_db.commit()

    result = reconstruct_benchmark_monthly_return(bm_id, month, seeded_db)
    # No stock prices at all → last_trading_day returns None → result is None
    assert result is None


# ---------------------------------------------------------------------------
# benchmark_period_return
# ---------------------------------------------------------------------------

def test_benchmark_period_return_no_data(seeded_db):
    bm_id = _nifty100_id(seeded_db)
    result = benchmark_period_return(bm_id, date(2024, 1, 1), date(2024, 3, 1), seeded_db)
    assert result is None


def test_benchmark_period_return_single_month(seeded_db):
    bm_id = _nifty100_id(seeded_db)
    seeded_db.add(BenchmarkMonthlyReturn(benchmark_id=bm_id, month_year=date(2024, 1, 1), monthly_return=0.03))
    seeded_db.commit()

    result = benchmark_period_return(bm_id, date(2024, 1, 1), date(2024, 1, 1), seeded_db)
    assert result is not None
    assert abs(result - 0.03) < 1e-9


def test_benchmark_period_return_compounding(seeded_db):
    bm_id = _nifty100_id(seeded_db)
    seeded_db.add(BenchmarkMonthlyReturn(benchmark_id=bm_id, month_year=date(2024, 1, 1), monthly_return=0.02))
    seeded_db.add(BenchmarkMonthlyReturn(benchmark_id=bm_id, month_year=date(2024, 2, 1), monthly_return=0.03))
    seeded_db.add(BenchmarkMonthlyReturn(benchmark_id=bm_id, month_year=date(2024, 3, 1), monthly_return=-0.01))
    seeded_db.commit()

    result = benchmark_period_return(bm_id, date(2024, 1, 1), date(2024, 3, 1), seeded_db)
    expected = (1.02 * 1.03 * 0.99) - 1
    assert result is not None
    assert abs(result - expected) < 1e-9


# ---------------------------------------------------------------------------
# populate_benchmark_monthly_returns
# ---------------------------------------------------------------------------

def test_populate_writes_new_rows(seeded_db):
    bm_id = _nifty100_id(seeded_db)
    month = date(2024, 2, 1)

    seeded_db.add(BenchmarkConstituent(
        benchmark_id=bm_id, symbol="RELIANCE", weight=1.0, month_year=month,
    ))
    seeded_db.add(StockPrice(symbol="RELIANCE", series="EQ", date=date(2024, 1, 31), close_price=1000))
    seeded_db.add(StockPrice(symbol="RELIANCE", series="EQ", date=date(2024, 2, 29), close_price=1050))
    seeded_db.commit()

    written = populate_benchmark_monthly_returns(bm_id, seeded_db)
    assert written == 1

    row = seeded_db.query(BenchmarkMonthlyReturn).filter_by(
        benchmark_id=bm_id, month_year=month
    ).first()
    assert row is not None
    assert abs(float(row.monthly_return) - 0.05) < 1e-9


def test_populate_skips_existing_rows(seeded_db):
    bm_id = _nifty100_id(seeded_db)
    month = date(2024, 2, 1)

    seeded_db.add(BenchmarkConstituent(
        benchmark_id=bm_id, symbol="RELIANCE", weight=1.0, month_year=month,
    ))
    seeded_db.add(BenchmarkMonthlyReturn(
        benchmark_id=bm_id, month_year=month, monthly_return=0.99,
    ))
    seeded_db.commit()

    written = populate_benchmark_monthly_returns(bm_id, seeded_db)
    assert written == 0  # already present — not overwritten
