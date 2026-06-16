"""
Tests for app/ingestion/mcwb.py.
HTTP is always mocked — no real network calls.
"""
import io
import zipfile
from datetime import date
from unittest.mock import MagicMock, patch

import pandas as pd
import pytest

from app.core.constants import BENCHMARKS
from app.ingestion.mcwb import (
    _get_mcwb_url,
    _parse_mcwb_zip,
    _parse_static_csv,
    fetch_mcwb_month,
    fetch_static_constituents,
    fetch_static_constituents_range,
)

_BM_ID_MAP = {
    BENCHMARKS["nifty_100"]:        1,
    BENCHMARKS["nifty_midcap_150"]: 2,
    BENCHMARKS["nifty_500"]:        3,
}

# ---------------------------------------------------------------------------
# CSV builders — mirror the real niftyindices.com format
# ---------------------------------------------------------------------------

_MCWB_HEADER = (
    "Sr. No,Security Symbol,Security Name,Basic Industry,"
    "Equity Capital (In Rs.),Index Market Capitalisation (Rs. Crores),"
    "Weightage (%),Beta,R2,Volatility (%),Monthly Return,Avg. Impact Cost (%)"
)


def _mcwb_csv_bytes(rows: list[tuple]) -> bytes:
    """
    Build a fake nifty50_mcwb.csv / niftynext50_mcwb.csv.
    rows: list of (symbol, name, industry, mcap_crores)
    Real file has title row + blank row + header at index 2.
    """
    lines = [
        "Annexure — Nifty 50 Index : May 2026,,,,,,,,,,,",
        ",,,,,,,,,,,",
        _MCWB_HEADER,
    ]
    for i, (sym, name, ind, mcap) in enumerate(rows, 1):
        lines.append(f"{i},{sym},{name},{ind},100000000,{mcap},5.0,1.0,0.5,2.0,5.0,0.02")
    return "\n".join(lines).encode()


