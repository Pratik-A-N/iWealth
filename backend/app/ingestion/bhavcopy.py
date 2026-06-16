"""
NSE Bhavcopy fetcher with pre/post Jul-2024 format switcher.
Downloads daily equity price files, filters to benchmark constituent symbols.
"""
import io
import logging
import time
import zipfile
from calendar import monthrange
from datetime import date, timedelta
from typing import Optional

from dateutil.relativedelta import relativedelta

import pandas as pd
import requests
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.constants import BHAVCOPY_FORMAT_CHANGE, AMFI_USER_AGENT
from app.db.models import BenchmarkConstituent, IngestionLog, StockPrice
from app.db.session import SessionLocal

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Config factory (pure — unit-testable)
# ---------------------------------------------------------------------------

def get_bhavcopy_config(fetch_date: date) -> dict:
    """
    Return URL + column-name config for the given date.
    Format changed on 2024-07-08:
      - Pre:  ZIP from archives.nseindia.com, DATE / CLOSE columns
      - Post: CSV from nsearchives.nseindia.com, DATE1 / CLOSE_PRICE columns
    """
    if fetch_date < BHAVCOPY_FORMAT_CHANGE:
        return {
            "url": (
                f"https://archives.nseindia.com/content/historical/EQUITIES/"
                f"{fetch_date.year}/{fetch_date.strftime('%b').upper()}/"
                f"cm{fetch_date.strftime('%d%b%Y').upper()}bhav.csv.zip"
            ),
            "format": "zip",
            "date_col": "TIMESTAMP",
            "close_col": "CLOSE",
        }
    return {
        "url": (
            f"https://nsearchives.nseindia.com/products/content/"
            f"sec_bhavdata_full_{fetch_date.strftime('%d%m%Y')}.csv"
        ),
        "format": "csv",
        "date_col": "DATE1",
        "close_col": "CLOSE_PRICE",
    }


# ---------------------------------------------------------------------------
# HTTP helper
# ---------------------------------------------------------------------------

def _http_get(url: str, headers: dict = None, allow_404: bool = False) -> Optional[requests.Response]:
    """
    GET with 3 retries at 2 s / 4 s / 8 s backoff.
    If allow_404 is True, returns None on 404 instead of raising.
    """
    backoffs = [2, 4, 8]
    last_exc: Exception = RuntimeError("no attempts made")
    for attempt in range(4):
        if attempt:
            delay = backoffs[attempt - 1]
            logger.warning("HTTP retry %d/3 in %ds: %s", attempt, delay, url)
            time.sleep(delay)
        try:
            resp = requests.get(url, headers=headers or {}, timeout=30)
            if allow_404 and resp.status_code == 404:
                return None
            resp.raise_for_status()
            return resp
        except requests.HTTPError as exc:
            if allow_404 and exc.response is not None and exc.response.status_code == 404:
                return None
            last_exc = exc
            logger.warning("HTTP attempt %d failed: %s", attempt + 1, exc)
        except requests.RequestException as exc:
            last_exc = exc
            logger.warning("HTTP attempt %d failed: %s", attempt + 1, exc)
    raise last_exc


# ---------------------------------------------------------------------------
# Parser (pure — no DB, unit-testable)
# ---------------------------------------------------------------------------

def _parse_bhavcopy(
    content: bytes,
    config: dict,
    allowed_symbols: frozenset[str],
) -> list[dict]:
    """
    Parse bhavcopy bytes into a list of dicts for StockPrice insertion.
    Filters to EQ series and allowed_symbols only.
    """
    if config["format"] == "zip":
        with zipfile.ZipFile(io.BytesIO(content)) as zf:
            csv_names = [n for n in zf.namelist() if n.lower().endswith(".csv")]
            if not csv_names:
                raise ValueError("No CSV found in bhavcopy ZIP")
            csv_bytes = zf.read(csv_names[0])
    else:
        csv_bytes = content

    df = pd.read_csv(io.BytesIO(csv_bytes))
    df.columns = df.columns.str.strip()

    # Filter to EQ series
    if "SERIES" in df.columns:
        df = df[df["SERIES"].str.strip() == "EQ"]
    if df.empty:
        return []

    # Filter to benchmark constituent symbols only
    if "SYMBOL" in df.columns:
        df = df[df["SYMBOL"].str.strip().isin(allowed_symbols)]
    if df.empty:
        return []

    date_col  = config["date_col"]
    close_col = config["close_col"]
    rows: list[dict] = []
    for _, row in df.iterrows():
        try:
            symbol      = str(row["SYMBOL"]).strip()
            series      = str(row.get("SERIES", "EQ")).strip()
            price_date  = pd.to_datetime(str(row[date_col]).strip()).date()
            close_price = round(float(row[close_col]), 2)
            rows.append({
                "symbol":      symbol,
                "series":      series,
                "date":        price_date,
                "close_price": close_price,
            })
        except (ValueError, KeyError) as exc:
            logger.warning("Cannot parse bhavcopy row: %s", exc)
    return rows


