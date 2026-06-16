"""
Tests for M4 API endpoints: /health, /funds, /funds/{slug}/metrics, /funds/{slug}/history.

Fixtures supplied by tests/test_api/conftest.py (api_client, seeded_api_db).
"""
import pytest


# ── /health ───────────────────────────────────────────────────────────────────

def test_health_ok(api_client):
    r = api_client.get("/health")
    assert r.status_code == 200
    assert r.json() == {"status": "ok"}


# ── GET /funds ────────────────────────────────────────────────────────────────

def test_list_funds_returns_three(api_client):
    r = api_client.get("/funds")
    assert r.status_code == 200
    data = r.json()
    assert "funds" in data
    assert len(data["funds"]) == 3


def test_list_funds_shape(api_client):
    r = api_client.get("/funds")
    fund = r.json()["funds"][0]
    for field in ("slug", "scheme_code", "scheme_name", "amc_name",
                  "category", "benchmark", "inception_date", "is_active"):
        assert field in fund, f"missing field: {field}"


def test_list_funds_mirae_values(api_client):
    r = api_client.get("/funds")
    mirae = next(f for f in r.json()["funds"] if f["slug"] == "mirae-large-cap")
    assert mirae["scheme_code"] == "119598"
    assert mirae["scheme_name"] == "Mirae Asset Large Cap Fund Direct Growth"
    assert mirae["benchmark"] == "Nifty 100 TRI"
    assert mirae["amc_name"] == "Mirae Asset"
    assert mirae["category"] == "Large Cap"
    assert mirae["is_active"] is True
    assert mirae["inception_date"] == "2013-01-01"


# ── GET /funds/{slug}/metrics ─────────────────────────────────────────────────

def test_metrics_by_slug(api_client):
    r = api_client.get("/funds/mirae-large-cap/metrics")
    assert r.status_code == 200
    data = r.json()
    assert data["fund"]["slug"] == "mirae-large-cap"
    assert data["fund"]["benchmark"] == "Nifty 100 TRI"
    assert data["as_of_date"] == "2024-02-29"


def test_metrics_by_scheme_code(api_client):
    """Endpoint accepts scheme_code as identifier (falls through from slug lookup)."""
    r = api_client.get("/funds/119598/metrics")
    assert r.status_code == 200
    assert r.json()["fund"]["slug"] == "mirae-large-cap"


def test_metrics_returns_shape(api_client):
    data = api_client.get("/funds/mirae-large-cap/metrics").json()
    ret = data["returns"]
    for field in ("fund_1y", "fund_3y", "fund_5y",
                  "benchmark_1y", "benchmark_3y", "benchmark_5y", "insufficient_history"):
        assert field in ret, f"missing returns field: {field}"


def test_metrics_returns_values(api_client):
    ret = api_client.get("/funds/mirae-large-cap/metrics").json()["returns"]
    assert ret["fund_1y"] == pytest.approx(0.0577, rel=1e-4)
    assert ret["fund_3y"] == pytest.approx(0.1373, rel=1e-4)
    assert ret["fund_5y"] == pytest.approx(0.1263, rel=1e-4)
    assert ret["benchmark_1y"] == pytest.approx(0.0412, rel=1e-4)
    assert ret["insufficient_history"] is False


def test_metrics_capture_ratios(api_client):
    cap = api_client.get("/funds/mirae-large-cap/metrics").json()["capture_ratios"]
    assert cap["upside"]  == pytest.approx(1.187, rel=1e-4)
    assert cap["downside"] == pytest.approx(0.857, rel=1e-4)
    assert cap["months_skipped"] == 0


def test_metrics_rolling_returns_shape(api_client):
    rolling = api_client.get("/funds/mirae-large-cap/metrics").json()["rolling_returns"]
    assert isinstance(rolling, list)
    assert len(rolling) == 2
    point = rolling[0]
    assert point["month"] == "2015-01-01"
    assert point["fund"]      == pytest.approx(0.142, rel=1e-4)
    assert point["benchmark"] == pytest.approx(0.118, rel=1e-4)


def test_metrics_explanation_ready_high_quality(api_client):
    exp = api_client.get("/funds/mirae-large-cap/metrics").json()["explanation"]
    assert exp["explanation_status"]  == "ready"
    assert exp["explanation_quality"] == "high"
    assert exp["edge_case_type"]      == "normal"
    assert isinstance(exp["steps"], list)
    assert len(exp["steps"]) == 5
    assert any("Mirae" in s["numbers"] for s in exp["steps"])


def test_metrics_explanation_pending_when_no_ai_row(api_client):
    """ppfas has metrics_cache but no ai_explanations row → status=pending."""
    exp = api_client.get("/funds/ppfas-flexi/metrics").json()["explanation"]
    assert exp["explanation_status"]  == "pending"
    assert exp["explanation_quality"] is None
    assert exp["steps"] is None


def test_metrics_insufficient_history_flag(api_client):
    """ppfas has NULL return_1y/5y → insufficient_history=True."""
    ret = api_client.get("/funds/ppfas-flexi/metrics").json()["returns"]
    assert ret["insufficient_history"] is True
    assert ret["fund_1y"] is None
    assert ret["fund_3y"] == pytest.approx(0.12, rel=1e-4)


def test_metrics_fund_not_found(api_client):
    r = api_client.get("/funds/nonexistent/metrics")
    assert r.status_code == 404
    body = r.json()
    assert body["error"] == "FUND_NOT_FOUND"
    assert body["status_code"] == 404
    assert "message" in body


