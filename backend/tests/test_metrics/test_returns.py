"""Tests for metrics/returns.py — 1Y/3Y/5Y absolute return + CAGR."""
from datetime import date

import pytest
from dateutil.relativedelta import relativedelta

from app.db.models import Benchmark, BenchmarkMonthlyReturn, Fund, NavHistory
from app.metrics.returns import (
    InsufficientHistoryError,
    benchmark_cagr,
    benchmark_return_1y,
    fund_cagr,
    get_nearest_nav,
    return_1y,
)


# ---------------------------------------------------------------------------
# get_nearest_nav
# ---------------------------------------------------------------------------

def _mirae(db):
    return db.query(Fund).filter_by(slug="mirae-large-cap").first()

def _nifty100_id(db):
    return db.query(Benchmark).filter_by(index_name="Nifty 100 TRI").first().id


def test_get_nearest_nav_exact_date(seeded_db):
    fund = _mirae(seeded_db)
    seeded_db.add(NavHistory(fund_id=fund.id, date=date(2024, 6, 14), nav=100.0))
    seeded_db.commit()

    nav = get_nearest_nav(fund.id, date(2024, 6, 14), seeded_db)
    assert nav == 100.0


def test_get_nearest_nav_walks_back_up_to_6_days(seeded_db):
    fund = _mirae(seeded_db)
    seeded_db.add(NavHistory(fund_id=fund.id, date=date(2024, 6, 12), nav=98.5))
    seeded_db.commit()

    # June 14 has no NAV; should find June 12 (2 days back)
    nav = get_nearest_nav(fund.id, date(2024, 6, 14), seeded_db)
    assert nav == 98.5


def test_get_nearest_nav_raises_beyond_7_days(seeded_db):
    fund = _mirae(seeded_db)
    seeded_db.add(NavHistory(fund_id=fund.id, date=date(2024, 6, 6), nav=97.0))  # 8 days back
    seeded_db.commit()

    with pytest.raises(InsufficientHistoryError):
        get_nearest_nav(fund.id, date(2024, 6, 14), seeded_db)


def test_get_nearest_nav_prefers_closest(seeded_db):
    fund = _mirae(seeded_db)
    seeded_db.add(NavHistory(fund_id=fund.id, date=date(2024, 6, 13), nav=50.0))
    seeded_db.add(NavHistory(fund_id=fund.id, date=date(2024, 6, 10), nav=40.0))
    seeded_db.commit()

    nav = get_nearest_nav(fund.id, date(2024, 6, 14), seeded_db)
    assert nav == 50.0  # June 13 is closer


# ---------------------------------------------------------------------------
# return_1y
# ---------------------------------------------------------------------------

def test_return_1y_basic(seeded_db):
    fund = _mirae(seeded_db)
    as_of = date(2024, 6, 14)
    year_ago = as_of - relativedelta(years=1)

    seeded_db.add(NavHistory(fund_id=fund.id, date=as_of, nav=120.0))
    seeded_db.add(NavHistory(fund_id=fund.id, date=year_ago, nav=100.0))
    seeded_db.commit()

    r = return_1y(fund.id, as_of, seeded_db)
    assert r is not None
    assert abs(r - 0.20) < 1e-9  # 20% gain


def test_return_1y_negative_return(seeded_db):
    fund = _mirae(seeded_db)
    as_of = date(2024, 6, 14)
    year_ago = as_of - relativedelta(years=1)

    seeded_db.add(NavHistory(fund_id=fund.id, date=as_of, nav=80.0))
    seeded_db.add(NavHistory(fund_id=fund.id, date=year_ago, nav=100.0))
    seeded_db.commit()

    r = return_1y(fund.id, as_of, seeded_db)
    assert r is not None
    assert abs(r - (-0.20)) < 1e-9  # 20% loss


def test_return_1y_returns_none_when_no_history(seeded_db):
    fund = _mirae(seeded_db)
    seeded_db.add(NavHistory(fund_id=fund.id, date=date(2024, 6, 14), nav=120.0))
    seeded_db.commit()

    result = return_1y(fund.id, date(2024, 6, 14), seeded_db)
    assert result is None  # no start NAV


