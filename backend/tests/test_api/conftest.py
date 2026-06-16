"""
Fixtures for API-layer tests.

DB strategy: SQLite in-memory with ALL 9 tables (including MetricsCache / AIExplanation).
DDL fixes applied before table creation:
  BIGINT  → INTEGER  (SQLite auto-increment requires exactly INTEGER PRIMARY KEY)
  JSONB   → TEXT     (SQLite has no JSONB; SQLAlchemy still applies JSON bind/result processors)

CORS / auth: none — TestClient hits the FastAPI app directly.

DB_URL env-var: app.db.session creates a real engine at import time.  We set a fallback
SQLite URL so the import succeeds even without a running PostgreSQL.  The actual DB
connection is never used because we override get_db for every test.
"""
import os

# Must be set before app.main is imported so pydantic-settings can populate Settings.db_url
os.environ.setdefault("DB_URL", "sqlite:///./iwealth_test_dummy.db")

from datetime import date, datetime
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.dialects.postgresql import JSONB as _PGJSONB
from sqlalchemy.dialects.sqlite.base import SQLiteTypeCompiler
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
from sqlalchemy.schema import CreateTable

# Teach SQLite's DDL compiler to render JSONB as TEXT.
# The Python-side bind/result processors on JSONB still apply, so SQLAlchemy
# correctly serialises list/dict values to JSON strings on INSERT and
# deserialises them back on SELECT — even though the DDL says TEXT.
if not hasattr(SQLiteTypeCompiler, "visit_JSONB"):
    SQLiteTypeCompiler.visit_JSONB = lambda self, type_, **kw: "TEXT"  # type: ignore[attr-defined]

from app.db.models import (
    AIExplanation,
    Base,
    Benchmark,
    BenchmarkConstituent,
    BenchmarkMonthlyReturn,
    Fund,
    IngestionLog,
    MetricsCache,
    NavHistory,
    StockPrice,
)
from app.db.session import get_db
from app.main import app

_ALL_TABLES = [
    Benchmark.__table__,
    Fund.__table__,
    NavHistory.__table__,
    StockPrice.__table__,
    BenchmarkConstituent.__table__,
    BenchmarkMonthlyReturn.__table__,
    IngestionLog.__table__,
    MetricsCache.__table__,
    AIExplanation.__table__,
]


def _create_all_tables_sqlite(engine) -> None:
    with engine.connect() as conn:
        for table in _ALL_TABLES:
            raw_ddl = str(CreateTable(table).compile(engine))
            fixed_ddl = raw_ddl.replace("BIGINT", "INTEGER").replace("JSONB", "TEXT")
            conn.execute(text(fixed_ddl))
        conn.commit()


@pytest.fixture
def api_db():
    """SQLite in-memory session with all 9 tables.

    StaticPool forces every engine.connect() call to reuse the same
    underlying DBAPI connection, so the tables created in _create_all_tables_sqlite
    remain visible to the Session (and to requests handled by TestClient).
    Without StaticPool, each call to engine.connect() opens a fresh in-memory DB.
    """
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    _create_all_tables_sqlite(engine)
    Session = sessionmaker(bind=engine, autocommit=False, autoflush=False)
    session = Session()
    yield session
    session.close()
    Base.metadata.drop_all(engine, tables=_ALL_TABLES)
    engine.dispose()


