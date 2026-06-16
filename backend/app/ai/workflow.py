# Storyboard AI Layer — classify → LangGraph (reasoning + generation) → quality check
# classify_fund is pure Python (kept here; edge_case_type flows into the graph state).
# storyboard_graph (graph.py) runs the two LLM nodes.

import json
import logging
import statistics
from datetime import date, datetime
from typing import Optional

from app.ai.graph import storyboard_graph
from app.ai.llm_client import DEFAULT_MODELS
from app.ai.quality import RETRY_INSTRUCTIONS, check_quality
from app.core.config import settings
from app.core.logging import setup_logging
from app.db.models import AIExplanation, Fund, MetricsCache
from app.db.session import SessionLocal

logger = logging.getLogger(__name__)

_MAX_RETRIES = 2


# ── CLASSIFY (pure Python) ────────────────────────────────────────────────────

def classify_fund(metrics: dict) -> str:
    """
    Classify fund behaviour from rolling_returns + 1Y returns.
    Returns 'normal' / 'weak_signal' / 'benchmark_hugger'.

    Thresholds (industry-standard — do not change):
      annual_te < 0.02  → benchmark_hugger  (closet indexer convention)
      IR in (0, 0.5)    → weak_signal       (Grinold-Kahn: noise below 0.5)
    """
    rolling = metrics.get("rolling_returns", [])
    diffs = [
        r["fund"] - r["benchmark"]
        for r in rolling
        if r.get("fund") is not None and r.get("benchmark") is not None
    ]

    if len(diffs) < 12:
        return "normal"  # insufficient history to classify

    monthly_te = statistics.stdev(diffs)
    annual_te = monthly_te * (12 ** 0.5)

    if annual_te < 0.02:
        return "benchmark_hugger"

    if annual_te > 0:
        returns = metrics.get("returns", {})
        fund_1y = returns.get("fund_1y")
        bm_1y = returns.get("benchmark_1y")
        if fund_1y is not None and bm_1y is not None:
            alpha_1y = fund_1y - bm_1y
            information_ratio = alpha_1y / annual_te
            if 0 < information_ratio < 0.5:
                return "weak_signal"

    return "normal"


# ── Helpers ───────────────────────────────────────────────────────────────────

def _build_metrics_dict(cache: MetricsCache, fund: Fund) -> dict:
    rolling = cache.rolling_returns or []
    if isinstance(rolling, str):
        rolling = json.loads(rolling)

    return {
        "fund_name": fund.scheme_name,
        "category": fund.category or "",
        "benchmark_name": fund.benchmark.index_name if fund.benchmark else "Unknown",
        "returns": {
            "fund_1y": float(cache.return_1y) if cache.return_1y is not None else None,
            "fund_3y": float(cache.return_3y) if cache.return_3y is not None else None,
            "fund_5y": float(cache.return_5y) if cache.return_5y is not None else None,
            "benchmark_1y": float(cache.benchmark_return_1y) if cache.benchmark_return_1y is not None else None,
            "benchmark_3y": float(cache.benchmark_return_3y) if cache.benchmark_return_3y is not None else None,
            "benchmark_5y": float(cache.benchmark_return_5y) if cache.benchmark_return_5y is not None else None,
        },
        "capture_ratios": {
            "upside": float(cache.upside_capture) if cache.upside_capture is not None else None,
            "downside": float(cache.downside_capture) if cache.downside_capture is not None else None,
            "months_skipped": cache.months_skipped or 0,
        },
        "rolling_returns": rolling,
    }


def _mock_steps(fund_name: str) -> list[dict]:
    """Placeholder stored when no LLM key is configured — valid 5-step structure."""
    return [
        {
            "concept_id": "absolute_return",
            "title": "What did your money actually do?",
            "analogy": "[Mock] Set an LLM API key to see real explanations.",
            "numbers": f"This is a placeholder for {fund_name}. Configure XAI_API_KEY or ANTHROPIC_API_KEY.",
            "bridge": "Set up your API key to see the full storyboard.",
        },
        {
            "concept_id": "cagr",
            "title": "The compounding yardstick",
            "analogy": "[Mock] Real analogies appear when an API key is configured.",
            "numbers": "No data — mock mode active. Add an API key to generate real analysis.",
            "bridge": "With a real key, this step explains the compounding story.",
        },
        {
            "concept_id": "benchmark",
            "title": "The market's report card",
            "analogy": "[Mock] Benchmark comparison placeholder.",
            "numbers": "No data — mock mode active.",
            "bridge": "With a real key, this step compares fund vs. market performance.",
        },
        {
            "concept_id": "capture_ratio",
            "title": "The bodyguard test",
            "analogy": "[Mock] Capture ratio placeholder.",
            "numbers": "No data — mock mode active.",
            "bridge": "With a real key, this step explains upside/downside capture.",
        },
        {
            "concept_id": "verdict",
            "title": "The bottom line for you",
            "analogy": "[Mock] Verdict placeholder.",
            "numbers": "No real analysis available. Set up an API key to unlock this storyboard.",
            "bridge": "",
        },
    ]


def _upsert_explanation(
    session,
    fund_id: int,
    as_of_date: date,
    steps: list[dict],
    reasoning: str,
    edge_case_type: str,
    model_used: str,
    input_tokens: int,
    output_tokens: int,
    retry_count: int,
) -> None:
    session.query(AIExplanation).filter_by(fund_id=fund_id, as_of_date=as_of_date).delete()
    session.add(
        AIExplanation(
            fund_id=fund_id,
            generated_at=datetime.utcnow(),
            as_of_date=as_of_date,
            steps=steps,
            reasoning=reasoning,
            edge_case_type=edge_case_type,
            model_used=model_used,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            retry_count=retry_count,
        )
    )
    session.commit()


