"""
M3 — metrics calculator orchestrator.
Order per fund: benchmark reconstruction → returns → rolling → capture → single transaction write.
Run: python -m app.metrics.calculator
"""
import logging
from datetime import date, datetime
from typing import Optional

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.core.logging import setup_logging
from app.db.models import Fund, MetricsCache, NavHistory
from app.db.session import SessionLocal
from app.metrics.benchmark import populate_benchmark_monthly_returns
from app.metrics.capture import capture_ratios
from app.metrics.returns import benchmark_cagr, benchmark_return_1y, fund_cagr, return_1y
from app.metrics.rolling import rolling_12m_returns

logger = logging.getLogger(__name__)


def _needs_recompute(fund_id: int, as_of_date: date, session: Session) -> bool:
    """Return True if metrics_cache is missing or stale for this fund."""
    max_nav_date = (
        session.query(func.max(NavHistory.date)).filter_by(fund_id=fund_id).scalar()
    )
    if not max_nav_date:
        return False  # no NAV data yet — nothing to compute

    cache = (
        session.query(MetricsCache)
        .filter_by(fund_id=fund_id, as_of_date=as_of_date)
        .first()
    )
    return cache is None or max_nav_date > cache.as_of_date


def compute_and_cache_fund(fund: Fund, as_of_date: date, session: Session) -> None:
    """
    Compute all metrics for one fund and upsert into metrics_cache.
    All reads happen first; the write is a single delete+insert inside the
    caller's transaction — caller must commit.
    """
    fund_id = fund.id
    benchmark_id = fund.benchmark_id

    logger.info("Computing metrics for fund=%s as_of=%s", fund.slug, as_of_date)

    # Returns
    r1y = return_1y(fund_id, as_of_date, session)
    r3y = fund_cagr(fund_id, as_of_date, 3, session)
    r5y = fund_cagr(fund_id, as_of_date, 5, session)

    # Benchmark returns
    bm1y = benchmark_return_1y(benchmark_id, as_of_date, session)
    bm3y = benchmark_cagr(benchmark_id, as_of_date, 3, session)
    bm5y = benchmark_cagr(benchmark_id, as_of_date, 5, session)

    # Capture ratios
    upside, downside, months_skipped = capture_ratios(fund_id, benchmark_id, session)

    # Rolling 12-month series
    rolling = rolling_12m_returns(fund_id, benchmark_id, session)

    # Single transaction write — delete stale row then insert fresh
    session.query(MetricsCache).filter_by(fund_id=fund_id, as_of_date=as_of_date).delete()
    session.add(MetricsCache(
        fund_id=fund_id,
        computed_at=datetime.utcnow(),
        as_of_date=as_of_date,
        return_1y=r1y,
        return_3y=r3y,
        return_5y=r5y,
        benchmark_return_1y=bm1y,
        benchmark_return_3y=bm3y,
        benchmark_return_5y=bm5y,
        upside_capture=upside,
        downside_capture=downside,
        months_skipped=months_skipped,
        rolling_returns=rolling,
    ))

    logger.info(
        "Cached fund=%s: 1Y=%s 3Y=%s 5Y=%s up=%s dn=%s rolling=%d skipped=%d",
        fund.slug,
        f"{r1y:.4f}" if r1y is not None else "None",
        f"{r3y:.4f}" if r3y is not None else "None",
        f"{r5y:.4f}" if r5y is not None else "None",
        f"{upside:.3f}" if upside is not None else "None",
        f"{downside:.3f}" if downside is not None else "None",
        len(rolling),
        months_skipped,
    )


def run_all(db: Optional[Session] = None) -> None:
    """
    Recompute metrics for all active funds.
    Steps per fund:
        1. Reconstruct benchmark monthly returns (if any constituents are new)
        2. Compute all metrics in memory
        3. Write to metrics_cache in a single transaction
    """
    own_session = db is None
    if own_session:
        db = SessionLocal()

    try:
        as_of_date = date.today()
        funds = db.query(Fund).filter_by(is_active=True).all()

        for fund in funds:
            if not fund.benchmark_id:
                logger.warning("Fund %s has no benchmark_id — skipping", fund.slug)
                continue

            try:
                # Step 1: ensure benchmark_monthly_returns are populated
                written = populate_benchmark_monthly_returns(fund.benchmark_id, db)
                if written:
                    logger.info("Populated %d new benchmark monthly return rows", written)

                # Steps 2+3: compute and write in one transaction
                compute_and_cache_fund(fund, as_of_date, db)
                db.commit()

            except Exception:
                db.rollback()
                logger.exception("Failed to compute metrics for fund=%s", fund.slug)
                raise

    finally:
        if own_session:
            db.close()


def main() -> None:
    setup_logging()
    logger.info("Metrics calculator starting")
    run_all()
    logger.info("Metrics calculator complete")


if __name__ == "__main__":
    main()
