# Storyboard AI Layer — LangGraph orchestration.
# Two sequential nodes: reasoning_node "thinks", generate_node "writes".
# The mapping layer (CONCEPT_CHAIN from mappings.py) is injected into Node 2's prompt,
# making the analogy selection auditable in code rather than buried in a prompt string.

import json
import logging
from typing import TypedDict

from langgraph.graph import StateGraph, END

from app.ai.llm_client import call_llm
from app.ai.mappings import CONCEPT_CHAIN, FUND_CATEGORY_CONTEXT
from app.ai.prompts import build_generation_prompt, build_reasoning_prompt

logger = logging.getLogger(__name__)

_REASONING_SYSTEM = (
    "You are an expert mutual fund analyst writing internal notes. "
    "Be analytical and specific about the numbers. "
    "Focus on what is most interesting or unusual about this fund. "
    "Write 3-5 sentences only. Do not write for retail investors — this is internal thinking."
)

_GENERATION_SYSTEM = (
    "You are a financial educator writing for retail investors with no finance background. "
    "Output ONLY a JSON array of exactly 5 step objects. "
    "No markdown code fences, no preamble, no explanation — raw JSON array only."
)


class StoryboardState(TypedDict):
    # inputs: set before Node 1
    fund_name: str
    category: str
    benchmark_name: str
    metrics: dict       # returns, capture_ratios, edge_case_type, rolling summary
    provider: str
    api_key: str

    # set by Node 1 (reasoning pass)
    reasoning: str
    input_tokens_1: int
    output_tokens_1: int

    # set by Node 2 (generation pass)
    steps: list[dict]   # 5 StepCard dicts: concept_id, title, analogy, numbers, bridge
    input_tokens_2: int
    output_tokens_2: int


def reasoning_node(state: StoryboardState) -> dict:
    prompt = build_reasoning_prompt(
        metrics=state["metrics"],
        fund_name=state["fund_name"],
        category=state["category"],
        benchmark_name=state["benchmark_name"],
    )
    text, in_toks, out_toks = call_llm(
        prompt=prompt,
        system_prompt=_REASONING_SYSTEM,
        provider=state["provider"],
        api_key=state["api_key"],
        max_tokens=400,
    )
    logger.info("reasoning_node complete for fund=%s", state["fund_name"])
    return {"reasoning": text, "input_tokens_1": in_toks, "output_tokens_1": out_toks}


def generate_node(state: StoryboardState) -> dict:
    category_context = FUND_CATEGORY_CONTEXT.get(
        state["category"], FUND_CATEGORY_CONTEXT["Large Cap"]
    )
    prompt = build_generation_prompt(
        metrics=state["metrics"],
        reasoning=state["reasoning"],
        concept_chain=CONCEPT_CHAIN,
        category_context=category_context,
    )
    text, in_toks, out_toks = call_llm(
        prompt=prompt,
        system_prompt=_GENERATION_SYSTEM,
        provider=state["provider"],
        api_key=state["api_key"],
        max_tokens=2000,
    )
    logger.info("generate_node complete for fund=%s", state["fund_name"])

    # Strip markdown code fences if the LLM adds them despite instructions
    cleaned = text.strip()
    if cleaned.startswith("```"):
        lines = cleaned.split("\n")
        cleaned = "\n".join(lines[1:])
        if cleaned.rstrip().endswith("```"):
            cleaned = cleaned.rstrip()[:-3].strip()

    steps = json.loads(cleaned)
    return {"steps": steps, "input_tokens_2": in_toks, "output_tokens_2": out_toks}


def _build_storyboard_graph():
    workflow = StateGraph(StoryboardState)
    workflow.add_node("reasoning", reasoning_node)
    workflow.add_node("generate", generate_node)
    workflow.set_entry_point("reasoning")
    workflow.add_edge("reasoning", "generate")
    workflow.add_edge("generate", END)
    return workflow.compile()


storyboard_graph = _build_storyboard_graph()
