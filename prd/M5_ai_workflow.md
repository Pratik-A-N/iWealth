# iWealth — M5: AI Workflow

> **Single source of truth:** All decisions are locked. Do not change without updating the master index.
> See cross-references at bottom of this document for related specs.

## Scope
Build the analogical mapping layer, 4-step prompt chain, quality checker, and retry logic.
On completion: ai_explanations populated for all 3 funds, explanation served via /metrics endpoint.

## Depends On
- [M4 — API Layer](M4_api_layer.md) — reads metrics from API response shape
- [M1 — Database & Infrastructure](M1_database_infrastructure.md) — ai_explanations table

## Cost Reference (from M0)
- ~$0.0066 per call (Claude Sonnet 4.6)
- 3 funds × 1 call/day = $0.02/day with caching

---

## Section 06 — AI Workflow Layer 🔒

### 06.1 Analogical Mapping Layer Design 🔒

**File-based Python dict in `app/ai/mappings.py` — visible, auditable, not buried in prompts.**

Structure per entry: concept + analogy + threshold/signal for programmatic detection.

```python
ANALOGIES = {
    "capture_ratio": {
        "concept": "How much of the market's gains/losses this fund captured",
        "analogy": "Think of it like a bodyguard...",
        "good_signal": "upside_capture > downside_capture",
        "bad_signal":  "upside_capture ≈ downside_capture",
    },
    "benchmark_hugging": {
        "concept": "Fund returns closely track the benchmark index",
        "analogy": "Imagine paying a chef ₹500...",
        "threshold": "rolling_return_correlation > 0.98 OR capture_ratio_spread < 0.05",
    },
    "weak_signal": {
        "concept": "Positive alpha but low statistical confidence",
        "analogy": "Imagine a cricket batsman who scored well in 3 matches...",
        "threshold": "alpha > 0 AND years_of_history < 5",
    },
    "alpha": {...},
    "cagr": {...},
    "expense_ratio": {...},
    "nav": {...},
}

FUND_CATEGORY_CONTEXT = {
    "Large Cap": "Large cap funds invest in India's 100 biggest companies...",
    "Midcap":    "Midcap funds invest in companies ranked 101-250...",
    "Flexi Cap": "Flexi cap funds can invest anywhere...",
}
```

WORKFLOW USAGE:
- workflow.py reads ANALOGIES at runtime
- Detects which concepts are relevant based on fund's metrics + thresholds
- Injects selected analogies into prompt context — LLM uses YOUR analogies, not invented ones
- FUND_CATEGORY_CONTEXT personalises explanation per fund category

DELIBERATELY DEFERRED — DB-backed mappings:
At scale this moves to a DB-backed content management system (analogy_mappings table)
allowing non-technical updates without code deploys + version tracking.
Deferred as overkill for MVP. The dict structure maps directly to a future DB schema.
→ Document in design doc "What You Left Out" section.

### 06.2 Prompt Architecture 🔒

4-step chain — Steps 1, 2, 4 are pure Python (free, fast, testable). Only Step 3 calls the LLM.

```
Step 1: CLASSIFY (Python — no LLM)
        Read metrics → compute tracking_error + information_ratio
        → returns "normal" / "weak_signal" / "benchmark_hugger"

Step 2: SELECT (Python — no LLM)
        Based on edge_case_type → select relevant analogies from mappings.py
        → builds context package: {metrics, analogies, category_context, edge_case_type}

Step 3: GENERATE (single LLM call)
        Structured prompt with context package injected
        → raw explanation text

Step 4: QUALITY CHECK (Python — no LLM)
        Validate output meets minimum criteria
        → pass → store | fail → retry Step 3 with modified prompt
```

Why chain over single prompt:
- Edge case detection is deterministic — not left to LLM interpretation
- Analogies injected programmatically — LLM uses YOUR analogies, not invented ones
- Retry is targeted — Step 3 only, not the full chain
- Each step independently testable

### 06.3 Edge Case Handling 🔒

Classification based on tracking error + information ratio — industry standard, not arbitrary thresholds.

