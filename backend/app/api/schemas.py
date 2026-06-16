from datetime import date
from typing import Optional

from pydantic import BaseModel


class HealthResponse(BaseModel):
    status: str


# ── GET /funds ────────────────────────────────────────────────────────────────

class FundSummary(BaseModel):
    slug: str
    scheme_code: str
    scheme_name: str
    amc_name: Optional[str] = None
    category: Optional[str] = None
    benchmark: Optional[str] = None
    inception_date: Optional[date] = None
    is_active: bool


class FundsListResponse(BaseModel):
    funds: list[FundSummary]


# ── GET /funds/{slug}/metrics ─────────────────────────────────────────────────

class FundRef(BaseModel):
    slug: str
    scheme_name: str
    benchmark: Optional[str] = None


class ReturnsData(BaseModel):
    fund_1y: Optional[float] = None
    fund_3y: Optional[float] = None
    fund_5y: Optional[float] = None
    benchmark_1y: Optional[float] = None
    benchmark_3y: Optional[float] = None
    benchmark_5y: Optional[float] = None
    insufficient_history: bool


class CaptureRatios(BaseModel):
    upside: Optional[float] = None
    downside: Optional[float] = None
    months_skipped: int = 0


class RollingReturnPoint(BaseModel):
    month: date
    fund: Optional[float] = None
    benchmark: Optional[float] = None


class StepCard(BaseModel):
    concept_id: str
    title: str
    analogy: str
    numbers: str
    bridge: str  # empty string for the last step


class ExplanationData(BaseModel):
    steps: Optional[list[StepCard]] = None  # replaces text
    reasoning: Optional[str] = None         # Node 1 output, for auditability
    edge_case_type: Optional[str] = None
    explanation_status: str                 # "pending" | "ready"
    explanation_quality: Optional[str] = None  # "high" | "medium" | "low_confidence"


class FundMetricsResponse(BaseModel):
    fund: FundRef
    as_of_date: date
    returns: ReturnsData
    capture_ratios: CaptureRatios
    rolling_returns: list[RollingReturnPoint]
    explanation: ExplanationData


# ── POST /funds/{slug}/explain ───────────────────────────────────────────────

class ExplainRequest(BaseModel):
    provider: str = "grok"
    api_key: str = ""


class ExplainResponse(BaseModel):
    explanation: ExplanationData



# ── GET /funds/{slug}/history ─────────────────────────────────────────────────

class FundHistoryRef(BaseModel):
    slug: str
    scheme_name: str


class HistoryEntry(BaseModel):
    month: date
    nav: Optional[float] = None
    benchmark_return: Optional[float] = None


class FundHistoryResponse(BaseModel):
    fund: FundHistoryRef
    # date_range uses "from" key which is a Python keyword — serialised as plain dict
    date_range: dict
    history: list[HistoryEntry]
