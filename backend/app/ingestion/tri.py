"""
TRI (Total Return Index) ingestion — niftyindices.com Backpage API.

Endpoint: POST /Backpage.aspx/getTotalReturnIndexString
Auth: browser-extracted Akamai cookies stored in NIFTYINDICES_COOKIE_STRING env var
      Format: "KEY=val; KEY2=val2" (copy from browser DevTools → Network → Request Headers)

Fetches daily TRI values year by year, converts to monthly returns (last trading day
per month), and stores in benchmark_monthly_returns with source='tri'.

Cookie rotation: Akamai cookies expire after a few hours. Update NIFTYINDICES_COOKIE_STRING
in the .env file / Docker environment when fetch returns empty arrays.
"""
import json
import logging
import os
import time
from datetime import date, datetime
from typing import Optional

import requests
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.constants import BENCHMARKS
from app.db.models import Benchmark, BenchmarkMonthlyReturn, IngestionLog
from app.db.session import SessionLocal

logger = logging.getLogger(__name__)

TRI_URL = "https://www.niftyindices.com/Backpage.aspx/getTotalReturnIndexString"

_TRI_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/149.0.0.0 Safari/537.36"
    ),
    "Content-Type": "application/json; charset=UTF-8",
    "Accept": "application/json, text/javascript, */*; q=0.01",
    "Referer": "https://www.niftyindices.com/reports/historical-data",
    "X-Requested-With": "XMLHttpRequest",
    "Origin": "https://www.niftyindices.com",
}

# Maps benchmark slug (from constants.py) → index name used by the TRI endpoint
_INDEX_NAME_MAP: dict[str, str] = {
    BENCHMARKS["nifty_100"]:        "NIFTY 100",
    BENCHMARKS["nifty_midcap_150"]: "NIFTY MIDCAP 150",
    BENCHMARKS["nifty_500"]:        "NIFTY 500",
}


# ---------------------------------------------------------------------------
# Cookie helpers
# ---------------------------------------------------------------------------

def _parse_cookie_string(cookie_str: str) -> dict[str, str]:
    """Parse 'KEY=val; KEY2=val2' into a dict."""
    cookies: dict[str, str] = {}
    for part in cookie_str.split(";"):
        part = part.strip()
        if "=" in part:
            k, _, v = part.partition("=")
            cookies[k.strip()] = v.strip()
    return cookies


def _load_cookies() -> dict[str, str]:
    cookie_str = os.environ.get("NIFTYINDICES_COOKIE_STRING", "").strip()
    if not cookie_str:
        raise RuntimeError(
            "NIFTYINDICES_COOKIE_STRING env var is not set. "
            "Copy cookies from browser DevTools and set the env var."
        )
    return _parse_cookie_string(cookie_str)


# ---------------------------------------------------------------------------
# HTTP fetch — one calendar year per call
# ---------------------------------------------------------------------------

def _fetch_tri_year(
    http: requests.Session,
    index_name: str,
    year: int,
    cookies: dict[str, str],
    end_date: Optional[date] = None,
) -> list[dict]:
    """
    Fetch daily TRI rows for one calendar year.
    end_date caps the end (used for the current year to avoid requesting future dates).
    Returns list of {"Date": "15 Jun 2026", "TotalReturnsIndex": "34380.66", ...} dicts.
    """
    start = date(year, 1, 1)
    end = min(date(year, 12, 31), end_date or date(year, 12, 31))

    payload = {
        "cinfo": json.dumps({
            "name":      index_name,
            "startDate": start.strftime("%d-%b-%Y"),
            "endDate":   end.strftime("%d-%b-%Y"),
            "indexName": index_name,
        })
    }

    try:
        resp = http.post(
            TRI_URL,
            json=payload,
            headers=_TRI_HEADERS,
            cookies=cookies,
            timeout=30,
        )
        resp.raise_for_status()
        raw = json.loads(resp.text)
        rows = json.loads(raw["d"])
        logger.info("TRI %s %d: %d rows", index_name, year, len(rows))
        return rows
    except Exception as exc:
        logger.error("TRI %s %d: fetch failed — %s", index_name, year, exc)
        raise


# ---------------------------------------------------------------------------
# Daily → monthly conversion
# ---------------------------------------------------------------------------

def _daily_to_monthly(rows: list[dict]) -> list[tuple[date, float]]:
    """
    Convert daily TRI rows to monthly returns.

    Steps:
    1. Parse each row's Date + TotalReturnsIndex.
    2. Group by (year, month), keep last date per group (= last trading day).
    3. Sort months chronologically.
    4. Return = (TRI_this_month / TRI_prev_month) - 1, starting from month 2.

    Returns list of (month_year_as_date(year, month, 1), monthly_return).
    """
    # Build month → (last_date, TRI) map
    monthly: dict[tuple[int, int], tuple[date, float]] = {}
    for row in rows:
        try:
            d = datetime.strptime(row["Date"].strip(), "%d %b %Y").date()
            tri = float(row["TotalReturnsIndex"])
        except (KeyError, ValueError):
            continue
        key = (d.year, d.month)
        if key not in monthly or d > monthly[key][0]:
            monthly[key] = (d, tri)

    sorted_keys = sorted(monthly.keys())
    result: list[tuple[date, float]] = []
    for i in range(1, len(sorted_keys)):
        cur_key  = sorted_keys[i]
        prev_key = sorted_keys[i - 1]
        cur_tri  = monthly[cur_key][1]
        prev_tri = monthly[prev_key][1]
        if prev_tri == 0:
            continue
        month_return = (cur_tri / prev_tri) - 1
        result.append((date(cur_key[0], cur_key[1], 1), month_return))

    return result