```python
# workflow.py — Step 1 classifier
def classify_fund(metrics) -> str:
    diffs     = [r["fund"] - r["benchmark"] for r in metrics["rolling_returns"]]
    if len(diffs) < 12:
        return "normal"  # insufficient history to classify

    monthly_te  = statistics.stdev(diffs)
    annual_te   = monthly_te * (12 ** 0.5)   # annualise
    alpha_1y    = metrics["returns"]["fund_1y"] - metrics["returns"]["benchmark_1y"]

    # Benchmark hugger: tracking error < 2% annualised (industry standard)
    if annual_te < 0.02:
        return "benchmark_hugger"

    # Weak signal: alpha positive but information ratio < 0.5 (Grinold-Kahn threshold)
    if annual_te > 0:
        information_ratio = alpha_1y / annual_te
        if 0 < information_ratio < 0.5:
            return "weak_signal"

    return "normal"
```

Threshold rationale (document in design doc):
- `annual_te < 2%` — funds below this are "closet indexers" by industry convention
- `IR < 0.5` — Grinold-Kahn framework: alpha below half a unit of tracking error is noise
- Both metrics computed from `rolling_returns` JSONB — no extra data needed

What each edge case changes in Step 2 + 3:
- `benchmark_hugger` → inject "chef ordering thali" analogy, prompt emphasises fee-for-index problem
- `weak_signal` → inject "cricket batsman in 3 matches" analogy, prompt acknowledges uncertainty honestly
- `normal` → inject capture ratio bodyguard analogy, prompt focuses on skill vs market riding

### 06.4 Quality Check & Retry Logic 🔒

4 checks in `quality.py` — all pure Python, no LLM:

```python
def check_quality(explanation: str, metrics: dict) -> tuple[bool, str]:
    if len(explanation.split()) < 80:
        return False, "too_short"
    banned = ["alpha", "beta", "standard deviation", "basis points", "bps"]
    if any(t.lower() in explanation.lower() for t in banned):
        return False, "jargon_leak"
    if not re.search(r'\d+\.?\d*%', explanation):
        return False, "no_numbers"
    if metrics["edge_case_type"] == "benchmark_hugger":
        if "fee" not in explanation.lower() and "cost" not in explanation.lower():
            return False, "edge_case_missing"
    return True, "pass"
```

On failure → retry Step 3 once with targeted fix prompt:
- `too_short` → "Expand to at least 150 words"
- `jargon_leak` → "Avoid technical terms, use only the analogies provided"
- `no_numbers` → "Include specific numbers from the metrics"
- `edge_case_missing` → "Address the fee vs value question directly"

Max 2 retries. On third failure → store last attempt with `explanation_quality: "low_confidence"`.
Never block the API response — always return something.

### 06.5 Token Cost & Caching 🔒

**Cost per explanation call (Claude Sonnet 4.6 — $3/MTok input, $15/MTok output):**

| Component | Tokens |
|---|---|
| System prompt + instructions | ~200 |
| Selected analogies from mappings.py | ~300 |
| Metrics data | ~150 |
| Category context | ~50 |
| **Total input** | **~700** |
| Output (explanation ~200 words) | ~300 |

- Cost per call: **~$0.0066** (~0.66 paise)
- With average 1 retry (30% of calls): **~$0.0086** per call
- At 1,000 calls/day uncached: **$6.60/day = $198/month**

**Caching strategy — why it changes everything:**
- Explanation regenerated once per fund per day (when metrics refresh)
- 3 funds × 1 call/day = **$0.02/day regardless of user volume**
- 1,000 users viewing the same fund = same cost as 1 user — zero marginal cost per view
- Cache invalidation: regenerate when `metrics_cache.as_of_date` changes
- Stored in `ai_explanations` table — served directly from DB on API calls

**At scale (400+ funds):**
- 400 funds × 1 call/day = $2.64/day = **$79/month** — still very cheap
- Retry overhead adds ~30% = ~$103/month
- Mitigation: only regenerate explanation when metrics actually changed (not just date tick)

---



---
## Cross-references
- [M0 — Master Index](M0_master_index.md) — project overview, fund selection, all decisions
- [M1 — Database & Infrastructure](M1_database_infrastructure.md) — schema, docker, migrations
- [M2 — Data Ingestion](M2_data_ingestion.md) — AMFI, MCWB, Bhavcopy pipelines
- [M3 — Metrics Computation](M3_metrics_computation.md) — returns, capture ratios, caching
- [M4 — API Layer](M4_api_layer.md) — FastAPI endpoints, response shapes, error codes
- [M5 — AI Workflow](M5_ai_workflow.md) — mappings, prompts, quality checks, costs
- [M6 — Frontend](M6_frontend.md) — React screens, tech stack, design decisions
