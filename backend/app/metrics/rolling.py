"""
M3 — rolling 12-month return series (fund + benchmark).
Produces the JSONB array stored in metrics_cache.rolling_returns.
"""
import logging
from datetime import date
from typing import Optional

from dateutil.relativedelta import relativedelta
from sqlalchemy.orm import Session

from app.db.models import NavHistory
from app.metrics.benchmark import benchmark_period_return

logger = logging.getLogger(__name__)


def rolling_12m_returns(
    fund_id: int, benchmark_id: int, session: Session
) -> list[dict]:
    """
    For every month in NAV history compute the 12-month absolute return ending that month.
    Returns list of {month, fund, benchmark} dicts for JSONB storage.
    Both fund and benchmark are included per point — always charted together.
    Months where benchmark data is missing are silently skipped.
    """
    nav_rows = (
        session.query(NavHistory)
        .filter_by(fund_id=fund_id)
        .order_by(NavHistory.date)
        .all()
    )

    # Build month → last NAV of that month (latest date within the month wins)
    monthly_navs: dict[date, float] = {}
    for row in nav_rows:
        m = date(row.date.year, row.date.month, 1)
        monthly_navs[m] = float(row.nav)

    results = []
    for end_month in sorted(monthly_navs.keys()):
        start_month = end_month - relativedelta(years=1)
        if start_month not in monthly_navs:
            continue
        fund_return = (monthly_navs[end_month] / monthly_navs[start_month]) - 1
        bench_return = benchmark_period_return(benchmark_id, start_month, end_month, session)
        if bench_return is None:
            continue
        results.append({
            "month": end_month.isoformat(),
            "fund": round(fund_return, 6),
            "benchmark": round(bench_return, 6),
        })

    return results
