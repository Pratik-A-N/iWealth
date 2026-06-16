"""
AMFI NAV history fetcher using mfapi.in.
One HTTP call per fund returns full history; date-range filtering done in Python.
"""
import logging
import time
from datetime import date, datetime
from typing import Optional

import requests
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.constants import FUNDS, AMFI_USER_AGENT
from app.db.models import Fund, IngestionLog, NavHistory
from app.db.session import SessionLocal

logger = logging.getLogger(__name__)

MFAPI_BASE = "https://api.mfapi.in/mf"

SCHEME_CODES: frozenset[str] = frozenset(info["scheme_code"] for info in FUNDS.values())


# ---------------------------------------------------------------------------
# HTTP helper (shared retry pattern)
# ---------------------------------------------------------------------------

def _http_get(url: str, params: dict = None, headers: dict = None) -> requests.Response:
    """GET with 3 retries at 2 s / 4 s / 8 s backoff. Raises on final failure."""
    backoffs = [2, 4, 8]
    last_exc: Exception = RuntimeError("no attempts made")
    for attempt in range(4):
        if attempt:
            delay = backoffs[attempt - 1]
            logger.warning("HTTP retry %d/3 in %ds: %s", attempt, delay, url)
            time.sleep(delay)
        try:
            resp = requests.get(
                url, params=params or {}, headers=headers or {}, timeout=30
            )
            resp.raise_for_status()
            return resp
        except requests.RequestException as exc:
            last_exc = exc
            logger.warning("HTTP attempt %d failed: %s", attempt + 1, exc)
    raise last_exc


# ---------------------------------------------------------------------------
# Parser (pure — no DB, fully unit-testable)
# ---------------------------------------------------------------------------

def _parse_nav_rows(
    data: list[dict],
    fund_id: int,
    start: date,
    end: date,
) -> list[dict]:
    """
    Parse mfapi.in data array into NavHistory row dicts, filtered to [start, end].
    Entry format: {"date": "DD-MM-YYYY", "nav": "123.45600"}
    """
    rows: list[dict] = []
    for entry in data:
        try:
            nav_date = datetime.strptime(entry["date"], "%d-%m-%Y").date()
            if not (start <= nav_date <= end):
                continue
            nav_val = round(float(entry["nav"]), 4)
        except (ValueError, KeyError) as exc:
            logger.warning("Cannot parse mfapi entry %r: %s", entry, exc)
            continue
        rows.append({"fund_id": fund_id, "date": nav_date, "nav": nav_val})
    return rows


# ---------------------------------------------------------------------------
# DB helpers
# ---------------------------------------------------------------------------

def _write_log(
    db: Session,
    last_date: date,
    status: str,
    error: Optional[str] = None,
) -> None:
    db.add(IngestionLog(
        source="amfi_nav",
        fund_id=None,
        last_fetched_date=last_date,
        status=status,
        error_message=error,
    ))
    db.commit()


def _insert_nav_rows(db: Session, rows: list[dict]) -> int:
    """Insert NAV rows, silently skipping duplicates. Returns inserted count."""
    inserted = 0
    for row in rows:
        sp = db.begin_nested()
        try:
            db.add(NavHistory(**row))
            db.flush()
            sp.commit()
            inserted += 1
        except IntegrityError:
            sp.rollback()
    return inserted


# ---------------------------------------------------------------------------
# Public entry point
# ---------------------------------------------------------------------------

def fetch_amfi_nav(start: date, end: date, db: Optional[Session] = None) -> None:
    """
    Fetch NAV history for all 3 funds from mfapi.in, filtered to [start, end].
    One HTTP call per fund; mfapi returns full history which is then date-filtered.
    """  # REQUIRES LIVE NETWORK
    own_session = db is None
    if own_session:
        db = SessionLocal()
    try:
        fund_id_map: dict[str, int] = {
            f.scheme_code: f.id for f in db.query(Fund).all()
        }
        if not fund_id_map:
            logger.error("No funds in DB — run seed.py first")
            return

        for fund_key, fund_info in FUNDS.items():
            scheme_code = fund_info["scheme_code"]
            fund_id = fund_id_map.get(scheme_code)
            if fund_id is None:
                logger.warning(
                    "Scheme code %s (%s) not found in DB — skipping", scheme_code, fund_key
                )
                continue

            url = f"{MFAPI_BASE}/{scheme_code}"
            logger.info("AMFI NAV fetch: %s (scheme %s)", fund_key, scheme_code)
            try:
                resp = _http_get(url, headers={"User-Agent": AMFI_USER_AGENT})
                payload = resp.json()
                rows = _parse_nav_rows(payload["data"], fund_id, start, end)
                inserted = _insert_nav_rows(db, rows)
                db.commit()
                _write_log(db, end, "success")
                logger.info(
                    "AMFI NAV %s: %d/%d rows inserted (%s → %s)",
                    fund_key, inserted, len(rows), start, end,
                )
            except Exception as exc:
                db.rollback()
                logger.error("AMFI NAV %s failed: %s", fund_key, exc)
                _write_log(db, end, "failed", str(exc))
    finally:
        if own_session:
            db.close()