# ---------------------------------------------------------------------------
# DB write helpers
# ---------------------------------------------------------------------------

def _get_benchmark_id(benchmark_name: str, db: Session) -> Optional[int]:
    row = db.query(Benchmark).filter_by(index_name=benchmark_name).first()
    return row.id if row else None


def _insert_monthly_returns(
    db: Session,
    benchmark_id: int,
    monthly: list[tuple[date, float]],
    source: str,
) -> int:
    inserted = 0
    for month_year, monthly_return in monthly:
        sp = db.begin_nested()
        try:
            db.add(BenchmarkMonthlyReturn(
                benchmark_id=benchmark_id,
                month_year=month_year,
                monthly_return=round(monthly_return, 6),
                source=source,
            ))
            db.flush()
            sp.commit()
            inserted += 1
        except IntegrityError:
            sp.rollback()
    return inserted


def _write_log(
    db: Session,
    source: str,
    last_date: date,
    status: str,
    error: Optional[str] = None,
) -> None:
    db.add(IngestionLog(
        source=source,
        fund_id=None,
        last_fetched_date=last_date,
        status=status,
        error_message=error,
    ))
    db.commit()


# ---------------------------------------------------------------------------
# Public entry point
# ---------------------------------------------------------------------------

def fetch_tri_range(
    benchmark_slug: str,
    start_year: int,
    start_month: int,
    end_year: int,
    end_month: int,
    db: Optional[Session] = None,
    source: str = "tri",
) -> None:
    """
    Fetch TRI data for a benchmark and store monthly returns in benchmark_monthly_returns.

    Args:
        benchmark_slug: Key from constants.BENCHMARKS (e.g. "Nifty 100 TRI")
        start_year / start_month: Inclusive range start
        end_year / end_month: Inclusive range end
        db: Optional session (creates own if None)
        source: Row tag — 'tri' for official TRI, 'mcwb' reserved for reconstruction

    Requires NIFTYINDICES_COOKIE_STRING env var to be set.
    """
    own_session = db is None
    if own_session:
        db = SessionLocal()

    try:
        index_name = _INDEX_NAME_MAP.get(benchmark_slug)
        if index_name is None:
            logger.error("Unknown benchmark slug '%s' — not in _INDEX_NAME_MAP", benchmark_slug)
            return

        benchmark_id = _get_benchmark_id(benchmark_slug, db)
        if benchmark_id is None:
            logger.error("Benchmark '%s' not found in DB — run seed.py first", benchmark_slug)
            return

        try:
            cookies = _load_cookies()
        except RuntimeError as exc:
            logger.error("%s", exc)
            _write_log(db, "tri", date(end_year, end_month, 1), "failed", str(exc))
            return

        http = requests.Session()
        cap_date = date(end_year, end_month, 28)  # cap slightly inside end month

        all_monthly: list[tuple[date, float]] = []
        prev_last: Optional[tuple[date, float]] = None  # carry last point across years

        for year in range(start_year, end_year + 1):
            try:
                rows = _fetch_tri_year(http, index_name, year, cookies, end_date=cap_date)
                time.sleep(0.5)
            except Exception as exc:
                _write_log(db, "tri", date(year, 1, 1), "failed", str(exc))
                continue

            if not rows:
                logger.warning("TRI %s %d: empty response — cookies may have expired", index_name, year)
                continue

            # Prepend the last point from the previous year so the first month of
            # this year gets a valid prior-month TRI for return computation
            combined = ([{"Date": prev_last[0].strftime("%d %b %Y"), "TotalReturnsIndex": str(prev_last[1])}]
                        if prev_last else []) + rows

            monthly = _daily_to_monthly(combined)
            all_monthly.extend(monthly)

            # Update prev_last to the last daily row of this year.
            # Scan all rows to find the latest date — the API returns rows in
            # descending order, so reversed(rows) alone is not reliable.
            last_d: Optional[date] = None
            last_tri: Optional[float] = None
            for row in rows:
                try:
                    d = datetime.strptime(row["Date"].strip(), "%d %b %Y").date()
                    tri_val = float(row["TotalReturnsIndex"])
                    if last_d is None or d > last_d:
                        last_d, last_tri = d, tri_val
                except (KeyError, ValueError):
                    continue
            if last_d is not None:
                prev_last = (last_d, last_tri)

        # Filter to requested month range
        start_date = date(start_year, start_month, 1)
        end_date_filter = date(end_year, end_month, 1)
        filtered = [(m, r) for m, r in all_monthly if start_date <= m <= end_date_filter]

        if not filtered:
            logger.warning("TRI %s: no monthly returns after filtering — check cookies", index_name)
            _write_log(db, "tri", date(end_year, end_month, 1), "failed", "empty after filter")
            return

        inserted = _insert_monthly_returns(db, benchmark_id, filtered, source)
        db.commit()
        _write_log(db, "tri", date(end_year, end_month, 1), "success")
        logger.info(
            "TRI %s (%s): %d/%d monthly return rows inserted",
            index_name, source, inserted, len(filtered),
        )

    finally:
        if own_session:
            db.close()