def test_metrics_no_cache_returns_503(api_client):
    """nippon has no metrics_cache row → 503 METRICS_NOT_READY."""
    r = api_client.get("/funds/nippon-growth/metrics")
    assert r.status_code == 503
    assert r.json()["error"] == "METRICS_NOT_READY"


def test_metrics_explanation_quality_medium(seeded_api_db, api_client):
    """Modify retry_count to 2 → quality=medium."""
    from app.db.models import AIExplanation
    row = seeded_api_db.query(AIExplanation).first()
    row.retry_count = 2
    seeded_api_db.commit()
    exp = api_client.get("/funds/mirae-large-cap/metrics").json()["explanation"]
    assert exp["explanation_quality"] == "medium"


def test_metrics_explanation_quality_low_confidence(seeded_api_db, api_client):
    """Modify retry_count to 3 → quality=low_confidence."""
    from app.db.models import AIExplanation
    row = seeded_api_db.query(AIExplanation).first()
    row.retry_count = 3
    seeded_api_db.commit()
    exp = api_client.get("/funds/mirae-large-cap/metrics").json()["explanation"]
    assert exp["explanation_quality"] == "low_confidence"


# ── GET /funds/{slug}/history ─────────────────────────────────────────────────

def test_history_basic(api_client):
    r = api_client.get("/funds/mirae-large-cap/history")
    assert r.status_code == 200
    data = r.json()
    assert data["fund"]["slug"] == "mirae-large-cap"
    assert "date_range" in data
    assert "history" in data


def test_history_date_range_fields(api_client):
    dr = api_client.get("/funds/mirae-large-cap/history").json()["date_range"]
    for field in ("from", "to", "available_from", "available_to"):
        assert field in dr, f"missing date_range field: {field}"


def test_history_available_bounds(api_client):
    dr = api_client.get("/funds/mirae-large-cap/history").json()["date_range"]
    assert dr["available_from"] == "2024-01-15"
    assert dr["available_to"]   == "2024-02-29"


def test_history_monthly_grouping(api_client):
    """Two Jan NAV rows → one Jan entry with the later NAV (101.5)."""
    history = api_client.get("/funds/mirae-large-cap/history").json()["history"]
    months = [h["month"] for h in history]
    assert "2024-01-01" in months
    assert "2024-02-01" in months

    jan = next(h for h in history if h["month"] == "2024-01-01")
    assert jan["nav"] == pytest.approx(101.5)


def test_history_benchmark_return_present(api_client):
    """Jan 2024 has a benchmark_monthly_return row (0.028543)."""
    history = api_client.get("/funds/mirae-large-cap/history").json()["history"]
    jan = next(h for h in history if h["month"] == "2024-01-01")
    assert jan["benchmark_return"] == pytest.approx(0.028543, rel=1e-4)


def test_history_benchmark_return_null_when_missing(api_client):
    """Feb 2024 has no benchmark_monthly_return → None."""
    history = api_client.get("/funds/mirae-large-cap/history").json()["history"]
    feb = next(h for h in history if h["month"] == "2024-02-01")
    assert feb["benchmark_return"] is None


def test_history_entry_shape(api_client):
    entry = api_client.get("/funds/mirae-large-cap/history").json()["history"][0]
    for field in ("month", "nav", "benchmark_return"):
        assert field in entry, f"missing history entry field: {field}"


def test_history_with_from_filter(api_client):
    r = api_client.get("/funds/mirae-large-cap/history?from=2024-02-01")
    assert r.status_code == 200
    history = r.json()["history"]
    assert all(h["month"] >= "2024-02-01" for h in history)
    assert len(history) == 1
    assert history[0]["month"] == "2024-02-01"


def test_history_with_to_filter(api_client):
    r = api_client.get("/funds/mirae-large-cap/history?to=2024-01-31")
    assert r.status_code == 200
    history = r.json()["history"]
    assert all(h["month"] <= "2024-01-31" for h in history)
    assert len(history) == 1


def test_history_with_from_to_filter(api_client):
    r = api_client.get("/funds/mirae-large-cap/history?from=2024-01-01&to=2024-01-31")
    assert r.status_code == 200
    history = r.json()["history"]
    months = [h["month"] for h in history]
    assert months == ["2024-01-01"]


def test_history_date_range_from_param_reflected(api_client):
    r = api_client.get("/funds/mirae-large-cap/history?from=2024-02-01&to=2024-02-29")
    dr = r.json()["date_range"]
    assert dr["from"] == "2024-02-01"
    assert dr["to"]   == "2024-02-29"


def test_history_invalid_date_range(api_client):
    r = api_client.get("/funds/mirae-large-cap/history?from=2024-03-01&to=2024-01-01")
    assert r.status_code == 400
    assert r.json()["error"] == "INVALID_DATE_RANGE"


def test_history_date_out_of_range(api_client):
    """Requesting from before inception_date (2013-01-01) → 400."""
    r = api_client.get("/funds/mirae-large-cap/history?from=2012-01-01")
    assert r.status_code == 400
    assert r.json()["error"] == "DATE_OUT_OF_RANGE"


def test_history_fund_not_found(api_client):
    r = api_client.get("/funds/nonexistent/history")
    assert r.status_code == 404
    assert r.json()["error"] == "FUND_NOT_FOUND"


# ── error response shape contract ─────────────────────────────────────────────

def test_error_shape_has_required_fields(api_client):
    r = api_client.get("/funds/nonexistent/metrics")
    body = r.json()
    assert set(body.keys()) >= {"error", "message", "status_code"}
    assert body["status_code"] == 404
