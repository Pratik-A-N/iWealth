"""
MCWB ingestion — two sources, both from niftyindices.com.

Source A — Nifty 100 (monthly ZIP, real market-cap weights):
  URL: .../Market_Capitalisation_Weightage_Beta_for_NIFTY_50_And_NIFTY_Next_50/mcwb_{mon}{yr}.zip
  Contains nifty50_mcwb.csv + niftynext50_mcwb.csv — combined these ARE Nifty 100.
  Weights recomputed from 'Index Market Capitalisation' across both files so they
  sum to 1 within Nifty 100 (each CSV's own Weightage% is relative to its sub-index).

Source B — Nifty Midcap 150 + Nifty 500 (static CSVs, current month only):
  niftyindices.com publishes constituent lists but no weights for these two indices.
  Equal-weight (1/N) is used as an approximation and stored at insert time.
"""
import io
import logging
import time
import zipfile
from datetime import date
from typing import Optional

import pandas as pd
import requests
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.constants import AMFI_USER_AGENT, BENCHMARKS
from app.db.models import Benchmark, BenchmarkConstituent, IngestionLog
from app.db.session import SessionLocal

logger = logging.getLogger(__name__)

MCWB_ZIP_URL = (
    "https://www.niftyindices.com"
    "/Market_Capitalisation_Weightage_Beta_for_NIFTY_50_And_NIFTY_Next_50"
    "/mcwb_{mon}{yr}.zip"
)

STATIC_CSV_URLS = {
    BENCHMARKS["nifty_midcap_150"]: (
        "https://www.niftyindices.com/IndexConstituent/ind_niftymidcap150list.csv"
    ),
    BENCHMARKS["nifty_500"]: (
        "https://www.niftyindices.com/IndexConstituent/ind_nifty500list.csv"
    ),
}

_MONTH_ABBR = ["jan", "feb", "mar", "apr", "may", "jun",
               "jul", "aug", "sep", "oct", "nov", "dec"]

# Two filename formats across history:
#   pre-2020:  niftymcwb.csv + jrniftymcwb.csv
#   2020+:     nifty50_mcwb.csv + niftynext50_mcwb.csv
_CSV_PAIRS = [
    ("nifty50_mcwb.csv",  "niftynext50_mcwb.csv"),  # 2020+
    ("niftymcwb.csv",     "jrniftymcwb.csv"),        # pre-2020
]


# ---------------------------------------------------------------------------
# URL builder (pure — unit-testable)
# ---------------------------------------------------------------------------

def _get_mcwb_url(year: int, month: int) -> str:
    return MCWB_ZIP_URL.format(mon=_MONTH_ABBR[month - 1], yr=str(year)[-2:])


# ---------------------------------------------------------------------------
# HTTP helper
# ---------------------------------------------------------------------------

def _http_get(url: str, headers: dict = None) -> requests.Response:
    """GET with 3 retries at 2 s / 4 s / 8 s backoff. Raises on final failure."""
    backoffs = [2, 4, 8]
    last_exc: Exception = RuntimeError("no attempts made")
    for attempt in range(4):
        if attempt:
            delay = backoffs[attempt - 1]
            logger.warning("HTTP retry %d/3 in %ds: %s", attempt, delay, url)
            time.sleep(delay)
        try:
            resp = requests.get(url, headers=headers or {}, timeout=60)
            resp.raise_for_status()
            return resp
        except requests.RequestException as exc:
            last_exc = exc
            logger.warning("HTTP attempt %d failed: %s", attempt + 1, exc)
    raise last_exc


# ---------------------------------------------------------------------------
# Source A parser — MCWB ZIP → Nifty 100 rows (pure, unit-testable)
# ---------------------------------------------------------------------------

