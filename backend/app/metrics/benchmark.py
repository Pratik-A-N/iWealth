"""
M3 — benchmark monthly return reconstruction.
Formula: Σ(constituent_weight × stock_monthly_return) for all constituents in a month.
"""
import logging
from datetime import date
from typing import Optional

from dateutil.relativedelta import relativedelta
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.db.models import BenchmarkConstituent, BenchmarkMonthlyReturn, StockPrice

logger = logging.getLogger(__name__)


def last_trading_day(year: int, month: int, session: Session) -> Optional[date]:
    """Return the last date present in stock_prices for the given year/month."""
    month_start = date(year, month, 1)
    month_end = month_start + relativedelta(months=1)
    result = session.query(func.max(StockPrice.date)).filter(
        StockPrice.date >= month_start,
        StockPrice.date < month_end,
    ).scalar()
    return result


def get_stock_price(symbol: str, target_date: date, session: Session) -> Optional[float]:
    row = session.query(StockPrice).filter_by(symbol=symbol, date=target_date).first()
    return float(row.close_price) if row else None


def reconstruct_benchmark_monthly_return(
    benchmark_id: int,
    month_year: date,   # first of month
    session: Session,
) -> Optional[float]:
    """
    Reconstruct one month's benchmark return from constituent weights × stock returns.
    Returns None (not 0.0) if no constituent data is available.
    """
    constituents = session.query(BenchmarkConstituent).filter_by(
        benchmark_id=benchmark_id, month_year=month_year
    ).all()
    if not constituents:
        return None

    end_date = last_trading_day(month_year.year, month_year.month, session)
    prev_month = month_year - relativedelta(months=1)
    start_date = last_trading_day(prev_month.year, prev_month.month, session)
    if not end_date or not start_date:
        return None

    weighted_return, skipped = 0.0, 0
    for c in constituents:
        end_p = get_stock_price(c.symbol, end_date, session)
        start_p = get_stock_price(c.symbol, start_date, session)
        if not end_p or not start_p:
            skipped += 1
            continue
        weighted_return += float(c.weight) * ((end_p - start_p) / start_p)

    if skipped > len(constituents) * 0.1:
        logger.warning(
            "Month %s benchmark_id=%d: %d/%d constituents missing",
            month_year, benchmark_id, skipped, len(constituents),
        )
    return weighted_return


def benchmark_period_return(
    benchmark_id: int,
    start_month: date,
    end_month: date,
    session: Session,
    source: str = "tri",
) -> Optional[float]:
    """
    Compound stored monthly returns from start_month to end_month inclusive.
    Returns absolute cumulative return (not annualised). None if no data.
    """
    rows = session.query(BenchmarkMonthlyReturn).filter(
        BenchmarkMonthlyReturn.benchmark_id == benchmark_id,
        BenchmarkMonthlyReturn.month_year >= start_month,
        BenchmarkMonthlyReturn.month_year <= end_month,
        BenchmarkMonthlyReturn.source == source,
    ).all()
    if not rows:
        return None
    cumulative = 1.0
    for row in rows:
        cumulative *= (1 + float(row.monthly_return))
    return cumulative - 1


def populate_benchmark_monthly_returns(
    benchmark_id: int,
    session: Session,
    source: str = "mcwb",
) -> int:
    """
    Reconstruct and store any missing monthly returns for a benchmark using
    constituent weights × stock prices (MCWB reconstruction path).
    Stored with source='mcwb' to distinguish from TRI-sourced rows.
    Returns the count of new rows written. Idempotent.
    """
    months = (
        session.query(BenchmarkConstituent.month_year)
        .filter_by(benchmark_id=benchmark_id)
        .distinct()
        .order_by(BenchmarkConstituent.month_year)
        .all()
    )

    written = 0
    for (month_year,) in months:
        existing = session.query(BenchmarkMonthlyReturn).filter_by(
            benchmark_id=benchmark_id, month_year=month_year, source=source
        ).first()
        if existing:
            continue

        value = reconstruct_benchmark_monthly_return(benchmark_id, month_year, session)
        if value is not None:
            session.add(BenchmarkMonthlyReturn(
                benchmark_id=benchmark_id,
                month_year=month_year,
                monthly_return=value,
                source=source,
            ))
            written += 1

    if written:
        session.flush()
    return written
