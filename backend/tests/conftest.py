"""
Shared pytest fixtures for iWealth test suite.

DB strategy: SQLite in-memory, but only creates tables that don't depend
on PostgreSQL-specific types (JSONB in MetricsCache / AIExplanation).
Ingestion tests only need the 7 ingestion-relevant tables.

SQLite quirk: only columns declared as exactly `INTEGER PRIMARY KEY` receive
auto-assigned rowid values. SQLAlchemy maps BigInteger → BIGINT in DDL, which
SQLite treats as an ordinary NOT-NULL column (no auto-assignment). We work
around this by rewriting the CREATE TABLE DDL before execution.
"""
import pytest
from sqlalchemy import create_engine, event, text
from sqlalchemy.orm import sessionmaker
from sqlalchemy.schema import CreateTable

from app.db.models import (
    Base,
    Benchmark,
    BenchmarkConstituent,
    BenchmarkMonthlyReturn,
    Fund,
    IngestionLog,
    NavHistory,
    StockPrice,
)

# Tables used by the ingestion layer (no JSONB columns)
_INGESTION_TABLES = [
    Benchmark.__table__,
    Fund.__table__,
    NavHistory.__table__,
    StockPrice.__table__,
    BenchmarkConstituent.__table__,
    BenchmarkMonthlyReturn.__table__,
    IngestionLog.__table__,
]


def _create_tables_sqlite(engine) -> None:
    """
    Create ingestion tables on SQLite, rewriting BIGINT → INTEGER so that
    primary key columns receive SQLite's automatic rowid assignment.
    """
    with engine.connect() as conn:
        for table in _INGESTION_TABLES:
            raw_ddl = str(CreateTable(table).compile(engine))
            fixed_ddl = raw_ddl.replace("BIGINT", "INTEGER")
            conn.execute(text(fixed_ddl))
        conn.commit()


@pytest.fixture
def db():
    """
    SQLite in-memory session scoped to a single test.
    Only ingestion-relevant tables are created (avoids JSONB on SQLite).
    """
    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False})

    _create_tables_sqlite(engine)
    Session = sessionmaker(bind=engine, autocommit=False, autoflush=False)
    session = Session()
    yield session
    session.close()
    Base.metadata.drop_all(engine, tables=_INGESTION_TABLES)
    engine.dispose()


@pytest.fixture
def seeded_db(db):
    """
    Like db fixture but pre-populated with the 3 benchmarks and 3 funds
    from constants (mirrors seed.py static seed).
    """
    from datetime import date
    from app.core.constants import FUNDS, BENCHMARKS

    # Benchmarks
    bm_map: dict[str, int] = {}
    for key, name in BENCHMARKS.items():
        bm = Benchmark(index_name=name, index_code=key.upper())
        db.add(bm)
        db.flush()
        bm_map[name] = bm.id

    # Funds
    benchmark_for_fund = {
        "mirae_large_cap": "nifty_100",
        "nippon_growth":   "nifty_midcap_150",
        "ppfas_flexi":     "nifty_500",
    }
    for key, info in FUNDS.items():
        bm_name = BENCHMARKS[benchmark_for_fund[key]]
        inc = date.fromisoformat(info["inception_date"])
        fund = Fund(
            scheme_code=info["scheme_code"],
            slug=info["slug"],
            scheme_name=info["name"],
            benchmark_id=bm_map[bm_name],
            inception_date=inc,
        )
        db.add(fund)

    db.commit()
    yield db
