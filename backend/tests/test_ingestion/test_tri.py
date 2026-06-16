"""Tests for backend/app/ingestion/tri.py"""
import json
from datetime import date
from unittest.mock import MagicMock, patch

import pytest

from app.ingestion.tri import (
    _daily_to_monthly,
    _parse_cookie_string,
    _fetch_tri_year,
    fetch_tri_range,
)
from app.db.models import BenchmarkMonthlyReturn, Benchmark, IngestionLog


# ---------------------------------------------------------------------------
# _parse_cookie_string
# ---------------------------------------------------------------------------

class TestParseCookieString:
    def test_single_pair(self):
        result = _parse_cookie_string("KEY=val")
        assert result == {"KEY": "val"}

    def test_multiple_pairs(self):
        result = _parse_cookie_string("A=1; B=2; C=3")
        assert result == {"A": "1", "B": "2", "C": "3"}

    def test_values_with_equals(self):
        # Cookie values can contain '=' (base64, tokens, etc.)
        result = _parse_cookie_string("token=abc=def==")
        assert result["token"] == "abc=def=="

    def test_strips_whitespace(self):
        result = _parse_cookie_string("  A = 1 ;  B = 2 ")
        assert result == {"A": "1", "B": "2"}

    def test_empty_string(self):
        result = _parse_cookie_string("")
        assert result == {}


# ---------------------------------------------------------------------------
# _daily_to_monthly
# ---------------------------------------------------------------------------

class TestDailyToMonthly:
    def _rows(self, entries):
        """entries: list of (date_str, tri_value)"""
        return [{"Date": d, "TotalReturnsIndex": str(v)} for d, v in entries]

    def test_basic_two_months(self):
        rows = self._rows([
            ("01 Jan 2026", 10000.0),
            ("31 Jan 2026", 10200.0),   # last of Jan
            ("28 Feb 2026", 10404.0),   # last of Feb
        ])
        result = _daily_to_monthly(rows)
        assert len(result) == 1
        month, ret = result[0]
        assert month == date(2026, 2, 1)
        assert abs(ret - (10404.0 / 10200.0 - 1)) < 1e-9

    def test_last_day_per_month_wins(self):
        rows = self._rows([
            ("01 Jan 2026", 10000.0),
            ("15 Jan 2026", 10100.0),
            ("30 Jan 2026", 10200.0),   # last Jan
            ("28 Feb 2026", 10404.0),
        ])
        result = _daily_to_monthly(rows)
        month, ret = result[0]
        assert abs(ret - (10404.0 / 10200.0 - 1)) < 1e-9

    def test_three_months_gives_two_returns(self):
        rows = self._rows([
            ("31 Jan 2026", 10000.0),
            ("28 Feb 2026", 10200.0),
            ("31 Mar 2026", 10404.0),
        ])
        result = _daily_to_monthly(rows)
        assert len(result) == 2
        assert result[0][0] == date(2026, 2, 1)
        assert result[1][0] == date(2026, 3, 1)

    def test_skips_bad_rows(self):
        rows = [
            {"Date": "31 Jan 2026", "TotalReturnsIndex": "10000.0"},
            {"Date": "INVALID",     "TotalReturnsIndex": "9999"},
            {"Date": "28 Feb 2026", "TotalReturnsIndex": "10200.0"},
        ]
        result = _daily_to_monthly(rows)
        assert len(result) == 1

    def test_single_month_gives_no_returns(self):
        rows = self._rows([("15 Jan 2026", 10000.0)])
        result = _daily_to_monthly(rows)
        assert result == []

    def test_empty_input(self):
        assert _daily_to_monthly([]) == []

    def test_month_year_is_first_of_month(self):
        rows = self._rows([
            ("31 Dec 2025", 9000.0),
            ("31 Jan 2026", 9180.0),
        ])
        result = _daily_to_monthly(rows)
        assert result[0][0] == date(2026, 1, 1)


# ---------------------------------------------------------------------------
# _fetch_tri_year
# ---------------------------------------------------------------------------

class TestFetchTriYear:
    def _mock_resp(self, rows):
        resp = MagicMock()
        resp.status_code = 200
        resp.raise_for_status = MagicMock()
        resp.text = json.dumps({"d": json.dumps(rows)})
        return resp

    def test_returns_parsed_rows(self):
        rows = [{"Date": "15 Jan 2026", "TotalReturnsIndex": "34000.0"}]
        http = MagicMock()
        http.post.return_value = self._mock_resp(rows)
        cookies = {"A": "1"}

        result = _fetch_tri_year(http, "NIFTY 100", 2026, cookies)

        assert result == rows
        call_kwargs = http.post.call_args
        payload = json.loads(call_kwargs.kwargs["json"]["cinfo"])
        assert payload["name"] == "NIFTY 100"
        assert payload["indexName"] == "NIFTY 100"
        assert "01-Jan-2026" in payload["startDate"]

    def test_end_date_caps_request(self):
        http = MagicMock()
        http.post.return_value = self._mock_resp([])
        _fetch_tri_year(http, "NIFTY 100", 2026, {}, end_date=date(2026, 6, 15))
        payload = json.loads(http.post.call_args.kwargs["json"]["cinfo"])
        # end date should be capped, not Dec 31
        assert "Dec" not in payload["endDate"]

    def test_raises_on_http_error(self):
        http = MagicMock()
        http.post.side_effect = Exception("timeout")
        with pytest.raises(Exception, match="timeout"):
            _fetch_tri_year(http, "NIFTY 100", 2026, {})


