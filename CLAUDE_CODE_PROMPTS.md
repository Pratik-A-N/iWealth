# iWealth — Claude Code Prompts (Lean Version)
# Each prompt references the milestone docs directly.
# Paste the prompt + attach the relevant doc(s) in Claude Code.

---

## HOW TO USE
1. Open Claude Code in the iwealth/ repo root
2. For each session: paste the prompt below + attach the listed docs
3. Run the verification gate before starting the next session
4. Do not skip gates — a broken foundation multiplies bugs

## VERIFICATION GATES
```bash
# After M1
docker-compose up --build
curl localhost:8000/health  # must return {"status": "ok"}

# After M2
python backend/scripts/verify_data.py  # must show non-zero row counts

# After M3
curl localhost:8000/funds/mirae-large-cap/metrics  # must return JSON with real numbers

# After M4
open http://localhost:8000/docs  # must show 4 endpoints

# After M5
curl localhost:8000/funds/mirae-large-cap/metrics | python -m json.tool | grep explanation
# must show explanation text

# After M6
open http://localhost:3000  # must show Screen 1 with real data
```

---

## SESSION 1 — M1: Database & Infrastructure
**Attach:** M0_master_index.md, M1_database_infrastructure.md

```
Read M0_master_index.md and M1_database_infrastructure.md fully before writing any code.
These documents are the single source of truth — follow them exactly, do not improvise.

Your task is Milestone 1 as defined in M1_database_infrastructure.md.

ADDITIONAL INSTRUCTIONS:
- seed_historical.sql.gz does not exist yet. Create a MOCK seed with 3 months of
  realistic fake data (Jan–Mar 2024) for all 3 funds. Mark all mock data with
  # MOCK — replace with real data after running scripts/fetch_historical.py
  Do not block progress waiting for real data.
- If any external URL is unreachable from this environment, note it and continue.
  Mark the gap with # REQUIRES MANUAL VERIFICATION and move on.

DONE WHEN:
- docker-compose up --build completes without errors
- curl localhost:8000/health returns {"status": "ok"}
- All 9 tables exist in PostgreSQL
- 3 benchmark rows + 3 fund rows in DB
- python backend/scripts/verify_data.py runs without errors
```

---

## SESSION 2 — M2: Data Ingestion
**Attach:** M0_master_index.md, M1_database_infrastructure.md, M2_data_ingestion.md

```
Read all three attached documents fully before writing any code.
M0 has the global constants. M1 has the schema and models you must not modify.
M2 is your task spec.

Your task is Milestone 2 as defined in M2_data_ingestion.md.

ADDITIONAL INSTRUCTIONS:
- Do not modify: constants.py, config.py, models.py, session.py — import from them
- All 3 external sources (AMFI, NSE, niftyindices) may be unreachable from this
  environment. Build the full pipeline code anyway. Mock the HTTP layer in tests.
  Mark network-dependent code with # REQUIRES LIVE NETWORK — tested manually
- Every external HTTP call must have: User-Agent header, 3x retry with 2s/4s/8s
  backoff, DB transaction wrapping, ingestion_log write after each batch
- 404 from NSE Bhavcopy = non-trading day → WARNING only, skip and continue

DONE WHEN:
- python -m app.ingestion.runner runs without crashing
- ingestion_log has entries after runner completes
- python backend/scripts/verify_data.py shows populated row counts
- pytest tests/test_ingestion/ passes
```

---

## SESSION 3 — M3: Metrics Computation
**Attach:** M0_master_index.md, M1_database_infrastructure.md, M3_metrics_computation.md

```
Read all three attached documents fully before writing any code.
M0 has global constants. M1 has the schema. M3 is your task spec.

Your task is Milestone 3 as defined in M3_metrics_computation.md.

ADDITIONAL INSTRUCTIONS:
- Do not modify: constants.py, config.py, models.py, session.py — import from them
- The pseudocode in M3 is the specification — implement it exactly
- Use relativedelta (not timedelta) for all year arithmetic — leap year safety
- Use actual_years = (end_date - start_date).days / 365.25 — never assume integer years
- Use geometric mean for capture ratios (Morningstar standard) — not arithmetic mean
- Return None not 0 for any metric where data is insufficient — None is honest
- calculator.py must explicitly write months_skipped to metrics_cache
- Wrap the entire metrics write in a single transaction

DONE WHEN:
- python -m app.metrics.calculator runs for all 3 funds without errors
- metrics_cache has 3 rows with non-null return values
- rolling_returns JSONB has at least 10 data points per fund
- pytest tests/test_metrics/ passes
```

---

