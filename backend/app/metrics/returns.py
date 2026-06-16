"""
M3 — 1Y/3Y/5Y absolute return + CAGR for fund and benchmark.
"""
import logging
from datetime import date, timedelta
from typing import Optional

from dateutil.relativedelta import relativedelta
from sqlalchemy.orm import Session

from app.db.models import BenchmarkMonthlyReturn, NavHistory

logger = logging.getLogger(__name__)


class InsufficientHistoryError(Exception):
    pass


def get_nearest_nav(fund_id: int, target_date: date, session: Session) -> float:
    """Walk backwards up to 7 days to find the nearest trading-day NAV (SEBI standard)."""
    for days_back in range(7):
        check_date = target_date - timedelta(days=days_back)
        row = session.query(NavHistory).filter_by(fund_id=fund_id, date=check_date).first()
        if row:
            return float(row.nav)
    raise InsufficientHistoryError(
        f"No NAV found within 7 days of {target_date} for fund_id={fund_id}"
    )


def return_1y(fund_id: int, as_of_date: date, session: Session) -> Optional[float]:
    """Absolute 1-year return. Returns None if insufficient history."""
    try:
        end_nav = get_nearest_nav(fund_id, as_of_date, session)
        start_nav = get_nearest_nav(fund_id, as_of_date - relativedelta(years=1), session)
    except InsufficientHistoryError:
        return None
    return (end_nav - start_nav) / start_nav


def fund_cagr(
    fund_id: int, as_of_date: date, years: int, session: Session
) -> Optional[float]:
    """CAGR for fund over `years` trailing years. Returns None if insufficient history."""
    end_date = as_of_date
    start_date = as_of_date - relativedelta(years=years)
    actual_years = (end_date - start_date).days / 365.25
    try:
        end_nav = get_nearest_nav(fund_id, end_date, session)
        start_nav = get_nearest_nav(fund_id, start_date, session)
    except InsufficientHistoryError:
        return None
    return (end_nav / start_nav) ** (1 / actual_years) - 1


def benchmark_return_1y(
    benchmark_id: int, as_of_date: date, session: Session
) -> Optional[float]:
    """Absolute 1-year benchmark return by compounding stored monthly returns."""
    start_date = as_of_date - relativedelta(years=1)
    start_month = date(start_date.year, start_date.month, 1)
    end_month = date(as_of_date.year, as_of_date.month, 1)

    rows = session.query(BenchmarkMonthlyReturn).filter(
        BenchmarkMonthlyReturn.benchmark_id == benchmark_id,
        BenchmarkMonthlyReturn.month_year >= start_month,
        BenchmarkMonthlyReturn.month_year <= end_month,
        BenchmarkMonthlyReturn.source == "tri",
    ).all()
    if not rows:
        return None
    cumulative = 1.0
    for row in rows:
        cumulative *= (1 + float(row.monthly_return))
    return cumulative - 1


def benchmark_cagr(
    benchmark_id: int, as_of_date: date, years: int, session: Session
) -> Optional[float]:
    """CAGR for benchmark over `years` trailing years by compounding monthly returns."""
    start_date = as_of_date - relativedelta(years=years)
    end_date = as_of_date
    actual_years = (end_date - start_date).days / 365.25

    start_month = date(start_date.year, start_date.month, 1)
    end_month = date(end_date.year, end_date.month, 1)

    rows = session.query(BenchmarkMonthlyReturn).filter(
        BenchmarkMonthlyReturn.benchmark_id == benchmark_id,
        BenchmarkMonthlyReturn.month_year >= start_month,
        BenchmarkMonthlyReturn.month_year <= end_month,
        BenchmarkMonthlyReturn.source == "tri",
    ).all()
    if not rows:
        return None
    cumulative = 1.0
    for row in rows:
        cumulative *= (1 + float(row.monthly_return))
    return cumulative ** (1 / actual_years) - 1
