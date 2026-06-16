"""
M4 — funds routes: GET /funds, GET /funds/{slug}/metrics, GET /funds/{slug}/history
M6 — POST /funds/{slug}/explain (on-demand, provider-agnostic, key not stored)
     POST /funds/{slug}/regenerate (uses server key, persists to DB)
"""
import json
import logging
from datetime import date
from typing import Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.ai.workflow import generate_and_store as _generate_and_store
from app.ai.workflow import generate_explanation as _generate_explanation
from app.api.errors import IWealthError
from app.api.schemas import (
    CaptureRatios,
    ExplainRequest,
    ExplainResponse,
    ExplanationData,
    FundHistoryRef,
    FundHistoryResponse,
    FundMetricsResponse,
    FundRef,
    FundSummary,
    FundsListResponse,
    HistoryEntry,
    ReturnsData,
    RollingReturnPoint,
    StepCard,
)
from app.core.config import settings
from app.db.models import AIExplanation, BenchmarkMonthlyReturn, Fund, MetricsCache, NavHistory
from app.db.session import get_db

logger = logging.getLogger(__name__)

router = APIRouter()


# ── helpers ───────────────────────────────────────────────────────────────────

def _lookup_fund(slug_or_code: str, db: Session) -> Fund:
    fund = db.query(Fund).filter_by(slug=slug_or_code).first()
    if fund is None:
        fund = db.query(Fund).filter_by(scheme_code=slug_or_code).first()
    if fund is None:
        raise IWealthError("FUND_NOT_FOUND", f"Fund '{slug_or_code}' not found", 404)
    return fund


def _explanation_quality(retry_count: int) -> str:
    if retry_count == 0:
        return "high"
    if retry_count <= 2:
        return "medium"
    return "low_confidence"


# ── GET /funds ────────────────────────────────────────────────────────────────

@router.get("", response_model=FundsListResponse)
async def list_funds(db: Session = Depends(get_db)) -> FundsListResponse:
    funds = db.query(Fund).filter_by(is_active=True).all()
    items = [
        FundSummary(
            slug=f.slug,
            scheme_code=f.scheme_code,
            scheme_name=f.scheme_name,
            amc_name=f.amc_name,
            category=f.category,
            benchmark=f.benchmark.index_name if f.benchmark else None,
            inception_date=f.inception_date,
            is_active=f.is_active,
        )
        for f in funds
    ]
    return FundsListResponse(funds=items)


# ── GET /funds/{slug}/metrics ─────────────────────────────────────────────────