# ---------------------------------------------------------------------------
# fetch_tri_range (integration with mocked HTTP + real SQLite DB)
# ---------------------------------------------------------------------------

class TestFetchTriRange:
    def _tri_response(self, rows):
        resp = MagicMock()
        resp.raise_for_status = MagicMock()
        resp.text = json.dumps({"d": json.dumps(rows)})
        return resp

    def test_inserts_monthly_returns_with_tri_source(self, seeded_db):
        from app.core.constants import BENCHMARKS
        bm_name = BENCHMARKS["nifty_100"]

        rows_2026 = [
            {"Date": "31 Jan 2026", "TotalReturnsIndex": "10000.0", "NTR_Value": "-"},
            {"Date": "28 Feb 2026", "TotalReturnsIndex": "10200.0", "NTR_Value": "-"},
            {"Date": "31 Mar 2026", "TotalReturnsIndex": "10404.0", "NTR_Value": "-"},
        ]

        with (
            patch("app.ingestion.tri.os.environ.get", return_value="SESSION=abc"),
            patch("app.ingestion.tri.requests.Session") as mock_session_cls,
        ):
            mock_http = MagicMock()
            mock_http.post.return_value = self._tri_response(rows_2026)
            mock_session_cls.return_value = mock_http

            fetch_tri_range(bm_name, 2026, 1, 2026, 3, db=seeded_db)

        stored = seeded_db.query(BenchmarkMonthlyReturn).order_by(BenchmarkMonthlyReturn.month_year).all()
        # Jan has no prior month in this data so only Feb and Mar get returns
        assert len(stored) == 2
        assert all(r.source == "tri" for r in stored)
        assert stored[0].month_year == date(2026, 2, 1)
        assert stored[1].month_year == date(2026, 3, 1)

    def test_skips_unknown_benchmark_slug(self, seeded_db):
        # Should log error and return without raising
        with patch("app.ingestion.tri.os.environ.get", return_value="SESSION=abc"):
            fetch_tri_range("Unknown Benchmark XYZ", 2026, 1, 2026, 3, db=seeded_db)
        assert seeded_db.query(BenchmarkMonthlyReturn).count() == 0

    def test_missing_cookie_env_writes_failed_log(self, seeded_db):
        from app.core.constants import BENCHMARKS
        bm_name = BENCHMARKS["nifty_100"]

        with patch("app.ingestion.tri.os.environ.get", return_value=""):
            fetch_tri_range(bm_name, 2026, 1, 2026, 3, db=seeded_db)

        log = seeded_db.query(IngestionLog).first()
        assert log is not None
        assert log.status == "failed"
        assert "NIFTYINDICES_COOKIE_STRING" in log.error_message

    def test_idempotent_on_rerun(self, seeded_db):
        from app.core.constants import BENCHMARKS
        bm_name = BENCHMARKS["nifty_100"]

        rows = [
            {"Date": "31 Jan 2026", "TotalReturnsIndex": "10000.0", "NTR_Value": "-"},
            {"Date": "28 Feb 2026", "TotalReturnsIndex": "10200.0", "NTR_Value": "-"},
        ]

        with (
            patch("app.ingestion.tri.os.environ.get", return_value="SESSION=abc"),
            patch("app.ingestion.tri.requests.Session") as mock_session_cls,
        ):
            mock_http = MagicMock()
            mock_http.post.return_value = self._tri_response(rows)
            mock_session_cls.return_value = mock_http

            fetch_tri_range(bm_name, 2026, 1, 2026, 2, db=seeded_db)
            fetch_tri_range(bm_name, 2026, 1, 2026, 2, db=seeded_db)  # rerun

        assert seeded_db.query(BenchmarkMonthlyReturn).count() == 1  # no duplicates

    def test_custom_source_tag(self, seeded_db):
        from app.core.constants import BENCHMARKS
        bm_name = BENCHMARKS["nifty_100"]

        rows = [
            {"Date": "31 Jan 2026", "TotalReturnsIndex": "10000.0", "NTR_Value": "-"},
            {"Date": "28 Feb 2026", "TotalReturnsIndex": "10100.0", "NTR_Value": "-"},
        ]

        with (
            patch("app.ingestion.tri.os.environ.get", return_value="SESSION=abc"),
            patch("app.ingestion.tri.requests.Session") as mock_session_cls,
        ):
            mock_http = MagicMock()
            mock_http.post.return_value = self._tri_response(rows)
            mock_session_cls.return_value = mock_http

            fetch_tri_range(bm_name, 2026, 1, 2026, 2, db=seeded_db, source="mcwb")

        row = seeded_db.query(BenchmarkMonthlyReturn).first()
        assert row.source == "mcwb"
