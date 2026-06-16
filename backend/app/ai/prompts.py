# Storyboard AI Layer — prompt builders for the two LangGraph nodes.
# Node 1 (reasoning): internal analyst notes — not shown to user.
# Node 2 (generation): structured 5-step storyboard JSON using the mapping layer.

from typing import Optional


def build_reasoning_prompt(
    metrics: dict,
    fund_name: str,
    category: str,
    benchmark_name: str,
) -> str:
    """
    Node 1 prompt: ask the LLM to think like an analyst writing internal notes.
    Output shapes Node 2 — not shown to the user directly.
    """
    returns = metrics.get("returns", {})
    capture = metrics.get("capture_ratios", {})
    edge_case_type = metrics.get("edge_case_type", "normal")
    rolling = metrics.get("rolling_returns", [])
    rolling_summary = f"{len(rolling)} months of rolling return data" if rolling else "no rolling data"

    return (
        f"Fund: {fund_name}\n"
        f"Category: {category}\n"
        f"Benchmark: {benchmark_name}\n"
        f"Classification: {edge_case_type}\n\n"
        f"Returns:\n"
        f"  • 1-year:  Fund {_pct(returns.get('fund_1y'))},  Benchmark {_pct(returns.get('benchmark_1y'))}\n"
        f"  • 3-year (CAGR): Fund {_pct(returns.get('fund_3y'))}, Benchmark {_pct(returns.get('benchmark_3y'))}\n"
        f"  • 5-year (CAGR): Fund {_pct(returns.get('fund_5y'))}, Benchmark {_pct(returns.get('benchmark_5y'))}\n\n"
        f"Capture Ratios:\n"
        f"  • Upside:   {_ratio(capture.get('upside'))} (fund's share of market gains)\n"
        f"  • Downside: {_ratio(capture.get('downside'))} (fund's share of market losses)\n\n"
        f"Rolling data: {rolling_summary}\n\n"
        "Write 3-5 sentences of internal analyst notes:\n"
        "  - What is the most interesting or important thing about this fund's numbers?\n"
        "  - What stands out — positively or negatively?\n"
        "  - What should a first-time investor pay close attention to?\n"
        "Be specific about numbers. This is internal thinking, not investor-facing prose."
    )


def build_generation_prompt(
    metrics: dict,
    reasoning: str,
    concept_chain: list[dict],
    category_context: str,
) -> str:
    """
    Node 2 prompt: generate the 5-step storyboard JSON using the concept chain from mappings.py.
    The LLM uses pre-defined analogies from the mapping layer and fills in fund-specific numbers.
    """
    returns = metrics.get("returns", {})
    capture = metrics.get("capture_ratios", {})
    fund_name = metrics.get("fund_name", "this fund")
    benchmark_name = metrics.get("benchmark_name", "the benchmark")
    edge_case_type = metrics.get("edge_case_type", "normal")

    chain_block = "\n\n".join(
        f"Step {i + 1} — concept_id: \"{c['id']}\"\n"
        f"  title: \"{c['title']}\"\n"
        f"  analogy to use: {c['analogy']}\n"
        f"  bridge template: {c['bridge_template'] or '(empty string — this is the last step)'}"
        for i, c in enumerate(concept_chain)
    )

    metrics_block = (
        f"Fund: {fund_name}\n"
        f"Benchmark: {benchmark_name}\n"
        f"Classification: {edge_case_type}\n"
        f"1Y return:  Fund {_pct(returns.get('fund_1y'))}, Benchmark {_pct(returns.get('benchmark_1y'))}\n"
        f"3Y CAGR:    Fund {_pct(returns.get('fund_3y'))}, Benchmark {_pct(returns.get('benchmark_3y'))}\n"
        f"5Y CAGR:    Fund {_pct(returns.get('fund_5y'))}, Benchmark {_pct(returns.get('benchmark_5y'))}\n"
        f"Upside capture:   {_ratio(capture.get('upside'))}\n"
        f"Downside capture: {_ratio(capture.get('downside'))}"
    )

    verdict_guidance = _verdict_guidance(edge_case_type)

    return (
        f"CATEGORY CONTEXT:\n{category_context}\n\n"
        f"ANALYST REASONING (internal notes — use as context, do not quote verbatim):\n{reasoning}\n\n"
        f"FUND DATA:\n{metrics_block}\n\n"
        f"CONCEPT CHAIN FROM MAPPING LAYER (use these analogies exactly):\n{chain_block}\n\n"
        f"VERDICT GUIDANCE (for Step 5 only):\n{verdict_guidance}\n\n"
        "Produce a JSON array of exactly 5 step objects. Each object must have:\n"
        "  \"concept_id\" — copy the concept_id from the chain\n"
        "  \"title\"      — copy the title from the chain\n"
        "  \"analogy\"    — adapt the provided analogy with this fund's specific numbers\n"
        "  \"numbers\"    — 1-2 sentences of fund-specific data for this concept "
        "(must include at least one % or ₹ figure)\n"
        "  \"bridge\"     — transition teaser to the next concept (empty string \"\" for Step 5)\n\n"
        "Rules:\n"
        "  - Use the analogies provided — do not invent new ones\n"
        "  - Every 'numbers' field must contain at least one percentage (%) or rupee (₹) figure\n"
        "  - No jargon: no 'alpha', 'beta', 'tracking error', 'information ratio'\n"
        "  - Step 5 bridge must be exactly \"\"\n"
        "  - Write for someone who has never invested before\n"
        "Output the raw JSON array only — no markdown, no explanation."
    )


# ── helpers ───────────────────────────────────────────────────────────────────

def _pct(v: Optional[float]) -> str:
    if v is None:
        return "N/A"
    return f"{v * 100:.1f}%"


def _ratio(v: Optional[float]) -> str:
    if v is None:
        return "N/A"
    return f"{v * 100:.1f}%"


def _verdict_guidance(edge_case_type: str) -> str:
    if edge_case_type == "benchmark_hugger":
        return (
            "This fund closely tracks its benchmark index. The verdict MUST address "
            "whether the investor is getting value for the active management fee compared to "
            "a cheaper index fund. Use the 'chef serving the same thali at a premium price' "
            "metaphor. Be honest — do not oversell."
        )
    if edge_case_type == "weak_signal":
        return (
            "This fund shows above-benchmark returns but the track record is too short "
            "to be conclusive. The verdict MUST acknowledge this uncertainty honestly. "
            "Use the 'cricket batsman with only three innings' metaphor. "
            "Do not oversell — say more time is needed before drawing strong conclusions."
        )
    return (
        "Provide a balanced verdict: what type of investor would this fund suit, "
        "and what is the single most important takeaway from all the numbers? "
        "Tie the capture ratio story back to the real-world investor experience."
    )