def _parse_mcwb_zip(
    content: bytes,
    benchmark_id: int,
    year: int,
    month: int,
) -> list[dict]:
    """
    Parse MCWB ZIP bytes into BenchmarkConstituent dicts for Nifty 100.
    Handles two historical filename formats:
      - pre-2020:  niftymcwb.csv + jrniftymcwb.csv
      - 2020+:     nifty50_mcwb.csv + niftynext50_mcwb.csv
    Files may live in a subdirectory inside the ZIP — matched by basename.
    Weights recomputed from the market-cap column (name varies by period) so
    they represent true Nifty 100 weights across both sub-index CSVs combined.
    """
    month_year = date(year, month, 1)

    with zipfile.ZipFile(io.BytesIO(content)) as zf:
        # Build basename → full path map (handles subdirectory ZIPs)
        path_map: dict[str, str] = {n.split("/")[-1]: n for n in zf.namelist()}

        # Detect which filename pair is present
        csv_pair = None
        for pair in _CSV_PAIRS:
            if all(f in path_map for f in pair):
                csv_pair = pair
                break
        if csv_pair is None:
            raise ValueError(
                f"Unrecognised CSV files in ZIP: {list(path_map.keys())}"
            )

        frames = []
        for fname in csv_pair:
            df = pd.read_csv(io.BytesIO(zf.read(path_map[fname])), header=2)
            df.columns = df.columns.str.strip()
            frames.append(df)

    combined = pd.concat(frames, ignore_index=True)

    # Drop DUMMY and blank/NaN symbols
    combined = combined[combined["Security Symbol"].notna()]
    combined["_sym"] = combined["Security Symbol"].astype(str).str.strip()
    combined = combined[(combined["_sym"] != "DUMMY") & (combined["_sym"] != "")]

    # Market-cap column varies by period — find by keyword
    mcap_col = next(
        (c for c in combined.columns if "market capitalisation" in c.lower()
         or "market cap" in c.lower()),
        None,
    )
    if mcap_col is None:
        raise ValueError(f"Market cap column not found; got {combined.columns.tolist()}")

    # Industry column varies: 'Industry' (pre-Oct 2025) vs 'Basic Industry' (post)
    industry_col = next(
        (c for c in combined.columns if c.strip().lower() in ("industry", "basic industry")),
        None,
    )

    total_mcap = combined[mcap_col].sum()
    if total_mcap == 0:
        raise ValueError("Total market cap is zero — cannot compute weights")

    rows = []
    for _, row in combined.iterrows():
        try:
            weight = float(round(float(row[mcap_col]) / total_mcap, 6))
            rows.append({
                "benchmark_id": benchmark_id,
                "symbol":       row["_sym"],
                "company_name": str(row.get("Security Name", "")).strip() or None,
                "industry":     str(row[industry_col]).strip() if industry_col else None,
                "weight":       weight,
                "month_year":   month_year,
            })
        except (ValueError, TypeError) as exc:
            logger.warning("Skipping row with bad mcap value: %s", exc)

    return rows


# ---------------------------------------------------------------------------
# Source B parser — static CSV → equal-weight rows (pure, unit-testable)
# ---------------------------------------------------------------------------

def _parse_static_csv(
    content: bytes,
    benchmark_name: str,
    benchmark_id: int,
    year: int,
    month: int,
) -> list[dict]:
    """
    Parse a niftyindices.com static constituent CSV into BenchmarkConstituent dicts.
    No weights are published for these indices — equal weight (1/N) is used.
    """
    month_year = date(year, month, 1)
    df = pd.read_csv(io.BytesIO(content))
    df.columns = df.columns.str.strip()

    df = df[df["Symbol"].notna()]
    df["_sym"] = df["Symbol"].astype(str).str.strip()
    df = df[(df["_sym"] != "") & (df["Series"].astype(str).str.strip() == "EQ")]

    n = len(df)
    if n == 0:
        logger.warning("No EQ rows found in static CSV for %s", benchmark_name)
        return []

    equal_weight = round(1.0 / n, 6)
    logger.info(
        "Static CSV %s: %d constituents, equal weight = %.6f (approx — source has no weights)",
        benchmark_name, n, equal_weight,
    )

    rows = []
    for _, row in df.iterrows():
        rows.append({
            "benchmark_id": benchmark_id,
            "symbol":       row["_sym"],
            "company_name": str(row.get("Company Name", "")).strip() or None,
            "industry":     str(row.get("Industry", "")).strip() or None,
            "weight":       equal_weight,
            "month_year":   month_year,
        })
    return rows


# ---------------------------------------------------------------------------
# DB helpers
# ---------------------------------------------------------------------------

def _get_benchmark_id_map(db: Session) -> dict[str, int]:
    return {bm.index_name: bm.id for bm in db.query(Benchmark).all()}


def _insert_constituent_rows(db: Session, rows: list[dict]) -> int:
    inserted = 0
    for row in rows:
        sp = db.begin_nested()
        try:
            db.add(BenchmarkConstituent(**row))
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
# Public entry points
# ---------------------------------------------------------------------------

def fetch_mcwb_month(year: int, month: int, db: Optional[Session] = None) -> None:
    """Fetch and store Nifty 100 constituents from MCWB ZIP for one month."""
    own_session = db is None
    if own_session:
        db = SessionLocal()
    try:
        bm_map = _get_benchmark_id_map(db)
        benchmark_id = bm_map.get(BENCHMARKS["nifty_100"])
        if benchmark_id is None:
            logger.error("Benchmark '%s' not in DB — run seed.py first", BENCHMARKS["nifty_100"])
            return

        url = _get_mcwb_url(year, month)
        logger.info("MCWB fetch: %d-%02d → %s", year, month, url)
        try:
            resp = _http_get(url, headers={"User-Agent": AMFI_USER_AGENT})
            rows = _parse_mcwb_zip(resp.content, benchmark_id, year, month)
            inserted = _insert_constituent_rows(db, rows)
            db.commit()
            _write_log(db, "mcwb", date(year, month, 1), "success")
            logger.info("MCWB %d-%02d: %d/%d rows inserted", year, month, inserted, len(rows))
        except Exception as exc:
            db.rollback()
            logger.error("MCWB %d-%02d failed: %s", year, month, exc)
            _write_log(db, "mcwb", date(year, month, 1), "failed", str(exc))
    finally:
        if own_session:
            db.close()


