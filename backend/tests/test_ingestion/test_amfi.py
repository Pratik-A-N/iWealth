"""
Tests for app/ingestion/amfi.py (mfapi.in-based fetcher).
HTTP is always mocked — these tests never make real network calls.
"""
from datetime import date
from unittest.mock import MagicMock, patch

import pytest

from app.ingestion.amfi import (
    SCHEME_CODES,
    _parse_nav_rows,
    fetch_amfi_nav,
)

# ---------------------------------------------------------------------------
# Sample data matching mfapi.in response format
# ---------------------------------------------------------------------------

SAMPLE_MFAPI_DATA = [
    {"date": "02-01-2024", "nav": "98.0000"},
    {"date": "01-01-2024", "nav": "97.5000"},
]

_DATE_RANGE = (date(2024, 1, 1), date(2024, 1, 31))


# ---------------------------------------------------------------------------
# _parse_nav_rows — pure function tests
# ---------------------------------------------------------------------------

class TestParseNavRows:
    def test_parses_date_correctly(self):
        rows = _parse_nav_rows(SAMPLE_MFAPI_DATA, fund_id=1, start=_DATE_RANGE[0], end=_DATE_RANGE[1])
        dates = {r["date"] for r in rows}
        assert date(2024, 1, 1) in dates

    def test_parses_nav_correctly(self):
        rows = _parse_nav_rows(SAMPLE_MFAPI_DATA, fund_id=1, start=_DATE_RANGE[0], end=_DATE_RANGE[1])
        nav_map = {r["date"]: r["nav"] for r in rows}
        assert nav_map[date(2024, 1, 1)] == pytest.approx(97.5, abs=0.01)

    def test_assigns_fund_id(self):
        rows = _parse_nav_rows(SAMPLE_MFAPI_DATA, fund_id=42, start=_DATE_RANGE[0], end=_DATE_RANGE[1])
        assert all(r["fund_id"] == 42 for r in rows)

    def test_filters_entries_before_start(self):
        data = [
            {"date": "31-12-2023", "nav": "90.0"},
            {"date": "01-01-2024", "nav": "97.5"},
        ]
        rows = _parse_nav_rows(data, fund_id=1, start=date(2024, 1, 1), end=date(2024, 1, 31))
        assert len(rows) == 1
        assert rows[0]["date"] == date(2024, 1, 1)

    def test_filters_entries_after_end(self):
        data = [
            {"date": "01-01-2024", "nav": "97.5"},
            {"date": "01-02-2024", "nav": "100.0"},
        ]
        rows = _parse_nav_rows(data, fund_id=1, start=date(2024, 1, 1), end=date(2024, 1, 31))
        assert len(rows) == 1
        assert rows[0]["date"] == date(2024, 1, 1)

    def test_returns_all_entries_within_range(self):
        rows = _parse_nav_rows(SAMPLE_MFAPI_DATA, fund_id=1, start=_DATE_RANGE[0], end=_DATE_RANGE[1])
        assert len(rows) == 2

    def test_skips_malformed_date(self):
        data = [{"date": "BADDATE", "nav": "97.5"}]
        rows = _parse_nav_rows(data, fund_id=1, start=_DATE_RANGE[0], end=_DATE_RANGE[1])
        assert rows == []

    def test_skips_malformed_nav(self):
        data = [{"date": "01-01-2024", "nav": "N/A"}]
        rows = _parse_nav_rows(data, fund_id=1, start=_DATE_RANGE[0], end=_DATE_RANGE[1])
        assert rows == []

    def test_empty_data_returns_empty_list(self):
        rows = _parse_nav_rows([], fund_id=1, start=_DATE_RANGE[0], end=_DATE_RANGE[1])
        assert rows == []

    def test_scheme_codes_constant_has_three_entries(self):
        assert len(SCHEME_CODES) == 3


# ---------------------------------------------------------------------------
# fetch_amfi_nav — HTTP retry + DB integration (both mocked)
# ---------------------------------------------------------------------------

