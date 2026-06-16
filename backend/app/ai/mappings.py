# Storyboard AI Layer — analogical mapping layer.
# Visible, auditable Python — not buried in prompt strings.
# Each concept owns its analogy, title, and bridge template.
# graph.py reads CONCEPT_CHAIN at runtime and injects it into the generation prompt.

CONCEPTS: dict[str, dict] = {
    "absolute_return": {
        "id": "absolute_return",
        "title": "What did your money actually do?",
        "why_needed": (
            "Before anything else, an investor needs the raw number: did the investment "
            "go up or down, and by how much? This anchors everything that follows."
        ),
        "analogy": (
            "Imagine you parked ₹1 lakh in a savings account and checked it a year later. "
            "Absolute return is exactly that — if the fund returned 14%, your ₹1 lakh became "
            "₹1.14 lakh. No complexity yet, just: did your money grow, and by how much?"
        ),
        "bridge_template": (
            "But a single year's return could be lucky timing. "
            "To know if this is consistent growth, we need to zoom out."
        ),
    },
    "cagr": {
        "id": "cagr",
        "title": "The compounding yardstick",
        "why_needed": (
            "A single year's return could be a fluke. CAGR smooths out "
            "the year-by-year noise into one steady rate — like a bank FD rate."
        ),
        "analogy": (
            "Think of it like a bank fixed deposit that compounds silently every year. "
            "A 13% CAGR means ₹1 lakh grows to roughly ₹1.84 lakh in 5 years — "
            "the number answers: at what steady pace did my money actually grow?"
        ),
        "bridge_template": (
            "But a strong CAGR alone doesn't tell us if this is actually good — "
            "the whole market also grew during this time. We need a reference point."
        ),
    },
    "benchmark": {
        "id": "benchmark",
        "title": "The market's report card",
        "why_needed": (
            "Good vs what? Without a benchmark, you can't tell if the fund's returns "
            "came from manager skill or just a rising market that lifted everything."
        ),
        "analogy": (
            "The benchmark is the market's report card — the score every student in the class "
            "got for free just by showing up. If the class average was 12% and your fund got 15%, "
            "the manager added real value. If the fund got 10%, you paid for active management "
            "and got below-average results."
        ),
        "bridge_template": (
            "Comparing to the average is a start — but it doesn't tell us HOW the fund wins "
            "or loses. Does it protect you when markets crash, or fall just as hard?"
        ),
    },
    "capture_ratio": {
        "id": "capture_ratio",
        "title": "The bodyguard test",
        "why_needed": (
            "Average comparison hides HOW the fund wins or loses. A fund could match the "
            "benchmark's annual return by losing more in crashes and gaining more in rallies — "
            "a very different risk experience for the investor."
        ),
        "analogy": (
            "Think of the fund manager as a bodyguard. A great bodyguard shields you from most "
            "danger (low downside capture — less loss when markets fall) while still letting you "
            "enjoy the good times (high upside capture — more gain when markets rise). "
            "A fund with 118% upside and 86% downside capture means: when markets rose 10%, "
            "the fund gained 11.8%; when markets fell 10%, the fund only lost 8.6%."
        ),
        "bridge_template": (
            "Now we have the full picture: what the fund returned, how it compares to the market, "
            "and how it behaves in both good and bad times. Time for the verdict."
        ),
    },
    "verdict": {
        "id": "verdict",
        "title": "The bottom line for you",
        "why_needed": (
            "An investor needs a clear, honest takeaway — not a data dump. "
            "The verdict synthesises everything into actionable guidance."
        ),
        "analogy": (
            "Every fund tells a story through its numbers. The verdict is where that story "
            "gets translated into plain English: what kind of fund is this, who is it for, "
            "and what should a first-time investor actually take away from all these numbers?"
        ),
        "bridge_template": "",
    },
}

# The chain — order is fixed and pedagogically motivated.
# Steps 1–4 are identical for every fund; Step 5 content is shaped by edge_case_type.
CONCEPT_CHAIN: list[dict] = [
    CONCEPTS["absolute_return"],
    CONCEPTS["cagr"],
    CONCEPTS["benchmark"],
    CONCEPTS["capture_ratio"],
    CONCEPTS["verdict"],
]


FUND_CATEGORY_CONTEXT: dict[str, str] = {
    "Large Cap": (
        "Large cap funds must invest at least 80% in India's top 100 companies by market size — "
        "names like Reliance, HDFC Bank, and Infosys. These are stable, well-researched "
        "businesses covered by hundreds of analysts, so 'discovering' an undervalued stock is "
        "genuinely hard. Any consistent outperformance above the benchmark is meaningful because "
        "it is happening in one of the most competitive, efficiently-priced markets in India."
    ),
    "Midcap": (
        "Midcap funds invest in companies ranked 101–250 by market size. These businesses have "
        "more room to grow than the giants above them, and they receive less analyst attention, "
        "giving skilled fund managers more opportunity to find undervalued gems. The trade-off "
        "is higher volatility — midcap funds typically swing more sharply in both directions "
        "than large cap funds, which is normal and expected."
    ),
    "Flexi Cap": (
        "Flexi cap funds can invest anywhere — large companies, mid-size businesses, small "
        "companies, and even international stocks. This freedom means the fund's benchmark "
        "comparison is harder to interpret than a pure large cap or midcap fund: the manager "
        "may deliberately hold assets the benchmark does not, so some divergence from the "
        "index is intentional strategy, not a sign of poor management."
    ),
}