def fetch_mcwb_range(
    start_year: int, start_month: int,
    end_year: int,   end_month: int,
    db: Optional[Session] = None,
) -> None:
    """Fetch Nifty 100 MCWB constituents for every month in range (inclusive)."""
    own_session = db is None
    if own_session:
        db = SessionLocal()
    try:
        y, m = start_year, start_month
        while (y, m) <= (end_year, end_month):
            fetch_mcwb_month(y, m, db=db)
            m += 1
            if m > 12:
                m = 1
                y += 1
    finally:
        if own_session:
            db.close()


def fetch_static_constituents(year: int, month: int, db: Optional[Session] = None) -> None:
    """
    Fetch current Nifty Midcap 150 and Nifty 500 constituents from static CSVs.
    Equal-weight (1/N) is assigned — niftyindices.com does not publish weights for these.
    Safe to re-run; existing rows are skipped via ON CONFLICT DO NOTHING.
    """
    own_session = db is None
    if own_session:
        db = SessionLocal()
    try:
        bm_map = _get_benchmark_id_map(db)
        headers = {"User-Agent": AMFI_USER_AGENT}

        for benchmark_name, url in STATIC_CSV_URLS.items():
            benchmark_id = bm_map.get(benchmark_name)
            if benchmark_id is None:
                logger.warning("Benchmark '%s' not in DB — skipping", benchmark_name)
                continue
            try:
                resp = _http_get(url, headers=headers)
                rows = _parse_static_csv(resp.content, benchmark_name, benchmark_id, year, month)
                inserted = _insert_constituent_rows(db, rows)
                db.commit()
                _write_log(db, "mcwb_static", date(year, month, 1), "success")
                logger.info(
                    "Static CSV %s %d-%02d: %d/%d rows inserted",
                    benchmark_name, year, month, inserted, len(rows),
                )
            except Exception as exc:
                db.rollback()
                logger.error("Static CSV %s failed: %s", benchmark_name, exc)
                _write_log(db, "mcwb_static", date(year, month, 1), "failed", str(exc))
    finally:
        if own_session:
            db.close()


def fetch_static_constituents_range(
    start_year: int, start_month: int,
    end_year: int,   end_month: int,
    db: Optional[Session] = None,
) -> None:
    """
    Replicate current Nifty Midcap 150 and Nifty 500 compositions across every
    month in range (inclusive), using equal-weight (1/N) for each.

    Fetches each CSV once then stamps the same constituent list onto every
    month_year — this is intentional: the source only publishes the current
    snapshot, so we use it as an approximation for all historical months.
    The composition drift (stocks added/removed since 2013) and the equal-weight
    assumption are both documented limitations for these two indices.
    """
    own_session = db is None
    if own_session:
        db = SessionLocal()
    try:
        bm_map = _get_benchmark_id_map(db)
        headers = {"User-Agent": AMFI_USER_AGENT}

        for benchmark_name, url in STATIC_CSV_URLS.items():
            benchmark_id = bm_map.get(benchmark_name)
            if benchmark_id is None:
                logger.warning("Benchmark '%s' not in DB — skipping", benchmark_name)
                continue
            try:
                resp = _http_get(url, headers=headers)
            except Exception as exc:
                logger.error("Static CSV %s fetch failed: %s", benchmark_name, exc)
                continue

            # Walk every month in range, reusing the same CSV bytes
            y, m = start_year, start_month
            while (y, m) <= (end_year, end_month):
                try:
                    rows = _parse_static_csv(resp.content, benchmark_name, benchmark_id, y, m)
                    inserted = _insert_constituent_rows(db, rows)
                    db.commit()
                    _write_log(db, "mcwb_static", date(y, m, 1), "success")
                    logger.info(
                        "Static CSV %s %d-%02d: %d/%d rows inserted",
                        benchmark_name, y, m, inserted, len(rows),
                    )
                except Exception as exc:
                    db.rollback()
                    logger.error("Static CSV %s %d-%02d failed: %s", benchmark_name, y, m, exc)
                    _write_log(db, "mcwb_static", date(y, m, 1), "failed", str(exc))
                m += 1
                if m > 12:
                    m = 1
                    y += 1
    finally:
        if own_session:
            db.close()
