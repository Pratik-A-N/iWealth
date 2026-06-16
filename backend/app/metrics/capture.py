"""
M3 — upside/downside capture ratio computation.
Method: geometric mean (Morningstar standard) — more accurate than arithmetic for compounding.
"""
import logging
from datetime import date
from typing import Optional

from dateutil.relativedelta import relativedelta
from sqlalchemy.orm import Session

from app.db.models import BenchmarkMonthlyReturn, NavHistory

logger = logging.getLogger(__name__)


def geometric_mean(returns: list[float]) -> Optional[float]:
    """Geometric mean of a return series. Returns None for empty input."""
    if not returns:
        return None
    cumulative = 1.0
    for r in returns:
        cumulative *= (1 + r)
    return cumulative ** (1 / len(returns)) - 1


def get_fund_monthly_returns(fund_id: int, session: Session) -> dict[date, float]:
    """
    Map first-of-month → fund's monthly return for that month.
    Uses the last NAV date within each calendar month.
    Only consecutive month pairs are included (gaps are skipped).
    """
    nav_rows = (
        session.query(NavHistory)
        .filter_by(fund_id=fund_id)
        .order_by(NavHistory.date)
        .all()
    )

    # Last NAV within each month
    monthly_navs: dict[date, float] = {}
    for row in nav_rows:
        m = date(row.date.year, row.date.month, 1)
        monthly_navs[m] = float(row.nav)

    sorted_months = sorted(monthly_navs.keys())
    monthly_returns: dict[date, float] = {}
    for i in range(1, len(sorted_months)):
        cur = sorted_months[i]
        prev = sorted_months[i - 1]
        if cur == prev + relativedelta(months=1):
            monthly_returns[cur] = (monthly_navs[cur] / monthly_navs[prev]) - 1
    return monthly_returns


def get_benchmark_monthly_returns(
    benchmark_id: int, session: Session, source: str = "tri"
) -> dict[date, float]:
    """Map first-of-month → benchmark monthly return from the stored table."""
    rows = (
        session.query(BenchmarkMonthlyReturn)
        .filter_by(benchmark_id=benchmark_id, source=source)
        .all()
    )
    return {row.month_year: float(row.monthly_return) for row in rows}


def capture_ratios(
    fund_id: int,
    benchmark_id: int,
    session: Session,
) -> tuple[Optional[float], Optional[float], int]:
    """
    Compute upside and downside capture ratios using geometric mean (Morningstar standard).

    Returns:
        (upside_capture, downside_capture, months_skipped)
        - upside_capture:  None when no UP benchmark months exist
        - downside_capture: None when no DOWN benchmark months exist
        - months_skipped:   months in fund history with no matching benchmark data
    """
    monthly_fund = get_fund_monthly_returns(fund_id, session)
    monthly_benchmark = get_benchmark_monthly_returns(benchmark_id, session)

    aligned = [
        (f, b)
        for m, f in monthly_fund.items()
        if (b := monthly_benchmark.get(m)) is not None
    ]
    up_months = [(f, b) for f, b in aligned if b > 0]
    down_months = [(f, b) for f, b in aligned if b < 0]

    upside = (
        geometric_mean([f for f, b in up_months]) /
        geometric_mean([b for f, b in up_months])
        if up_months else None
    )
    downside = (
        geometric_mean([f for f, b in down_months]) /
        geometric_mean([b for f, b in down_months])
        if down_months else None
    )
    months_skipped = len(monthly_fund) - len(aligned)
    return upside, downside, months_skipped