class TestFetchAmfiNav:
    def test_retries_on_http_error(self):
        """_http_get should retry 3× before raising."""
        import requests
        fake_resp = MagicMock()
        fake_resp.raise_for_status.side_effect = requests.HTTPError("500")

        with patch("app.ingestion.amfi.requests.get", return_value=fake_resp) as mock_get, \
             patch("app.ingestion.amfi.time.sleep"):
            with pytest.raises(requests.HTTPError):
                from app.ingestion.amfi import _http_get
                _http_get("http://example.com")
            assert mock_get.call_count == 4  # 1 initial + 3 retries

    def test_no_retry_on_success(self):
        """Successful first response should not trigger any retry."""
        fake_resp = MagicMock()
        fake_resp.raise_for_status.return_value = None

        with patch("app.ingestion.amfi.requests.get", return_value=fake_resp) as mock_get, \
             patch("app.ingestion.amfi.time.sleep"):
            from app.ingestion.amfi import _http_get
            result = _http_get("http://example.com")
            assert mock_get.call_count == 1
            assert result is fake_resp

    def test_fetch_amfi_nav_writes_ingestion_log(self, seeded_db):
        """fetch_amfi_nav should write a success row to ingestion_log after a good response."""
        sample_data = [{"date": "14-06-2026", "nav": "97.5000"}]
        fake_resp = MagicMock()
        fake_resp.json.return_value = {"meta": {}, "data": sample_data}
        fake_resp.raise_for_status.return_value = None

        with patch("app.ingestion.amfi.requests.get", return_value=fake_resp), \
             patch("app.ingestion.amfi.time.sleep"):
            fetch_amfi_nav(date(2026, 6, 14), date(2026, 6, 14), db=seeded_db)

        from app.db.models import IngestionLog
        logs = seeded_db.query(IngestionLog).filter_by(source="amfi_nav").all()
        assert any(log.status == "success" for log in logs)

    def test_fetch_amfi_nav_logs_failure(self, seeded_db):
        """fetch_amfi_nav should write a failed row to ingestion_log on HTTP error."""
        import requests
        fake_resp = MagicMock()
        fake_resp.raise_for_status.side_effect = requests.HTTPError("503")

        with patch("app.ingestion.amfi.requests.get", return_value=fake_resp), \
             patch("app.ingestion.amfi.time.sleep"):
            fetch_amfi_nav(date(2026, 6, 14), date(2026, 6, 14), db=seeded_db)

        from app.db.models import IngestionLog
        logs = seeded_db.query(IngestionLog).filter_by(source="amfi_nav").all()
        assert any(log.status == "failed" for log in logs)

    def test_fetch_amfi_nav_inserts_nav_rows(self, seeded_db):
        """fetch_amfi_nav should insert one NavHistory row per fund for the given date."""
        sample_data = [{"date": "14-06-2026", "nav": "97.5000"}]
        fake_resp = MagicMock()
        fake_resp.json.return_value = {"meta": {}, "data": sample_data}
        fake_resp.raise_for_status.return_value = None

        with patch("app.ingestion.amfi.requests.get", return_value=fake_resp), \
             patch("app.ingestion.amfi.time.sleep"):
            fetch_amfi_nav(date(2026, 6, 14), date(2026, 6, 14), db=seeded_db)

        from app.db.models import NavHistory
        rows = seeded_db.query(NavHistory).all()
        assert len(rows) == 3  # one per fund (mirae, nippon, ppfas)
        assert all(r.nav == pytest.approx(97.5, abs=0.01) for r in rows)

    def test_fetch_amfi_nav_skips_duplicate_nav(self, seeded_db):
        """Second fetch for the same date should not duplicate NavHistory rows."""
        sample_data = [{"date": "14-06-2026", "nav": "97.5000"}]
        fake_resp = MagicMock()
        fake_resp.json.return_value = {"meta": {}, "data": sample_data}
        fake_resp.raise_for_status.return_value = None

        with patch("app.ingestion.amfi.requests.get", return_value=fake_resp), \
             patch("app.ingestion.amfi.time.sleep"):
            fetch_amfi_nav(date(2026, 6, 14), date(2026, 6, 14), db=seeded_db)
            fetch_amfi_nav(date(2026, 6, 14), date(2026, 6, 14), db=seeded_db)

        from app.db.models import NavHistory
        rows = seeded_db.query(NavHistory).all()
        assert len(rows) == 3  # still 3, no duplicates

    def test_fetch_amfi_nav_makes_one_call_per_fund(self, seeded_db):
        """fetch_amfi_nav should make exactly 3 HTTP calls — one per fund."""
        fake_resp = MagicMock()
        fake_resp.json.return_value = {"meta": {}, "data": []}
        fake_resp.raise_for_status.return_value = None

        with patch("app.ingestion.amfi.requests.get", return_value=fake_resp) as mock_get, \
             patch("app.ingestion.amfi.time.sleep"):
            fetch_amfi_nav(date(2026, 6, 14), date(2026, 6, 14), db=seeded_db)

        assert mock_get.call_count == 3
