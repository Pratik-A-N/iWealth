"""
Tests for app/ingestion/bhavcopy.py.
HTTP is always mocked — these tests never make real network calls.
"""
import io
import zipfile
from datetime import date
from unittest.mock import MagicMock, patch

import pytest

from app.ingestion.bhavcopy import (
    _parse_bhavcopy,
    fetch_bhavcopy_range,
    get_bhavcopy_config,
)
from app.core.constants import BHAVCOPY_FORMAT_CHANGE


# ---------------------------------------------------------------------------
# Helpers to build fake bhavcopy CSV content
# ---------------------------------------------------------------------------

_PRE_CSV = (
    "SYMBOL,SERIES,OPEN,HIGH,LOW,CLOSE,LAST,PREVCLOSE,TOTTRDQTY,TOTTRDVAL,DATE,TOTALTRADES,ISIN\n"
    "HDFCBANK,EQ,1600,1650,1590,1610.00,1610,1595,500000,806000000,01-JAN-2024,12345,INE040A01034\n"
    "RELIANCE,EQ,2400,2450,2390,2420.00,2420,2395,300000,726000000,01-JAN-2024,9000,INE002A01018\n"
    "HDFC,BE,1800,1820,1790,1805.00,1805,1795,100000,180500000,01-JAN-2024,3000,INE001A01036\n"
)

_POST_CSV = (
    "SYMBOL ,SERIES,OPEN,HIGH,LOW,CLOSE_PRICE,LAST_PRICE,PREV_CLOSE,TTL_TRD_QNTY,TURNOVER_LACS,DATE1\n"
    "HDFCBANK,EQ,1600,1650,1590,1610.00,1610,1595,500000,80600,10-07-2024\n"
    "RELIANCE,EQ,2400,2450,2390,2420.00,2420,2395,300000,72600,10-07-2024\n"
    "HDFC,BE,1800,1820,1790,1805.00,1805,1795,100000,18050,10-07-2024\n"
)


def _make_zip(csv_text: str, inner_name: str = "bhav.csv") -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr(inner_name, csv_text)
    return buf.getvalue()


_ALLOWED = frozenset(["HDFCBANK", "RELIANCE"])  # HDFC excluded (BE series + not in list)


# ---------------------------------------------------------------------------
# get_bhavcopy_config — pure function
# ---------------------------------------------------------------------------

class TestGetBhavCopyConfig:
    def test_pre_format_uses_archives_url(self):
        d = date(2023, 6, 15)
        cfg = get_bhavcopy_config(d)
        assert "archives.nseindia.com" in cfg["url"]
        assert cfg["format"] == "zip"
        assert cfg["date_col"] == "DATE"
        assert cfg["close_col"] == "CLOSE"

    def test_pre_format_url_contains_correct_date_parts(self):
        d = date(2023, 6, 15)
        cfg = get_bhavcopy_config(d)
        assert "2023" in cfg["url"]
        assert "JUN" in cfg["url"]
        assert "15JUN2023" in cfg["url"]

    def test_post_format_uses_nsearchives_url(self):
        d = date(2024, 7, 10)  # after BHAVCOPY_FORMAT_CHANGE
        cfg = get_bhavcopy_config(d)
        assert "nsearchives.nseindia.com" in cfg["url"]
        assert cfg["format"] == "csv"
        assert cfg["date_col"] == "DATE1"
        assert cfg["close_col"] == "CLOSE_PRICE"

    def test_post_format_url_contains_correct_date(self):
        d = date(2024, 7, 10)
        cfg = get_bhavcopy_config(d)
        assert "10072024" in cfg["url"]

    def test_format_change_boundary(self):
        cfg_before = get_bhavcopy_config(BHAVCOPY_FORMAT_CHANGE - __import__('datetime').timedelta(days=1))
        cfg_on     = get_bhavcopy_config(BHAVCOPY_FORMAT_CHANGE)
        assert cfg_before["format"] == "zip"
        assert cfg_on["format"] == "csv"


# ---------------------------------------------------------------------------
# _parse_bhavcopy — pure function
# ---------------------------------------------------------------------------