def _resolve_provider_key(provider: str, api_key: str) -> tuple[str, str]:
    p = provider or settings.llm_provider
    if api_key:
        return p, api_key
    if p == "grok":
        return p, settings.xai_api_key
    if p == "anthropic":
        return p, settings.anthropic_api_key
    return p, ""


# ── GENERATE (via LangGraph two-node graph) ───────────────────────────────────

def generate_explanation(
    fund: Fund,
    cache: MetricsCache,
    provider: str = "",
    api_key: str = "",
) -> dict:
    """
    Run the full storyboard pipeline and return a result dict.
    Keys: steps, reasoning, edge_case_type, model_used, input_tokens, output_tokens, retry_count.

    Returns mock steps if no API key is available.
    Raises on LLM API errors (auth, network, etc.) so callers can surface them.
    Does NOT write to the database.
    """
    metrics = _build_metrics_dict(cache, fund)

    # Classify to get edge_case_type — injected into metrics for graph nodes
    edge_case_type = classify_fund(metrics)
    metrics["edge_case_type"] = edge_case_type
    logger.info("fund=%s classified as edge_case_type=%s", fund.slug, edge_case_type)

    resolved_provider, resolved_key = _resolve_provider_key(provider, api_key)

    if not resolved_key:
        logger.warning("No API key — returning mock steps for fund=%s", fund.slug)
        return {
            "steps": _mock_steps(fund.scheme_name),
            "reasoning": "",
            "edge_case_type": edge_case_type,
            "model_used": "mock",
            "input_tokens": 0,
            "output_tokens": 0,
            "retry_count": 0,
        }

    model_used = DEFAULT_MODELS.get(resolved_provider, resolved_provider)
    retry_count = 0
    last_steps: list[dict] = []
    last_reasoning = ""
    total_input_tokens = 0
    total_output_tokens = 0

    while retry_count <= _MAX_RETRIES:
        result = storyboard_graph.invoke(
            {
                "fund_name": fund.scheme_name,
                "category": fund.category or "",
                "benchmark_name": fund.benchmark.index_name if fund.benchmark else "Unknown",
                "metrics": metrics,
                "provider": resolved_provider,
                "api_key": resolved_key,
                "reasoning": "",
                "steps": [],
                "input_tokens_1": 0,
                "output_tokens_1": 0,
                "input_tokens_2": 0,
                "output_tokens_2": 0,
            }
        )

        last_steps = result["steps"]
        last_reasoning = result["reasoning"]
        total_input_tokens += result.get("input_tokens_1", 0) + result.get("input_tokens_2", 0)
        total_output_tokens += result.get("output_tokens_1", 0) + result.get("output_tokens_2", 0)

        passed, fail_reason = check_quality(last_steps, metrics)
        if passed:
            logger.info("Quality check passed for fund=%s on attempt=%d", fund.slug, retry_count)
            break

        logger.warning(
            "Quality check failed for fund=%s reason=%s attempt=%d",
            fund.slug, fail_reason, retry_count,
        )
        if retry_count >= _MAX_RETRIES:
            logger.warning("Max retries reached for fund=%s — using last attempt", fund.slug)
            break

        retry_count += 1

    return {
        "steps": last_steps,
        "reasoning": last_reasoning,
        "edge_case_type": edge_case_type,
        "model_used": model_used,
        "input_tokens": total_input_tokens,
        "output_tokens": total_output_tokens,
        "retry_count": retry_count,
    }


# ── Public entry point for one fund (writes to DB) ───────────────────────────

def generate_and_store(
    fund: Fund,
    cache: MetricsCache,
    session,
    provider: str = "",
    api_key: str = "",
) -> dict:
    """
    Full storyboard pipeline for one fund. Writes result to ai_explanations.
    Never raises — always stores something (mock or real) so the API never blocks.
    Returns the result dict so callers can build a response without a second DB query.
    """
    try:
        result = generate_explanation(fund, cache, provider, api_key)
    except Exception:
        logger.exception("LLM call failed for fund=%s — storing mock", fund.slug)
        result = {
            "steps": _mock_steps(fund.scheme_name),
            "reasoning": "",
            "edge_case_type": "unknown",
            "model_used": "mock",
            "input_tokens": 0,
            "output_tokens": 0,
            "retry_count": 0,
        }

    _upsert_explanation(
        session, fund.id, cache.as_of_date,
        result["steps"], result["reasoning"], result["edge_case_type"],
        result["model_used"], result["input_tokens"], result["output_tokens"],
        result["retry_count"],
    )
    logger.info("Stored storyboard for fund=%s retry_count=%d", fund.slug, result["retry_count"])
    return result


# ── run_all: process all active funds ────────────────────────────────────────

def run_all(db=None) -> None:
    """Generate AI storyboards for all active funds that have a populated metrics_cache."""
    own_session = db is None
    if own_session:
        db = SessionLocal()

    try:
        funds = db.query(Fund).filter_by(is_active=True).all()
        for fund in funds:
            try:
                cache = (
                    db.query(MetricsCache)
                    .filter_by(fund_id=fund.id)
                    .order_by(MetricsCache.as_of_date.desc())
                    .first()
                )
                if cache is None:
                    logger.warning(
                        "No metrics_cache for fund=%s — skipping AI generation", fund.slug
                    )
                    continue
                generate_and_store(fund, cache, db)
            except Exception:
                logger.exception("Failed to generate storyboard for fund=%s", fund.slug)
    finally:
        if own_session:
            db.close()


def main() -> None:
    setup_logging()
    logger.info("AI workflow starting")
    run_all()
    logger.info("AI workflow complete")


if __name__ == "__main__":
    main()
