"""
Ingestion runner — orchestrates AMFI, Bhavcopy, and MCWB pipelines.
Run: python -m app.ingestion.runner   (from backend/)

Incremental refresh logic:
  Step 1 — AMFI NAV (daily, for all 3 funds)
  Step 2 — NSE Bhavcopy (daily stock prices)
  Step 3 — MCWB constituents (monthly, only if current month not yet fetched)
  Step 4 — Recompute metrics (M3, stub until implemented)
  Step 5 — Regenerate AI explanation (M5, stub until implemented)
"""
import logging
from datetime import date, timedelta
from typing import Optional

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.core.constants import FUNDS
from app.core.logging import setup_logging
from app.db.models import Fund, IngestionLog, MetricsCache, AIExplanation
from app.db.session import SessionLocal
from app.ingestion.amfi import fetch_amfi_nav
from app.ingestion.bhavcopy import fetch_bhavcopy_range
from app.ingestion.mcwb import fetch_mcwb_month

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# ingestion_log query helpers
# ---------------------------------------------------------------------------

def get_last_ingestion(
    db: Session,
    source: str,
    fund_id: Optional[int] = None,
) -> Optional[IngestionLog]:
    """Return the most recent successful ingestion_log row for the given source."""
    q = (
        db.query(IngestionLog)
        .filter(IngestionLog.source == source, IngestionLog.status == "success")
    )
    if fund_id is not None:
        q = q.filter(IngestionLog.fund_id == fund_id)
    return q.order_by(IngestionLog.created_at.desc()).first()


def _first_of_current_month() -> date:
    today = date.today()
    return date(today.year, today.month, 1)


def _min_inception_date(db: Session) -> date:
    result = db.query(func.min(Fund.inception_date)).scalar()
    if result is None:
        return date(2013, 1, 1)
    return result


# ---------------------------------------------------------------------------
# Incremental refresh
# ---------------------------------------------------------------------------

def run_incremental(db: Optional[Session] = None) -> None:
    """
    Run all 5 incremental refresh steps.
    Steps 4 and 5 (metrics, AI) are stubs until M3/M5 are implemented.
    """
    own_session = db is None
    if own_session:
        db = SessionLocal()
    today = date.today()

    try:
        # ------------------------------------------------------------------
        # Step 1 — AMFI NAV (daily)
        # ------------------------------------------------------------------
        last_amfi = get_last_ingestion(db, "amfi_nav")
        amfi_start = (
            last_amfi.last_fetched_date + timedelta(days=1)
            if last_amfi
            else _min_inception_date(db)
        )
        if amfi_start <= today:
            logger.info("Step 1 — AMFI NAV from %s to %s", amfi_start, today)
            fetch_amfi_nav(amfi_start, today, db=db)
        else:
            logger.info("Step 1 — AMFI NAV already up to date")

        # ------------------------------------------------------------------
        # Step 2 — NSE Bhavcopy (daily)
        # ------------------------------------------------------------------
        last_bhav = get_last_ingestion(db, "bhavcopy")
        bhav_start = (
            last_bhav.last_fetched_date + timedelta(days=1)
            if last_bhav
            else date(2013, 1, 1)
        )
        if bhav_start <= today:
            logger.info("Step 2 — Bhavcopy from %s to %s", bhav_start, today)
            fetch_bhavcopy_range(bhav_start, today, db=db)
        else:
            logger.info("Step 2 — Bhavcopy already up to date")

        # ------------------------------------------------------------------
        # Step 3 — MCWB constituents (monthly)
        # ------------------------------------------------------------------
        first_of_month = _first_of_current_month()
        last_mcwb = get_last_ingestion(db, "mcwb")
        if last_mcwb is None or last_mcwb.last_fetched_date < first_of_month:
            logger.info("Step 3 — MCWB for %s", first_of_month)
            fetch_mcwb_month(today.year, today.month, db=db)
        else:
            logger.info("Step 3 — MCWB already fetched for current month")

        # ------------------------------------------------------------------
        # Step 4 — Recompute metrics if new NAV available
        # ------------------------------------------------------------------
        logger.info("Step 4 — Recomputing metrics")
        from app.metrics.calculator import run_all as metrics_run_all
        metrics_run_all(db)

        # ------------------------------------------------------------------
        # Step 5 — Regenerate AI explanation if metrics changed (M5 stub)
        # ------------------------------------------------------------------
        logger.info("Step 5 — AI explanation generation (M5 not yet implemented — skipping)")
        # Future: from app.ai.workflow import run_all; run_all(db)

    finally:
        if own_session:
            db.close()


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

def main() -> None:
    setup_logging()
    logger.info("Ingestion runner starting")
    run_incremental()
    logger.info("Ingestion runner complete")


if __name__ == "__main__":
    main()