## SESSION 4 — M4: API Layer
**Attach:** M0_master_index.md, M1_database_infrastructure.md, M4_api_layer.md

```
Read all three attached documents fully before writing any code.
M0 has global constants. M1 has the schema. M4 is your task spec.

Your task is Milestone 4 as defined in M4_api_layer.md.

ADDITIONAL INSTRUCTIONS:
- Do not modify: constants.py, config.py, models.py, session.py — import from them
- Response field names in M4 are a strict contract — do not rename any field
- All numeric returns/ratios are decimals (0.0577) not percentages (5.77)
- Enable CORS for all origins — frontend runs on localhost:3000
- Auto-docs must be available at /docs
- GET /funds/{slug}/metrics must support both slug and scheme_code as identifier
- insufficient_history flag: true if ANY return field is NULL in metrics_cache
- explanation_status: "pending" if no ai_explanations row exists for this fund
- explanation_quality: retry_count=0→"high", 1-2→"medium", >2→"low_confidence"

DONE WHEN:
- GET localhost:8000/health returns {"status": "ok"}
- GET localhost:8000/funds returns 3 fund objects with correct shape
- GET localhost:8000/funds/mirae-large-cap/metrics returns full metrics JSON
- GET localhost:8000/funds/mirae-large-cap/history returns monthly history array
- GET localhost:8000/docs shows all 4 endpoints
- All error codes return correct HTTP status and shape
- pytest tests/test_api/ passes
```

---

## SESSION 5 — M5: AI Workflow
**Attach:** M0_master_index.md, M1_database_infrastructure.md, M4_api_layer.md, M5_ai_workflow.md

```
Read all four attached documents fully before writing any code.
M0 has global constants. M1 has the schema. M4 has the response shapes the AI reads.
M5 is your task spec.

Your task is Milestone 5 as defined in M5_ai_workflow.md.

ADDITIONAL INSTRUCTIONS:
- Do not modify: constants.py, config.py, models.py, session.py — import from them
- mappings.py must be a visible, readable Python dict — not buried inside prompt strings
  The reviewer will read this file to evaluate the mapping layer design
- Use model: claude-sonnet-4-6
- Use EXACTLY these classifier thresholds — do not change them:
  annual_te < 0.02 → "benchmark_hugger"
  information_ratio < 0.5 → "weak_signal"
  These are industry-standard values with documented rationale (in M5)
- If ANTHROPIC_API_KEY is empty: log a warning, store a clearly-marked mock explanation,
  never crash or block the API response
- The 4-step chain is: classify → select analogies → generate → quality check
  Steps 1, 2, 4 are pure Python. Only step 3 calls the LLM.
- Max 2 retries on quality failure. Store last attempt regardless with appropriate quality flag.

DONE WHEN:
- python -m app.ai.workflow runs for all 3 funds without errors
- ai_explanations has 3 rows (one per fund)
- GET localhost:8000/funds/mirae-large-cap/metrics shows explanation.text non-empty
- explanation_status is "ready" for all 3 funds
- Quality checks correctly catch jargon and short responses in unit tests
```

---

## SESSION 6 — M6: Frontend
**Attach:** M0_master_index.md, M4_api_layer.md, M6_frontend.md

```
Read all three attached documents fully before writing any code.
M0 has the project overview. M4 has the exact API response shapes you will consume.
M6 is your task spec.

Your task is Milestone 6 as defined in M6_frontend.md.

ADDITIONAL INSTRUCTIONS:
- Do not modify anything in backend/
- API base URL: http://localhost:8000 — put in frontend/src/services/api.js
- Tech stack: React + Vite + Tailwind CSS + Recharts — do not use other libraries
- Screen 1 must connect to the real running backend at localhost:8000
  Test it before marking done — it must render real data, not mocks
- Screens 2 and 3 are static placeholders with hardcoded dummy data as specified in M6
- Color convention: emerald/green for positive returns, red for negative,
  blue (#3b82f6) for fund line on chart, gray (#6b7280) dashed for benchmark line
- Show loading spinner while fetching, error message if API call fails
- Routes: / (Screen 1), /compare (Screen 2), /portfolio (Screen 3)

DONE WHEN:
- npm run dev starts without errors
- Screen 1 loads and displays real fund data for mirae-large-cap
- Rolling returns chart renders with two overlaid lines (fund + benchmark)
- AI explanation appears prominently at top of Screen 1
- Fund selector dropdown works — switching fund reloads all data
- Screen 2 renders comparison layout with dummy data
- Screen 3 renders portfolio layout with dummy data and donut chart
- All 3 routes are reachable via the nav bar
```