def _make_mcwb_zip(nifty50_rows: list[tuple], niftynext50_rows: list[tuple]) -> bytes:
    """Build a fake MCWB ZIP containing both CSVs."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("nifty50_mcwb.csv",     _mcwb_csv_bytes(nifty50_rows))
        zf.writestr("niftynext50_mcwb.csv", _mcwb_csv_bytes(niftynext50_rows))
    return buf.getvalue()


_STATIC_CSV_HEADER = "Company Name,Industry,Symbol,Series,ISIN Code"


def _static_csv_bytes(rows: list[tuple]) -> bytes:
    """
    rows: list of (company, industry, symbol, series)
    """
    lines = [_STATIC_CSV_HEADER]
    for company, industry, symbol, series in rows:
        lines.append(f"{company},{industry},{symbol},{series},INE000X00000")
    return "\n".join(lines).encode()


# ---------------------------------------------------------------------------
# _get_mcwb_url
# ---------------------------------------------------------------------------

class TestGetMcwbUrl:
    def test_lowercase_month_abbreviation(self):
        url = _get_mcwb_url(2024, 3)
        assert "mar" in url

    def test_two_digit_year(self):
        url = _get_mcwb_url(2024, 3)
        assert "24" in url
        assert "2024" not in url

    def test_all_12_months(self):
        abbrs = ["jan","feb","mar","apr","may","jun","jul","aug","sep","oct","nov","dec"]
        for m, abbr in enumerate(abbrs, start=1):
            assert abbr in _get_mcwb_url(2024, m)

    def test_url_contains_zip_extension(self):
        assert _get_mcwb_url(2026, 5).endswith(".zip")

    def test_url_contains_niftyindices_domain(self):
        assert "niftyindices.com" in _get_mcwb_url(2026, 5)


# ---------------------------------------------------------------------------
# _parse_mcwb_zip
# ---------------------------------------------------------------------------

class TestParseMcwbZip:
    def _zip(self, n50=None, nn50=None):
        n50  = n50  or [("RELIANCE", "Reliance Industries", "Energy", 200000.0)]
        nn50 = nn50 or [("ABB",      "ABB India",           "Capital Goods", 50000.0)]
        return _make_mcwb_zip(n50, nn50)

    def test_returns_rows_from_both_csvs(self):
        rows = _parse_mcwb_zip(self._zip(), benchmark_id=1, year=2026, month=5)
        symbols = {r["symbol"] for r in rows}
        assert "RELIANCE" in symbols
        assert "ABB" in symbols

    def test_drops_dummy_symbols(self):
        n50 = [("RELIANCE", "Reliance", "Energy", 200000.0), ("DUMMY", "Dummy", "", 0.0)]
        rows = _parse_mcwb_zip(_make_mcwb_zip(n50, [("ABB", "ABB", "Capital", 50000.0)]),
                               benchmark_id=1, year=2026, month=5)
        assert "DUMMY" not in {r["symbol"] for r in rows}

    def test_weights_computed_from_market_cap_not_csv_weightage(self):
        # n50: mcap=200000, nn50: mcap=50000 → total=250000
        # RELIANCE weight = 200000/250000 = 0.8, ABB = 0.2
        rows = _parse_mcwb_zip(self._zip(), benchmark_id=1, year=2026, month=5)
        by_sym = {r["symbol"]: r["weight"] for r in rows}
        assert by_sym["RELIANCE"] == pytest.approx(0.8, abs=1e-4)
        assert by_sym["ABB"]      == pytest.approx(0.2, abs=1e-4)

    def test_weights_sum_to_one(self):
        n50  = [("A", "Co A", "Sector", 100.0), ("B", "Co B", "Sector", 200.0)]
        nn50 = [("C", "Co C", "Sector",  50.0), ("D", "Co D", "Sector", 150.0)]
        rows = _parse_mcwb_zip(_make_mcwb_zip(n50, nn50), benchmark_id=1, year=2026, month=5)
        assert sum(r["weight"] for r in rows) == pytest.approx(1.0, abs=1e-4)

    def test_weight_is_decimal_not_percentage(self):
        rows = _parse_mcwb_zip(self._zip(), benchmark_id=1, year=2026, month=5)
        for r in rows:
            assert r["weight"] < 1.0

    def test_month_year_is_first_of_month(self):
        rows = _parse_mcwb_zip(self._zip(), benchmark_id=1, year=2026, month=5)
        for r in rows:
            assert r["month_year"] == date(2026, 5, 1)

    def test_benchmark_id_set_on_all_rows(self):
        rows = _parse_mcwb_zip(self._zip(), benchmark_id=7, year=2026, month=5)
        assert all(r["benchmark_id"] == 7 for r in rows)

    def test_raises_if_csv_missing_from_zip(self):
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as zf:
            zf.writestr("random_file.csv", b"junk")
        with pytest.raises(ValueError, match="Unrecognised CSV files"):
            _parse_mcwb_zip(buf.getvalue(), benchmark_id=1, year=2026, month=5)

    def test_handles_old_filenames_pre2020(self):
        """pre-2020 ZIPs use niftymcwb.csv + jrniftymcwb.csv."""
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as zf:
            zf.writestr("niftymcwb.csv",   _mcwb_csv_bytes([("RELIANCE", "R", "Energy", 200.0)]))
            zf.writestr("jrniftymcwb.csv", _mcwb_csv_bytes([("ABB",      "A", "Cap",    50.0)]))
        rows = _parse_mcwb_zip(buf.getvalue(), benchmark_id=1, year=2015, month=3)
        assert {r["symbol"] for r in rows} == {"RELIANCE", "ABB"}

    def test_handles_files_in_subdirectory(self):
        """Some ZIPs nest CSVs in a subdirectory e.g. mcwb_jan13/niftymcwb.csv."""
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as zf:
            zf.writestr("mcwb_jan13/niftymcwb.csv",   _mcwb_csv_bytes([("RELIANCE", "R", "E", 200.0)]))
            zf.writestr("mcwb_jan13/jrniftymcwb.csv", _mcwb_csv_bytes([("ABB",      "A", "C", 50.0)]))
        rows = _parse_mcwb_zip(buf.getvalue(), benchmark_id=1, year=2013, month=1)
        assert len(rows) == 2

    def test_company_name_and_industry_stored(self):
        rows = _parse_mcwb_zip(self._zip(), benchmark_id=1, year=2026, month=5)
        rel = next(r for r in rows if r["symbol"] == "RELIANCE")
        assert rel["company_name"] == "Reliance Industries"
        assert rel["industry"] == "Energy"


# ---------------------------------------------------------------------------
# _parse_static_csv
# ---------------------------------------------------------------------------

class TestParseStaticCsv:
    def _csv(self, rows=None):
        rows = rows or [
            ("HDFC Bank", "Financial Services", "HDFCBANK", "EQ"),
            ("Infosys",   "IT",                 "INFY",     "EQ"),
            ("Tata Steel","Metals",              "TATASTEEL","EQ"),
        ]
        return _static_csv_bytes(rows)

    def test_equal_weight_assigned(self):
        rows = _parse_static_csv(self._csv(), "Nifty Midcap 150 TRI", benchmark_id=2,
                                 year=2026, month=6)
        expected = pytest.approx(1 / 3, abs=1e-4)
        assert all(r["weight"] == expected for r in rows)

    def test_weights_sum_to_one(self):
        rows = _parse_static_csv(self._csv(), "Nifty 500 TRI", benchmark_id=3,
                                 year=2026, month=6)
        assert sum(r["weight"] for r in rows) == pytest.approx(1.0, abs=1e-3)

    def test_only_eq_series_kept(self):
        rows_data = [
            ("HDFC Bank", "Financial", "HDFCBANK", "EQ"),
            ("Govt Bond", "Debt",      "GB001",    "GS"),
            ("Tata BE",   "Auto",      "TATAMOTORS","BE"),
        ]
        rows = _parse_static_csv(_static_csv_bytes(rows_data), "Nifty 500 TRI",
                                 benchmark_id=3, year=2026, month=6)
        symbols = {r["symbol"] for r in rows}
        assert symbols == {"HDFCBANK"}

    def test_month_year_is_first_of_month(self):
        rows = _parse_static_csv(self._csv(), "Nifty Midcap 150 TRI", benchmark_id=2,
                                 year=2026, month=6)
        assert all(r["month_year"] == date(2026, 6, 1) for r in rows)

    def test_benchmark_id_set_on_all_rows(self):
        rows = _parse_static_csv(self._csv(), "Nifty 500 TRI", benchmark_id=9,
                                 year=2026, month=6)
        assert all(r["benchmark_id"] == 9 for r in rows)

    def test_returns_empty_list_for_no_eq_rows(self):
        rows_data = [("Bond", "Debt", "GB001", "GS")]
        rows = _parse_static_csv(_static_csv_bytes(rows_data), "Nifty 500 TRI",
                                 benchmark_id=3, year=2026, month=6)
        assert rows == []


# ---------------------------------------------------------------------------
# fetch_mcwb_month — HTTP + DB mocked
# ---------------------------------------------------------------------------

class TestFetchMcwbMonth:
    def _fake_zip(self):
        return _make_mcwb_zip(
            [("RELIANCE", "Reliance Industries", "Energy", 200000.0)],
            [("ABB",      "ABB India",           "Capital Goods", 50000.0)],
        )

    def test_inserts_constituents(self, seeded_db):
        fake_resp = MagicMock()
        fake_resp.content = self._fake_zip()
        fake_resp.raise_for_status.return_value = None

        with patch("app.ingestion.mcwb.requests.get", return_value=fake_resp), \
             patch("app.ingestion.mcwb.time.sleep"):
            fetch_mcwb_month(2026, 5, db=seeded_db)

        from app.db.models import BenchmarkConstituent
        rows = seeded_db.query(BenchmarkConstituent).all()
        assert len(rows) == 2

    def test_writes_success_log(self, seeded_db):
        fake_resp = MagicMock()
        fake_resp.content = self._fake_zip()
        fake_resp.raise_for_status.return_value = None

        with patch("app.ingestion.mcwb.requests.get", return_value=fake_resp), \
             patch("app.ingestion.mcwb.time.sleep"):
            fetch_mcwb_month(2026, 5, db=seeded_db)

        from app.db.models import IngestionLog
        log = seeded_db.query(IngestionLog).filter_by(source="mcwb", status="success").first()
        assert log is not None

    def test_writes_failure_log_on_http_error(self, seeded_db):
        import requests as req
        fake_resp = MagicMock()
        fake_resp.raise_for_status.side_effect = req.HTTPError("503")

        with patch("app.ingestion.mcwb.requests.get", return_value=fake_resp), \
             patch("app.ingestion.mcwb.time.sleep"):
            fetch_mcwb_month(2026, 5, db=seeded_db)

        from app.db.models import IngestionLog
        log = seeded_db.query(IngestionLog).filter_by(source="mcwb", status="failed").first()
        assert log is not None

    def test_idempotent_on_duplicate_month(self, seeded_db):
        fake_resp = MagicMock()
        fake_resp.content = self._fake_zip()
        fake_resp.raise_for_status.return_value = None

        with patch("app.ingestion.mcwb.requests.get", return_value=fake_resp), \
             patch("app.ingestion.mcwb.time.sleep"):
            fetch_mcwb_month(2026, 5, db=seeded_db)
            fetch_mcwb_month(2026, 5, db=seeded_db)

        from app.db.models import BenchmarkConstituent
        rows = seeded_db.query(BenchmarkConstituent).all()
        assert len(rows) == 2  # no duplicates


# ---------------------------------------------------------------------------
# fetch_static_constituents — HTTP + DB mocked
# ---------------------------------------------------------------------------

class TestFetchStaticConstituents:
    def _fake_csv(self, n=3):
        rows = [(f"Company {i}", "Sector", f"SYM{i}", "EQ") for i in range(n)]
        return _static_csv_bytes(rows)

    def test_inserts_rows_for_both_benchmarks(self, seeded_db):
        fake_resp = MagicMock()
        fake_resp.content = self._fake_csv(3)
        fake_resp.raise_for_status.return_value = None

        with patch("app.ingestion.mcwb.requests.get", return_value=fake_resp), \
             patch("app.ingestion.mcwb.time.sleep"):
            fetch_static_constituents(2026, 6, db=seeded_db)

        from app.db.models import BenchmarkConstituent
        rows = seeded_db.query(BenchmarkConstituent).all()
        # 3 rows × 2 benchmarks (midcap150 + nifty500)
        assert len(rows) == 6

    def test_writes_success_log(self, seeded_db):
        fake_resp = MagicMock()
        fake_resp.content = self._fake_csv()
        fake_resp.raise_for_status.return_value = None

        with patch("app.ingestion.mcwb.requests.get", return_value=fake_resp), \
             patch("app.ingestion.mcwb.time.sleep"):
            fetch_static_constituents(2026, 6, db=seeded_db)

        from app.db.models import IngestionLog
        logs = seeded_db.query(IngestionLog).filter_by(source="mcwb_static", status="success").all()
        assert len(logs) == 2  # one per benchmark

    def test_equal_weights_stored(self, seeded_db):
        fake_resp = MagicMock()
        fake_resp.content = self._fake_csv(4)
        fake_resp.raise_for_status.return_value = None

        with patch("app.ingestion.mcwb.requests.get", return_value=fake_resp), \
             patch("app.ingestion.mcwb.time.sleep"):
            fetch_static_constituents(2026, 6, db=seeded_db)

        from app.db.models import BenchmarkConstituent
        rows = seeded_db.query(BenchmarkConstituent).all()
        for row in rows:
            assert float(row.weight) == pytest.approx(0.25, abs=1e-4)


# ---------------------------------------------------------------------------
# fetch_static_constituents_range — replicates same CSV across months
# ---------------------------------------------------------------------------

class TestFetchStaticConstituentsRange:
    def _fake_csv(self, n=3):
        rows = [(f"Company {i}", "Sector", f"SYM{i}", "EQ") for i in range(n)]
        return _static_csv_bytes(rows)

    def test_inserts_rows_for_each_month_in_range(self, seeded_db):
        fake_resp = MagicMock()
        fake_resp.content = self._fake_csv(2)
        fake_resp.raise_for_status.return_value = None

        with patch("app.ingestion.mcwb.requests.get", return_value=fake_resp), \
             patch("app.ingestion.mcwb.time.sleep"):
            fetch_static_constituents_range(2026, 4, 2026, 6, db=seeded_db)

        from app.db.models import BenchmarkConstituent
        rows = seeded_db.query(BenchmarkConstituent).all()
        # 3 months × 2 stocks × 2 benchmarks (midcap150 + nifty500)
        assert len(rows) == 12

    def test_fetches_csv_once_per_benchmark_not_per_month(self, seeded_db):
        fake_resp = MagicMock()
        fake_resp.content = self._fake_csv(2)
        fake_resp.raise_for_status.return_value = None

        with patch("app.ingestion.mcwb.requests.get", return_value=fake_resp) as mock_get, \
             patch("app.ingestion.mcwb.time.sleep"):
            fetch_static_constituents_range(2026, 1, 2026, 3, db=seeded_db)

        # 2 CSVs fetched regardless of 3-month range
        assert mock_get.call_count == 2

    def test_distinct_month_years_stored(self, seeded_db):
        fake_resp = MagicMock()
        fake_resp.content = self._fake_csv(2)
        fake_resp.raise_for_status.return_value = None

        with patch("app.ingestion.mcwb.requests.get", return_value=fake_resp), \
             patch("app.ingestion.mcwb.time.sleep"):
            fetch_static_constituents_range(2026, 4, 2026, 6, db=seeded_db)

        from app.db.models import BenchmarkConstituent
        from sqlalchemy import func
        months = seeded_db.query(BenchmarkConstituent.month_year).distinct().all()
        month_set = {m[0] for m in months}
        from datetime import date
        assert date(2026, 4, 1) in month_set
        assert date(2026, 5, 1) in month_set
        assert date(2026, 6, 1) in month_set
