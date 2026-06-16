"""Tests for metrics/capture.py — upside/downside capture ratios."""
from datetime import date

import pytest
from dateutil.relativedelta import relativedelta

from app.db.models import Benchmark, BenchmarkMonthlyReturn, Fund, NavHistory
from app.metrics.capture import (
    capture_ratios,
    geometric_mean,
    get_benchmark_monthly_returns,
    get_fund_monthly_returns,
)


# ---------------------------------------------------------------------------
# geometric_mean
# ---------------------------------------------------------------------------

def test_geometric_mean_empty_returns_none():
    assert geometric_mean([]) is None


def test_geometric_mean_single_element():
    result = geometric_mean([0.05])
    assert abs(result - 0.05) < 1e-9


def test_geometric_mean_two_elements():
    result = geometric_mean([0.10, -0.10])
    expected = (1.10 * 0.90) ** (1 / 2) - 1
    assert abs(result - expected) < 1e-9


def test_geometric_mean_all_positive():
    result = geometric_mean([0.10, 0.20, 0.30])
    expected = (1.10 * 1.20 * 1.30) ** (1 / 3) - 1
    assert abs(result - expected) < 1e-9


def test_geometric_mean_zero_return():
    result = geometric_mean([0.10, 0.0, -0.10])
    expected = (1.10 * 1.0 * 0.90) ** (1 / 3) - 1
    assert abs(result - expected) < 1e-9


# ---------------------------------------------------------------------------
# get_fund_monthly_returns
# ---------------------------------------------------------------------------

def _mirae(db):
    return db.query(Fund).filter_by(slug="mirae-large-cap").first()

def _nifty100_id(db):
    return db.query(Benchmark).filter_by(index_name="Nifty 100 TRI").first().id


def test_get_fund_monthly_returns_basic(seeded_db):
    fund = _mirae(seeded_db)
    seeded_db.add(NavHistory(fund_id=fund.id, date=date(2024, 1, 31), nav=100.0))
    seeded_db.add(NavHistory(fund_id=fund.id, date=date(2024, 2, 29), nav=105.0))
    seeded_db.add(NavHistory(fund_id=fund.id, date=date(2024, 3, 28), nav=110.25))
    seeded_db.commit()

    returns = get_fund_monthly_returns(fund.id, seeded_db)
    assert date(2024, 2, 1) in returns
    assert date(2024, 3, 1) in returns
    assert abs(returns[date(2024, 2, 1)] - 0.05) < 1e-9
    assert abs(returns[date(2024, 3, 1)] - 0.05) < 1e-9


def test_get_fund_monthly_returns_uses_last_nav_in_month(seeded_db):
    fund = _mirae(seeded_db)
    # Two NAV dates in January — last one (Jan 31) should be used
    seeded_db.add(NavHistory(fund_id=fund.id, date=date(2024, 1, 15), nav=90.0))
    seeded_db.add(NavHistory(fund_id=fund.id, date=date(2024, 1, 31), nav=100.0))
    seeded_db.add(NavHistory(fund_id=fund.id, date=date(2024, 2, 29), nav=110.0))
    seeded_db.commit()

    returns = get_fund_monthly_returns(fund.id, seeded_db)
    assert date(2024, 2, 1) in returns
    assert abs(returns[date(2024, 2, 1)] - 0.10) < 1e-9  # 100→110


def test_get_fund_monthly_returns_skips_non_consecutive_months(seeded_db):
    fund = _mirae(seeded_db)
    # January and March — February is missing, so March return is skipped
    seeded_db.add(NavHistory(fund_id=fund.id, date=date(2024, 1, 31), nav=100.0))
    seeded_db.add(NavHistory(fund_id=fund.id, date=date(2024, 3, 28), nav=110.0))
    seeded_db.commit()

    returns = get_fund_monthly_returns(fund.id, seeded_db)
    assert date(2024, 3, 1) not in returns  # gap: Feb missing


def test_get_fund_monthly_returns_empty_when_no_nav(seeded_db):
    fund = _mirae(seeded_db)
    returns = get_fund_monthly_returns(fund.id, seeded_db)
    assert returns == {}


# ---------------------------------------------------------------------------
# get_benchmark_monthly_returns
# ---------------------------------------------------------------------------

def test_get_benchmark_monthly_returns_basic(seeded_db):
    bm_id = _nifty100_id(seeded_db)
    seeded_db.add(BenchmarkMonthlyReturn(benchmark_id=bm_id, month_year=date(2024, 1, 1), monthly_return=0.02))
    seeded_db.add(BenchmarkMonthlyReturn(benchmark_id=bm_id, month_year=date(2024, 2, 1), monthly_return=-0.01))
    seeded_db.commit()

    result = get_benchmark_monthly_returns(bm_id, seeded_db)
    assert abs(result[date(2024, 1, 1)] - 0.02) < 1e-9
    assert abs(result[date(2024, 2, 1)] - (-0.01)) < 1e-9


# ---------------------------------------------------------------------------
# capture_ratios
# ---------------------------------------------------------------------------