@pytest.fixture
def seeded_api_db(api_db):
    """
    api_db pre-seeded with 3 benchmarks, 3 funds, nav_history rows,
    benchmark monthly returns, a metrics_cache row for mirae, and an
    ai_explanations row for mirae.
    """
    # Benchmarks
    bm1 = Benchmark(index_name="Nifty 100 TRI",        index_code="nifty_100")
    bm2 = Benchmark(index_name="Nifty Midcap 150 TRI", index_code="nifty_midcap_150")
    bm3 = Benchmark(index_name="Nifty 500 TRI",        index_code="nifty_500")
    api_db.add_all([bm1, bm2, bm3])
    api_db.flush()

    # Funds
    mirae = Fund(
        scheme_code="119598",
        slug="mirae-large-cap",
        scheme_name="Mirae Asset Large Cap Fund Direct Growth",
        amc_name="Mirae Asset",
        category="Large Cap",
        benchmark_id=bm1.id,
        inception_date=date(2013, 1, 1),
        is_active=True,
    )
    nippon = Fund(
        scheme_code="118825",
        slug="nippon-growth",
        scheme_name="Nippon India Growth Fund Direct Growth",
        amc_name="Nippon India",
        category="Mid Cap",
        benchmark_id=bm2.id,
        inception_date=date(2013, 1, 2),
        is_active=True,
    )
    ppfas = Fund(
        scheme_code="122639",
        slug="ppfas-flexi",
        scheme_name="Parag Parikh Flexi Cap Fund Direct Growth",
        amc_name="PPFAS",
        category="Flexi Cap",
        benchmark_id=bm3.id,
        inception_date=date(2013, 5, 28),
        is_active=True,
    )
    api_db.add_all([mirae, nippon, ppfas])
    api_db.flush()

    # NAV history for mirae — two rows in Jan, one in Feb
    api_db.add_all([
        NavHistory(fund_id=mirae.id, date=date(2024, 1, 15), nav=Decimal("100.0000")),
        NavHistory(fund_id=mirae.id, date=date(2024, 1, 31), nav=Decimal("101.5000")),
        NavHistory(fund_id=mirae.id, date=date(2024, 2, 29), nav=Decimal("103.0000")),
    ])

    # Benchmark monthly return for Jan 2024 (Nifty 100 TRI)
    api_db.add(BenchmarkMonthlyReturn(
        benchmark_id=bm1.id,
        month_year=date(2024, 1, 1),
        monthly_return=Decimal("0.028543"),
    ))

    # metrics_cache for mirae
    api_db.add(MetricsCache(
        fund_id=mirae.id,
        computed_at=datetime(2024, 3, 1),
        as_of_date=date(2024, 2, 29),
        return_1y=Decimal("0.057700"),
        return_3y=Decimal("0.137300"),
        return_5y=Decimal("0.126300"),
        benchmark_return_1y=Decimal("0.041200"),
        benchmark_return_3y=Decimal("0.120100"),
        benchmark_return_5y=Decimal("0.108900"),
        upside_capture=Decimal("1.187000"),
        downside_capture=Decimal("0.857000"),
        months_skipped=0,
        rolling_returns=[
            {"month": "2015-01-01", "fund": 0.142, "benchmark": 0.118},
            {"month": "2015-02-01", "fund": 0.156, "benchmark": 0.124},
        ],
    ))

    # metrics_cache for ppfas — has metrics but no AI explanation (pending)
    api_db.add(MetricsCache(
        fund_id=ppfas.id,
        computed_at=datetime(2024, 3, 1),
        as_of_date=date(2024, 2, 29),
        return_1y=None,           # insufficient history flag
        return_3y=Decimal("0.120000"),
        return_5y=None,
        benchmark_return_1y=None,
        benchmark_return_3y=Decimal("0.100000"),
        benchmark_return_5y=None,
        upside_capture=Decimal("1.050000"),
        downside_capture=Decimal("0.900000"),
        months_skipped=2,
        rolling_returns=[],
    ))

    # AI storyboard for mirae (ready, retry_count=0 → quality=high)
    api_db.add(AIExplanation(
        fund_id=mirae.id,
        generated_at=datetime(2024, 3, 1),
        as_of_date=date(2024, 2, 29),
        steps=[
            {"concept_id": "absolute_return", "title": "What did your money actually do?",
             "analogy": "Imagine you parked ₹1 lakh and checked it a year later.",
             "numbers": "Mirae returned 5.77% last year.", "bridge": "But one year could be a fluke."},
            {"concept_id": "cagr", "title": "The compounding yardstick",
             "analogy": "Like a bank FD compounding silently.",
             "numbers": "5-year CAGR is 12.63%, meaning ₹1 lakh grew to ₹1.81 lakh.", "bridge": "But is 12.63% good?"},
            {"concept_id": "benchmark", "title": "The market's report card",
             "analogy": "The benchmark is the class average.",
             "numbers": "Benchmark 5-year CAGR: 10.89%. Mirae: 12.63%.", "bridge": "But HOW does it win or lose?"},
            {"concept_id": "capture_ratio", "title": "The bodyguard test",
             "analogy": "A great bodyguard shields you from danger.",
             "numbers": "Upside capture 118.7%, downside capture 85.7%.", "bridge": "Time for the verdict."},
            {"concept_id": "verdict", "title": "The bottom line for you",
             "analogy": "Every fund tells a story.", "numbers": "Mirae has outperformed with 12.63% CAGR.", "bridge": ""},
        ],
        reasoning="Mirae shows consistent 5Y outperformance with strong downside protection.",
        edge_case_type="normal",
        model_used="claude-sonnet-4-6",
        input_tokens=100,
        output_tokens=50,
        retry_count=0,
    ))

    api_db.commit()
    return api_db


@pytest.fixture
def api_client(seeded_api_db):
    """TestClient with get_db overridden to use the seeded SQLite session."""
    def _override():
        yield seeded_api_db

    app.dependency_overrides[get_db] = _override
    with TestClient(app) as client:
        yield client
    app.dependency_overrides.clear()