# ---------------------------------------------------------------------------
# DB helpers
# ---------------------------------------------------------------------------

def _get_allowed_symbols(db: Session) -> frozenset[str]:
    """Return all unique symbols currently in benchmark_constituents."""
    rows = db.query(BenchmarkConstituent.symbol).distinct().all()
    return frozenset(r[0] for r in rows)


def _insert_stock_rows(db: Session, rows: list[dict]) -> int:
    inserted = 0
    for row in rows:
        sp = db.begin_nested()
        try:
            db.add(StockPrice(**row))
            db.flush()
            sp.commit()
            inserted += 1
        except IntegrityError:
            sp.rollback()
    return inserted


def _write_log(
    db: Session,
    last_date: date,
    status: str,
    error: Optional[str] = None,
) -> None:
    db.add(IngestionLog(
        source="bhavcopy",
        fund_id=None,
        last_fetched_date=last_date,
        status=status,
        error_message=error,
    ))
    db.commit()


# ---------------------------------------------------------------------------
# Public entry point
# ---------------------------------------------------------------------------

def fetch_bhavcopy_range(start: date, end: date, db: Optional[Session] = None) -> None:
    """
    Fetch NSE Bhavcopy for every trading day from start to end.
    404 responses = non-trading day → WARNING only, skip and continue.
    Only symbols present in benchmark_constituents are stored.
    """  # REQUIRES LIVE NETWORK
    own_session = db is None
    if own_session:
        db = SessionLocal()
    try:
        allowed_symbols = _get_allowed_symbols(db)
        if not allowed_symbols:
            logger.warning("No benchmark constituents in DB — bhavcopy will store nothing")

        current = start
        while current <= end:
            config = get_bhavcopy_config(current)
            logger.info("Bhavcopy fetch: %s (%s)", current, config["format"])
            try:
                resp = _http_get(
                    config["url"],
                    headers={"User-Agent": AMFI_USER_AGENT},
                    allow_404=True,
                )
                if resp is None:
                    logger.warning("Bhavcopy 404 for %s — non-trading day, skipping", current)
                    current += timedelta(days=1)
                    continue

                rows = _parse_bhavcopy(resp.content, config, allowed_symbols)
                inserted = _insert_stock_rows(db, rows)
                db.commit()
                _write_log(db, current, "success")
                logger.info("Bhavcopy %s: %d/%d rows inserted", current, inserted, len(rows))

            except Exception as exc:
                db.rollback()
                logger.error("Bhavcopy %s failed: %s", current, exc)
                _write_log(db, current, "failed", str(exc))

            current += timedelta(days=1)
    finally:
        if own_session:
            db.close()


def fetch_bhavcopy_month_ends(start: date, end: date, db: Optional[Session] = None) -> None:
    """
    Fetch only the last trading day of each month between start and end.
    Walks back up to 7 days from month-end to find a real trading day.
    Fetches one extra month before start so MCWB can compute the first month's return.
    54 requests for 4.5 years vs 1100+ for daily — use this for MCWB validation data.
    """
    own_session = db is None
    if own_session:
        db = SessionLocal()
    try:
        allowed_symbols = _get_allowed_symbols(db)
        if not allowed_symbols:
            logger.warning("No benchmark constituents in DB — bhavcopy will store nothing")

        # One month before start so MCWB can compute start-month return
        cursor = date(start.year, start.month, 1) - relativedelta(months=1)
        end_month = date(end.year, end.month, 1)

        while cursor <= end_month:
            year, month = cursor.year, cursor.month
            last_cal_day = date(year, month, monthrange(year, month)[1])

            found = False
            for delta in range(7):
                candidate = last_cal_day - timedelta(days=delta)
                config = get_bhavcopy_config(candidate)
                logger.info("Bhavcopy month-end probe: %s", candidate)
                try:
                    resp = _http_get(
                        config["url"],
                        headers={"User-Agent": AMFI_USER_AGENT},
                        allow_404=True,
                    )
                    if resp is None:
                        continue
                    rows = _parse_bhavcopy(resp.content, config, allowed_symbols)
                    inserted = _insert_stock_rows(db, rows)
                    db.commit()
                    _write_log(db, candidate, "success")
                    logger.info("Bhavcopy month-end %s/%s (%s): %d rows", year, month, candidate, inserted)
                    found = True
                    break
                except Exception as exc:
                    db.rollback()
                    logger.error("Bhavcopy month-end %s failed: %s", candidate, exc)
                    _write_log(db, candidate, "failed", str(exc))
                    break

            if not found:
                logger.warning("No trading day found for %s/%s", year, month)

            cursor += relativedelta(months=1)
    finally:
        if own_session:
            db.close()
