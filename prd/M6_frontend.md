# iWealth — M6: Frontend

> **Single source of truth:** All decisions are locked. Do not change without updating the master index.
> See cross-references at bottom of this document for related specs.

## Scope
Build all 3 screens. Screen 1 is fully functional with real data. Screens 2 and 3 are static placeholders.
On completion: reviewer can view fund analysis, comparison layout, and portfolio overview.

## Depends On
- [M4 — API Layer](M4_api_layer.md) — all 4 endpoints must be running
- API base URL: `http://localhost:8000` (configured in `frontend/src/services/api.js`)

## API Endpoints Consumed
- `GET /funds` — fund selector list
- `GET /funds/{slug}/metrics` — Screen 1 data + AI explanation
- `GET /funds/{slug}/history` — rolling returns chart data
- See [M4 — API Layer](M4_api_layer.md) for full response shapes

---

## Section 07 — Frontend Layer 🔒

### 07.1 Tech Stack 🔒
- **React** + **Vite** (build tool — faster than CRA, CRA is deprecated)
- **Tailwind CSS** — utility classes, clean financial dashboard aesthetic
- **Recharts** — React-native charting, simple API for line charts
- API client in `frontend/src/services/` — consumes all 4 backend endpoints

### 07.2 Screen 1 — Fund Analysis View 🔒 (Functional — real data)

Design principle: AI explanation is the hero. Everything else supports it.

**Above the fold (immediate):**
- Fund name + category + benchmark
- AI explanation — plain language verdict, top of screen not buried
- 3 key metric cards: 1Y return vs benchmark, 5Y CAGR vs benchmark, upside/downside capture
- Rolling 12M chart — fund vs benchmark overlaid line chart, full history

**Below the fold (scroll):**
- 3Y return vs benchmark
- Capture ratio personality badge (Ideal / Bull Rider / Defensive / Worst)

**Deliberately left out:**
- Raw NAV values — meaningless to retail investors
- Individual stock holdings — not in scope
- Expense ratio — not in data sources
- Risk metrics (Sharpe, Sortino, drawdown) — not asked for, would overwhelm
- Date range selector on first load — default full history, keep simple

### 07.3 Screen 2 — Fund Comparison View 🔒 (Static placeholder)

**Layout: Card + overlaid chart hybrid** (Groww-style, not Valueresearch table-style)

```
[Fund A dropdown]  vs  [Fund B dropdown]

OVERLAID ROLLING RETURNS CHART
Fund A (blue) ──────  Fund B (orange) ─ ─ ─

┌─────────────────┬──────────────────────┐
│ Mirae Large Cap │ Nippon Growth        │
│ 🛡️ Defensive    │ 📈 Bull Rider        │
│ 1Y  5.77% +1.65%│ 1Y  7.46% +1.82%    │
│ 3Y 13.73% +2.72%│ 3Y 24.69% +5.20%    │
│ ▲ Upside  91%   │ ▲ Upside  119%      │
│ ▼ Downside 87%✅│ ▼ Downside 86% ✅   │
└─────────────────┴──────────────────────┘

⚠️ These funds have different benchmarks — comparing
   returns directly is misleading.
```

Returns shown as `raw% ↑ +alpha%` — investor sees "how much above benchmark" without mental maths.
Category mismatch warning shown when comparing across categories.

**Deliberately left out:** recommendation on which to pick, >2 funds, expense ratio.

### 07.4 Screen 3 — Portfolio Overview 🔒 (Static placeholder)

**Hierarchy: overall vs market → allocation → fund cards ranked by performance**

```
My Portfolio                    Total: ₹2,34,500
Overall return: +14.2%  vs market: +11.8%  ↑ +2.4%

ALLOCATION DONUT CHART
● Mirae Large Cap  45%
● Nippon Growth    35%
● PPFAS Flexi Cap  20%

FUND CARDS (ranked by benchmark outperformance):
📈 Nippon India Growth      ₹82,000  +22.8%  ✅ +5.2% vs benchmark
📊 Parag Parikh Flexi Cap   ₹46,800  +15.1%  ✅ +3.3% vs benchmark
⚠️  Mirae Asset Large Cap   ₹1,05,700 +5.8%  ⚠️ -0.4% vs benchmark
```

**Key differentiator vs Groww/ET Money:** ⚠️ flag on underperformer surfaces immediately.
Funds ranked by whether they're earning their fees — not alphabetical, not by allocation size.

**Deliberately left out:** transaction history, SIP details, tax implications, absolute rupee gain/loss.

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
