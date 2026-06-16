"""Tests for app/ai/workflow.py (classify_fund) and app/ai/mappings.py (CONCEPT_CHAIN)."""
import math

import pytest

from app.ai.mappings import CONCEPT_CHAIN, CONCEPTS
from app.ai.workflow import classify_fund


# ── Helpers ───────────────────────────────────────────────────────────────────

def _make_rolling(n: int, fund_delta: float, benchmark_val: float = 0.01) -> list[dict]:
    """
    Build n rolling-return dicts.
    fund = benchmark_val + fund_delta for even months, benchmark_val - fund_delta for odd.
    This gives stdev(diffs) ≈ fund_delta when fund_delta != 0.
    """
    rows = []
    for i in range(n):
        delta = fund_delta if i % 2 == 0 else -fund_delta
        rows.append({
            "month": f"2020-{(i % 12) + 1:02d}-01",
            "fund": benchmark_val + delta,
            "benchmark": benchmark_val,
        })
    return rows


def _metrics(rolling, fund_1y: float = 0.12, benchmark_1y: float = 0.12) -> dict:
    return {
        "rolling_returns": rolling,
        "returns": {"fund_1y": fund_1y, "benchmark_1y": benchmark_1y},
    }


# ── classify_fund ─────────────────────────────────────────────────────────────

def test_classify_insufficient_history_returns_normal():
    rolling = _make_rolling(10, 0.02)   # only 10 months — below the 12 minimum
    assert classify_fund(_metrics(rolling)) == "normal"


def test_classify_exactly_12_months_is_classified():
    # Exactly 12 months: must attempt classification (not fall back to "normal" early)
    rolling = _make_rolling(12, 0.00)   # zero stdev → benchmark_hugger
    assert classify_fund(_metrics(rolling)) == "benchmark_hugger"


def test_classify_benchmark_hugger_zero_te():
    # All diffs = 0 → stdev = 0 → annual_te = 0 < 0.02
    rolling = [
        {"month": f"2020-{i:02d}-01", "fund": 0.01, "benchmark": 0.01}
        for i in range(1, 37)
    ]
    assert classify_fund(_metrics(rolling, 0.12, 0.12)) == "benchmark_hugger"


def test_classify_benchmark_hugger_very_low_te():
    # Very small but non-zero stdev: 0.001 → annual_te ≈ 0.00346 < 0.02
    rolling = _make_rolling(36, 0.001)
    monthly_te = 0.001
    annual_te = monthly_te * math.sqrt(12)
    assert annual_te < 0.02
    assert classify_fund(_metrics(rolling)) == "benchmark_hugger"


def test_classify_weak_signal():
    # monthly_te = 0.02 → annual_te ≈ 0.0693
    # alpha_1y = 0.03 → IR ≈ 0.433 → 0 < IR < 0.5 → weak_signal
    rolling = _make_rolling(36, 0.02)
    fund_1y, bm_1y = 0.15, 0.12   # alpha = 0.03
    assert classify_fund(_metrics(rolling, fund_1y, bm_1y)) == "weak_signal"


def test_classify_normal_high_information_ratio():
    # IR >= 0.5 → normal (strong alpha, statistically meaningful)
    # monthly_te = 0.02 → annual_te ≈ 0.0693
    # alpha = 0.05 → IR ≈ 0.72 → normal
    rolling = _make_rolling(36, 0.02)
    assert classify_fund(_metrics(rolling, 0.17, 0.12)) == "normal"


def test_classify_normal_negative_alpha():
    # Fund underperforms benchmark → alpha < 0 → condition '0 < IR' fails → normal
    rolling = _make_rolling(36, 0.02)
    assert classify_fund(_metrics(rolling, 0.10, 0.12)) == "normal"


def test_classify_normal_zero_alpha():
    # Alpha = 0 → IR = 0, not > 0 → normal
    rolling = _make_rolling(36, 0.02)
    assert classify_fund(_metrics(rolling, 0.12, 0.12)) == "normal"


def test_classify_missing_return_data_is_normal():
    # If return data is missing we cannot compute IR → normal
    rolling = _make_rolling(36, 0.02)
    metrics = {
        "rolling_returns": rolling,
        "returns": {"fund_1y": None, "benchmark_1y": None},
    }
    assert classify_fund(metrics) == "normal"


def test_classify_none_values_in_rolling_are_excluded():
    # Rows with None fund/benchmark values must be skipped — not cause a crash
    rolling = _make_rolling(36, 0.00)   # stdev = 0 → benchmark_hugger
    rolling[0] = {"month": "2020-01-01", "fund": None, "benchmark": None}
    rolling[1] = {"month": "2020-02-01", "fund": None, "benchmark": 0.01}
    # 34 valid diffs remain (>= 12), all zero → still benchmark_hugger
    result = classify_fund(_metrics(rolling))
    assert result == "benchmark_hugger"


# ── CONCEPT_CHAIN (mapping layer) ─────────────────────────────────────────────

def test_concept_chain_has_exactly_5_steps():
    assert len(CONCEPT_CHAIN) == 5


def test_concept_chain_ids_are_correct_sequence():
    ids = [c["id"] for c in CONCEPT_CHAIN]
    assert ids == ["absolute_return", "cagr", "benchmark", "capture_ratio", "verdict"]


def test_every_concept_has_required_fields():
    required = {"id", "title", "analogy", "bridge_template", "why_needed"}
    for concept in CONCEPT_CHAIN:
        missing = required - concept.keys()
        assert not missing, f"Concept '{concept.get('id')}' missing fields: {missing}"


def test_last_concept_has_empty_bridge_template():
    # The verdict step is final — nothing to bridge to
    assert CONCEPT_CHAIN[-1]["bridge_template"] == ""