@router.get("/{slug}/metrics", response_model=FundMetricsResponse)
async def get_fund_metrics(slug: str, db: Session = Depends(get_db)) -> FundMetricsResponse:
    fund = _lookup_fund(slug, db)

    cache = (
        db.query(MetricsCache)
        .filter_by(fund_id=fund.id)
        .order_by(MetricsCache.as_of_date.desc())
        .first()
    )
    if cache is None:
        raise IWealthError("METRICS_NOT_READY", "Metrics not yet computed for this fund", 503)

    insufficient = any(
        v is None
        for v in [
            cache.return_1y, cache.return_3y, cache.return_5y,
            cache.benchmark_return_1y, cache.benchmark_return_3y, cache.benchmark_return_5y,
        ]
    )

    returns = ReturnsData(
        fund_1y=float(cache.return_1y) if cache.return_1y is not None else None,
        fund_3y=float(cache.return_3y) if cache.return_3y is not None else None,
        fund_5y=float(cache.return_5y) if cache.return_5y is not None else None,
        benchmark_1y=float(cache.benchmark_return_1y) if cache.benchmark_return_1y is not None else None,
        benchmark_3y=float(cache.benchmark_return_3y) if cache.benchmark_return_3y is not None else None,
        benchmark_5y=float(cache.benchmark_return_5y) if cache.benchmark_return_5y is not None else None,
        insufficient_history=insufficient,
    )

    capture = CaptureRatios(
        upside=float(cache.upside_capture) if cache.upside_capture is not None else None,
        downside=float(cache.downside_capture) if cache.downside_capture is not None else None,
        months_skipped=cache.months_skipped or 0,
    )

    # JSONB returns a Python list in PostgreSQL; TEXT returns a JSON string in SQLite tests
    rolling_data = cache.rolling_returns or []
    if isinstance(rolling_data, str):
        rolling_data = json.loads(rolling_data)

    rolling = [
        RollingReturnPoint(
            month=r["month"],
            fund=r.get("fund"),
            benchmark=r.get("benchmark"),
        )
        for r in rolling_data
    ]

    ai_row = (
        db.query(AIExplanation)
        .filter_by(fund_id=fund.id, as_of_date=cache.as_of_date)
        .first()
    )

    if ai_row is None:
        explanation = ExplanationData(
            steps=None,
            reasoning=None,
            edge_case_type=None,
            explanation_status="pending",
            explanation_quality=None,
        )
    else:
        raw_steps = ai_row.steps or []
        if isinstance(raw_steps, str):
            raw_steps = json.loads(raw_steps)
        explanation = ExplanationData(
            steps=[StepCard(**s) for s in raw_steps],
            reasoning=ai_row.reasoning,
            edge_case_type=ai_row.edge_case_type,
            explanation_status="ready",
            explanation_quality=_explanation_quality(ai_row.retry_count or 0),
        )

    return FundMetricsResponse(
        fund=FundRef(
            slug=fund.slug,
            scheme_name=fund.scheme_name,
            benchmark=fund.benchmark.index_name if fund.benchmark else None,
        ),
        as_of_date=cache.as_of_date,
        returns=returns,
        capture_ratios=capture,
        rolling_returns=rolling,
        explanation=explanation,
    )


# ── GET /funds/{slug}/history ─────────────────────────────────────────────────

@router.get("/{slug}/history", response_model=FundHistoryResponse)
async def get_fund_history(
    slug: str,
    from_: Optional[str] = Query(None, alias="from"),
    to: Optional[str] = Query(None),
    benchmark_source: str = Query("tri"),
    db: Session = Depends(get_db),
) -> FundHistoryResponse:
    fund = _lookup_fund(slug, db)

    from_date: Optional[date] = None
    to_date: Optional[date] = None
    try:
        if from_ is not None:
            from_date = date.fromisoformat(from_)
        if to is not None:
            to_date = date.fromisoformat(to)
    except ValueError:
        raise IWealthError("INVALID_DATE_RANGE", "Date must be in YYYY-MM-DD format", 400)

    if from_date and to_date and from_date > to_date:
        raise IWealthError("INVALID_DATE_RANGE", "from date must not be after to date", 400)

    # Check requested from against fund inception — error before querying
    if from_date and fund.inception_date and from_date < fund.inception_date:
        raise IWealthError(
            "DATE_OUT_OF_RANGE",
            f"Requested from date is before fund inception ({fund.inception_date})",
            400,
        )

    # Actual data bounds (unfiltered)
    avail = (
        db.query(func.min(NavHistory.date), func.max(NavHistory.date))
        .filter(NavHistory.fund_id == fund.id)
        .one()
    )
    available_from, available_to = avail[0], avail[1]

    # Fetch all NAV rows in requested range
    q = db.query(NavHistory).filter(NavHistory.fund_id == fund.id)
    if from_date:
        q = q.filter(NavHistory.date >= from_date)
    if to_date:
        q = q.filter(NavHistory.date <= to_date)
    nav_rows = q.order_by(NavHistory.date.asc()).all()

    # Group by month in Python — later date overwrites earlier, giving last-trading-day NAV
    monthly_navs: dict[date, float] = {}
    for row in nav_rows:
        month_key = row.date.replace(day=1)
        monthly_navs[month_key] = float(row.nav)

    # Benchmark monthly returns for the same months
    bm_returns: dict[date, float] = {}
    if monthly_navs and fund.benchmark_id:
        months = list(monthly_navs.keys())
        for bm_row in (
            db.query(BenchmarkMonthlyReturn)
            .filter(
                BenchmarkMonthlyReturn.benchmark_id == fund.benchmark_id,
                BenchmarkMonthlyReturn.month_year.in_(months),
                BenchmarkMonthlyReturn.source == benchmark_source,
            )
            .all()
        ):
            bm_returns[bm_row.month_year] = float(bm_row.monthly_return)

    history = [
        HistoryEntry(month=m, nav=monthly_navs[m], benchmark_return=bm_returns.get(m))
        for m in sorted(monthly_navs.keys())
    ]

    effective_from = from_date or available_from
    effective_to = to_date or available_to

    return FundHistoryResponse(
        fund=FundHistoryRef(slug=fund.slug, scheme_name=fund.scheme_name),
        date_range={
            "from": effective_from.isoformat() if effective_from else None,
            "to": effective_to.isoformat() if effective_to else None,
            "available_from": available_from.isoformat() if available_from else None,
            "available_to": available_to.isoformat() if available_to else None,
        },
        history=history,
    )


