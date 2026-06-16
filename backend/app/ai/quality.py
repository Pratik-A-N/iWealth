# Storyboard AI Layer — output quality checker for the 5-step storyboard.
# All checks are pure Python — no LLM calls here.
# Used after Node 2 (generate_node) in the workflow retry loop.

import re


_BANNED_TERMS = [
    "alpha",
    "beta",
    "standard deviation",
    "basis points",
    "bps",
    "tracking error",
    "information ratio",
]


def check_quality(steps: list[dict], metrics: dict) -> tuple[bool, str]:
    """
    Quality checks on the generated 5-step storyboard.

    Returns (passed, reason_code).
    reason_code is 'pass' on success, or one of:
        'wrong_step_count'      — not exactly 5 steps
        'missing_numbers'       — a step has no 'numbers' field or it is empty
        'no_figures_in_numbers' — a 'numbers' field has no % or ₹ figure
        'jargon_leak'           — banned financial term found in analogy or numbers
        'last_bridge_not_empty' — step 5 bridge is not an empty string
    """
    if len(steps) != 5:
        return False, "wrong_step_count"

    for step in steps:
        if not step.get("numbers"):
            return False, "missing_numbers"

        if not re.search(r"\d+\.?\d*[\s]*[%₹]|[%₹][\s]*\d", step["numbers"]):
            return False, "no_figures_in_numbers"

        lower = (step.get("analogy", "") + " " + step.get("numbers", "")).lower()
        for term in _BANNED_TERMS:
            if term in lower:
                return False, "jargon_leak"

    if steps[-1].get("bridge", "") != "":
        return False, "last_bridge_not_empty"

    return True, "pass"


# Targeted instructions appended to the retry prompt when a check fails
RETRY_INSTRUCTIONS: dict[str, str] = {
    "wrong_step_count": (
        "Your previous response did not contain exactly 5 steps. "
        "Produce a JSON array of exactly 5 step objects — no more, no less."
    ),
    "missing_numbers": (
        "One or more steps is missing the 'numbers' field or it is empty. "
        "Every step must have a non-empty 'numbers' field with fund-specific data applied to that concept."
    ),
    "no_figures_in_numbers": (
        "One or more 'numbers' fields does not contain a specific percentage (%) or rupee (₹) figure. "
        "Include at least one concrete number from the fund data in every step's 'numbers' field."
    ),
    "jargon_leak": (
        "One or more steps contains banned financial jargon. Rewrite using only plain language. "
        "Do not use: 'alpha', 'beta', 'tracking error', 'standard deviation', 'basis points', "
        "'information ratio'. Replace each with a simple description a new investor would understand."
    ),
    "last_bridge_not_empty": (
        "The 'bridge' field in step 5 (verdict) must be an empty string \"\". "
        "Step 5 is the final step — there is nothing to bridge to."
    ),
}