class TestParseBhavcopy:
    def test_pre_format_filters_eq_series(self):
        cfg = {"format": "zip", "date_col": "DATE", "close_col": "CLOSE"}
        rows = _parse_bhavcopy(_make_zip(_PRE_CSV), cfg, frozenset(["HDFCBANK", "RELIANCE", "HDFC"]))
        symbols = {r["symbol"] for r in rows}
        assert "HDFC" not in symbols  # BE series must be dropped

    def test_pre_format_filters_allowed_symbols(self):
        cfg = {"format": "zip", "date_col": "DATE", "close_col": "CLOSE"}
        rows = _parse_bhavcopy(_make_zip(_PRE_CSV), cfg, _ALLOWED)
        symbols = {r["symbol"] for r in rows}
        assert symbols == {"HDFCBANK", "RELIANCE"}

    def test_pre_format_parses_close_price(self):
        cfg = {"format": "zip", "date_col": "DATE", "close_col": "CLOSE"}
        rows = _parse_bhavcopy(_make_zip(_PRE_CSV), cfg, frozenset(["HDFCBANK"]))
        assert len(rows) == 1
        assert rows[0]["close_price"] == pytest.approx(1610.00, abs=0.01)

    def test_pre_format_parses_date(self):
        cfg = {"format": "zip", "date_col": "DATE", "close_col": "CLOSE"}
        rows = _parse_bhavcopy(_make_zip(_PRE_CSV), cfg, frozenset(["HDFCBANK"]))
        assert rows[0]["date"] == date(2024, 1, 1)

    def test_post_format_direct_csv(self):
        cfg = {"format": "csv", "date_col": "DATE1", "close_col": "CLOSE_PRICE"}
        rows = _parse_bhavcopy(_POST_CSV.encode(), cfg, _ALLOWED)
        symbols = {r["symbol"] for r in rows}
        assert symbols == {"HDFCBANK", "RELIANCE"}

    def test_post_format_filters_eq_series(self):
        cfg = {"format": "csv", "date_col": "DATE1", "close_col": "CLOSE_PRICE"}
        rows = _parse_bhavcopy(_POST_CSV.encode(), cfg, frozenset(["HDFCBANK", "RELIANCE", "HDFC"]))
        symbols = {r["symbol"] for r in rows}
        assert "HDFC" not in symbols

    def test_series_stored_in_row(self):
        cfg = {"format": "zip", "date_col": "DATE", "close_col": "CLOSE"}
        rows = _parse_bhavcopy(_make_zip(_PRE_CSV), cfg, frozenset(["HDFCBANK"]))
        assert rows[0]["series"] == "EQ"

    def test_empty_allowed_symbols_returns_no_rows(self):
        cfg = {"format": "zip", "date_col": "DATE", "close_col": "CLOSE"}
        rows = _parse_bhavcopy(_make_zip(_PRE_CSV), cfg, frozenset())
        assert rows == []


# ---------------------------------------------------------------------------
# fetch_bhavcopy_range — HTTP + DB (both mocked)
# ---------------------------------------------------------------------------

class TestFetchBhavCopyRange:
    def _fake_resp(self, csv_text: str, is_zip: bool = True):
        resp = MagicMock()
        resp.content = _make_zip(csv_text) if is_zip else csv_text.encode()
        resp.raise_for_status.return_value = None
        return resp

    def test_404_is_warning_only_not_a_failure(self, seeded_db):
        """
        A 404 from NSE means non-trading day.
        fetch_bhavcopy_range must continue past it without writing a failed log.
        """
        with patch("app.ingestion.bhavcopy.requests.get") as mock_get, \
             patch("app.ingestion.bhavcopy.time.sleep"):
            # Return 404 for the single day in range
            resp_404 = MagicMock()
            resp_404.status_code = 404
            mock_get.return_value = resp_404

            fetch_bhavcopy_range(date(2026, 6, 14), date(2026, 6, 14), db=seeded_db)

        from app.db.models import IngestionLog
        failed = seeded_db.query(IngestionLog).filter_by(status="failed").all()
        assert len(failed) == 0  # 404 is NOT a failure

    def test_writes_success_log_on_good_response(self, seeded_db):
        """A successful fetch writes status='success' to ingestion_log."""
        from datetime import date as dt
        from app.db.models import BenchmarkConstituent, Benchmark

        # Add a constituent so allowed_symbols is non-empty
        bm = seeded_db.query(Benchmark).first()
        seeded_db.add(BenchmarkConstituent(
            benchmark_id=bm.id,
            symbol="HDFCBANK",
            weight=0.08,
            month_year=dt(2024, 1, 1),
        ))
        seeded_db.commit()

        # Use a pre-format-change date so the "zip" branch is exercised
        csv_text = (
            "SYMBOL,SERIES,OPEN,HIGH,LOW,CLOSE,LAST,PREVCLOSE,TOTTRDQTY,TOTTRDVAL,DATE,TOTALTRADES,ISIN\n"
            "HDFCBANK,EQ,1600,1650,1590,1610.00,1610,1595,500000,806000000,15-JAN-2024,12345,INE040A01034\n"
        )
        fake_resp = self._fake_resp(csv_text, is_zip=True)
        with patch("app.ingestion.bhavcopy.requests.get", return_value=fake_resp), \
             patch("app.ingestion.bhavcopy.time.sleep"):
            fetch_bhavcopy_range(date(2024, 1, 15), date(2024, 1, 15), db=seeded_db)

        from app.db.models import IngestionLog
        logs = seeded_db.query(IngestionLog).filter_by(source="bhavcopy", status="success").all()
        assert len(logs) == 1