def test_capture_ratios_basic(seeded_db):
    """Fund outperforms in up month, underperforms in down month."""
    fund = _mirae(seeded_db)
    bm_id = _nifty100_id(seeded_db)

    # Fund NAV: Jan → Feb +12%, Feb → Mar -5%
    seeded_db.add(NavHistory(fund_id=fund.id, date=date(2024, 1, 31), nav=100.0))
    seeded_db.add(NavHistory(fund_id=fund.id, date=date(2024, 2, 29), nav=112.0))
    seeded_db.add(NavHistory(fund_id=fund.id, date=date(2024, 3, 28), nav=106.4))
    seeded_db.commit()

    # Benchmark: Feb +10%, Mar -4%
    seeded_db.add(BenchmarkMonthlyReturn(benchmark_id=bm_id, month_year=date(2024, 2, 1), monthly_return=0.10))
    seeded_db.add(BenchmarkMonthlyReturn(benchmark_id=bm_id, month_year=date(2024, 3, 1), monthly_return=-0.04))
    seeded_db.commit()

    upside, downside, skipped = capture_ratios(fund.id, bm_id, seeded_db)

    assert upside is not None
    assert downside is not None
    assert skipped == 0
    assert upside > 1.0   # fund gained more than benchmark in up month
    assert downside > 1.0  # fund lost more than benchmark in down month (bad)


def test_capture_ratios_no_up_months_returns_none_upside(seeded_db):
    fund = _mirae(seeded_db)
    bm_id = _nifty100_id(seeded_db)

    seeded_db.add(NavHistory(fund_id=fund.id, date=date(2024, 1, 31), nav=100.0))
    seeded_db.add(NavHistory(fund_id=fund.id, date=date(2024, 2, 29), nav=95.0))
    seeded_db.commit()

    seeded_db.add(BenchmarkMonthlyReturn(benchmark_id=bm_id, month_year=date(2024, 2, 1), monthly_return=-0.05))
    seeded_db.commit()

    upside, downside, skipped = capture_ratios(fund.id, bm_id, seeded_db)
    assert upside is None   # no up months
    assert downside is not None
    assert skipped == 0


def test_capture_ratios_no_down_months_returns_none_downside(seeded_db):
    fund = _mirae(seeded_db)
    bm_id = _nifty100_id(seeded_db)

    seeded_db.add(NavHistory(fund_id=fund.id, date=date(2024, 1, 31), nav=100.0))
    seeded_db.add(NavHistory(fund_id=fund.id, date=date(2024, 2, 29), nav=105.0))
    seeded_db.commit()

    seeded_db.add(BenchmarkMonthlyReturn(benchmark_id=bm_id, month_year=date(2024, 2, 1), monthly_return=0.05))
    seeded_db.commit()

    upside, downside, skipped = capture_ratios(fund.id, bm_id, seeded_db)
    assert upside is not None
    assert downside is None  # no down months
    assert skipped == 0


def test_capture_ratios_months_skipped_count(seeded_db):
    """Months where fund data exists but benchmark data is missing count as skipped."""
    fund = _mirae(seeded_db)
    bm_id = _nifty100_id(seeded_db)

    # 3 months of fund data
    seeded_db.add(NavHistory(fund_id=fund.id, date=date(2024, 1, 31), nav=100.0))
    seeded_db.add(NavHistory(fund_id=fund.id, date=date(2024, 2, 29), nav=105.0))
    seeded_db.add(NavHistory(fund_id=fund.id, date=date(2024, 3, 28), nav=110.0))
    seeded_db.commit()

    # Only 1 month of benchmark data (Feb only)
    seeded_db.add(BenchmarkMonthlyReturn(benchmark_id=bm_id, month_year=date(2024, 2, 1), monthly_return=0.04))
    seeded_db.commit()

    upside, downside, skipped = capture_ratios(fund.id, bm_id, seeded_db)
    assert skipped == 1  # Mar fund return has no benchmark match


def test_capture_ratios_no_nav_data(seeded_db):
    fund = _mirae(seeded_db)
    bm_id = _nifty100_id(seeded_db)

    upside, downside, skipped = capture_ratios(fund.id, bm_id, seeded_db)
    assert upside is None
    assert downside is None
    assert skipped == 0


def test_capture_ratios_geometric_mean_correctness(seeded_db):
    """Verify geometric mean is used, not arithmetic mean."""
    fund = _mirae(seeded_db)
    bm_id = _nifty100_id(seeded_db)

    # Two up months
    seeded_db.add(NavHistory(fund_id=fund.id, date=date(2024, 1, 31), nav=100.0))
    seeded_db.add(NavHistory(fund_id=fund.id, date=date(2024, 2, 29), nav=110.0))  # +10%
    seeded_db.add(NavHistory(fund_id=fund.id, date=date(2024, 3, 28), nav=121.0))  # +10%
    seeded_db.commit()

    seeded_db.add(BenchmarkMonthlyReturn(benchmark_id=bm_id, month_year=date(2024, 2, 1), monthly_return=0.05))
    seeded_db.add(BenchmarkMonthlyReturn(benchmark_id=bm_id, month_year=date(2024, 3, 1), monthly_return=0.05))
    seeded_db.commit()

    upside, downside, skipped = capture_ratios(fund.id, bm_id, seeded_db)

    # geometric_mean([0.10, 0.10]) = (1.10 * 1.10)^(1/2) - 1 = 0.10
    # geometric_mean([0.05, 0.05]) = 0.05
    # upside = 0.10 / 0.05 = 2.0
    assert upside is not None
    assert abs(upside - 2.0) < 1e-9