# ── POST /funds/{slug}/explain ────────────────────────────────────────────────

@router.post("/{slug}/explain", response_model=ExplainResponse)
async def explain_fund(
    slug: str,
    body: ExplainRequest,
    db: Session = Depends(get_db),
) -> ExplainResponse:
    """On-demand LLM explanation. Key used for this request only, never stored."""
    fund = _lookup_fund(slug, db)

    cache = (
        db.query(MetricsCache)
        .filter_by(fund_id=fund.id)
        .order_by(MetricsCache.as_of_date.desc())
        .first()
    )
    if cache is None:
        raise IWealthError("METRICS_NOT_READY", "Metrics not yet computed for this fund", 503)

    try:
        result = _generate_explanation(fund, cache, body.provider, body.api_key)
    except Exception as exc:
        raise IWealthError("LLM_ERROR", str(exc), 502)

    return ExplainResponse(
        explanation=ExplanationData(
            steps=[StepCard(**s) for s in result["steps"]],
            reasoning=result.get("reasoning"),
            edge_case_type=result["edge_case_type"],
            explanation_status="ready",
            explanation_quality=_explanation_quality(result["retry_count"]),
        )
    )


# ── POST /funds/{slug}/regenerate ────────────────────────────────────────────

@router.post("/{slug}/regenerate", response_model=ExplainResponse)
async def regenerate_fund(
    slug: str,
    db: Session = Depends(get_db),
) -> ExplainResponse:
    """
    Regenerate and persist the AI storyboard for one fund using the server's
    configured LLM key. Returns the new storyboard immediately.
    """
    server_key = settings.xai_api_key or settings.anthropic_api_key
    if not server_key:
        raise IWealthError(
            "NO_LLM_KEY",
            "No LLM API key configured on the server. Set XAI_API_KEY or ANTHROPIC_API_KEY in .env.",
            503,
        )

    fund = _lookup_fund(slug, db)

    cache = (
        db.query(MetricsCache)
        .filter_by(fund_id=fund.id)
        .order_by(MetricsCache.as_of_date.desc())
        .first()
    )
    if cache is None:
        raise IWealthError("METRICS_NOT_READY", "Metrics not yet computed for this fund", 503)

    result = _generate_and_store(fund, cache, db)

    return ExplainResponse(
        explanation=ExplanationData(
            steps=[StepCard(**s) for s in result["steps"]],
            reasoning=result.get("reasoning"),
            edge_case_type=result["edge_case_type"],
            explanation_status="ready",
            explanation_quality=_explanation_quality(result["retry_count"]),
        )
    )