# ---------------------------------------------------------------------------
# fund_cagr
# ---------------------------------------------------------------------------

def test_fund_cagr_3y_approximately_correct(seeded_db):
    fund = _mirae(seeded_db)
    as_of = date(2024, 6, 14)
    start = as_of - relativedelta(years=3)

    # 10% CAGR: 100 × 1.10^3 ≈ 133.1
    seeded_db.add(NavHistory(fund_id=fund.id, date=as_of, nav=133.10))
    seeded_db.add(NavHistory(fund_id=fund.id, date=start, nav=100.0))
    seeded_db.commit()

    r = fund_cagr(fund.id, as_of, 3, seeded_db)
    assert r is not None
    assert abs(r - 0.10) < 0.01  # within 1% of expected


def test_fund_cagr_returns_none_when_no_history(seeded_db):
    fund = _mirae(seeded_db)
    seeded_db.add(NavHistory(fund_id=fund.id, date=date(2024, 6, 14), nav=100.0))
    seeded_db.commit()

    result = fund_cagr(fund.id, date(2024, 6, 14), 3, seeded_db)
    assert result is None


def test_fund_cagr_uses_actual_days_not_integer_years(seeded_db):
    """Verify actual_years = days/365.25 is used (not integer 3)."""
    fund = _mirae(seeded_db)
    as_of = date(2024, 6, 14)
    start = as_of - relativedelta(years=3)
    actual_years = (as_of - start).days / 365.25

    seeded_db.add(NavHistory(fund_id=fund.id, date=as_of, nav=150.0))
    seeded_db.add(NavHistory(fund_id=fund.id, date=start, nav=100.0))
    seeded_db.commit()

    r = fund_cagr(fund.id, as_of, 3, seeded_db)
    expected = (150.0 / 100.0) ** (1 / actual_years) - 1
    assert r is not None
    assert abs(r - expected) < 1e-9


# ---------------------------------------------------------------------------
# benchmark_return_1y
# ---------------------------------------------------------------------------

def test_benchmark_return_1y_compounding(seeded_db):
    bm_id = _nifty100_id(seeded_db)
    as_of = date(2024, 6, 1)
    start = as_of - relativedelta(years=1)

    # Add 13 monthly returns of 1% each (start_month through end_month inclusive)
    m = date(start.year, start.month, 1)
    for _ in range(13):
        seeded_db.add(BenchmarkMonthlyReturn(
            benchmark_id=bm_id, month_year=m, monthly_return=0.01
        ))
        m += relativedelta(months=1)
    seeded_db.commit()

    r = benchmark_return_1y(bm_id, as_of, seeded_db)
    assert r is not None
    assert r > 0


def test_benchmark_return_1y_returns_none_no_data(seeded_db):
    bm_id = _nifty100_id(seeded_db)
    result = benchmark_return_1y(bm_id, date(2024, 6, 1), seeded_db)
    assert result is None


# ---------------------------------------------------------------------------
# benchmark_cagr
# ---------------------------------------------------------------------------

def test_benchmark_cagr_positive(seeded_db):
    bm_id = _nifty100_id(seeded_db)
    as_of = date(2024, 6, 1)
    start = as_of - relativedelta(years=3)

    # ~10% CAGR over 3 years: 1% per month × 37 months ≈ 1.01^37 - 1 ≈ 44%
    m = date(start.year, start.month, 1)
    for _ in range(37):
        seeded_db.add(BenchmarkMonthlyReturn(
            benchmark_id=bm_id, month_year=m, monthly_return=0.01
        ))
        m += relativedelta(months=1)
    seeded_db.commit()

    r = benchmark_cagr(bm_id, as_of, 3, seeded_db)
    assert r is not None
    assert r > 0  # positive CAGR


def test_benchmark_cagr_returns_none_no_data(seeded_db):
    bm_id = _nifty100_id(seeded_db)
    result = benchmark_cagr(bm_id, date(2024, 6, 1), 3, seeded_db)
    assert result is None
