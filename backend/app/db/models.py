from sqlalchemy import (
    BigInteger,
    Boolean,
    Column,
    Date,
    ForeignKey,
    Integer,
    Numeric,
    String,
    Text,
    TIMESTAMP,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, relationship


class Base(DeclarativeBase):
    pass


class Benchmark(Base):
    __tablename__ = "benchmarks"

    id          = Column(Integer, primary_key=True, autoincrement=True)
    index_name  = Column(String(100), nullable=False, unique=True)
    index_code  = Column(String(50))
    description = Column(String(255))

    funds                    = relationship("Fund", back_populates="benchmark")
    constituents             = relationship("BenchmarkConstituent", back_populates="benchmark")
    monthly_returns          = relationship("BenchmarkMonthlyReturn", back_populates="benchmark")


class Fund(Base):
    __tablename__ = "funds"

    id                    = Column(Integer, primary_key=True, autoincrement=True)
    scheme_code           = Column(String(10), nullable=False, unique=True)
    slug                  = Column(String(50), nullable=False, unique=True)
    isin_growth           = Column(String(20))
    isin_div_reinvestment = Column(String(20))
    scheme_name           = Column(String(255), nullable=False)
    amc_name              = Column(String(100))
    category              = Column(String(100))
    plan_type             = Column(String(20))
    benchmark_id          = Column(Integer, ForeignKey("benchmarks.id"))
    inception_date        = Column(Date)
    is_active             = Column(Boolean, default=True, nullable=False)
    created_at            = Column(TIMESTAMP, server_default=func.now())

    benchmark      = relationship("Benchmark", back_populates="funds")
    nav_history    = relationship("NavHistory", back_populates="fund")
    metrics_cache  = relationship("MetricsCache", back_populates="fund")
    ai_explanations = relationship("AIExplanation", back_populates="fund")
    ingestion_logs = relationship("IngestionLog", back_populates="fund")


class NavHistory(Base):
    __tablename__ = "nav_history"
    __table_args__ = (UniqueConstraint("fund_id", "date"),)

    id         = Column(BigInteger, primary_key=True, autoincrement=True)
    fund_id    = Column(Integer, ForeignKey("funds.id"), nullable=False)
    date       = Column(Date, nullable=False)
    nav        = Column(Numeric(12, 4), nullable=False)
    created_at = Column(TIMESTAMP, server_default=func.now())

    fund = relationship("Fund", back_populates="nav_history")


class StockPrice(Base):
    __tablename__ = "stock_prices"
    __table_args__ = (UniqueConstraint("symbol", "date"),)

    id          = Column(BigInteger, primary_key=True, autoincrement=True)
    symbol      = Column(String(20), nullable=False)
    series      = Column(String(5))
    date        = Column(Date, nullable=False)
    close_price = Column(Numeric(12, 2), nullable=False)
    created_at  = Column(TIMESTAMP, server_default=func.now())


class BenchmarkConstituent(Base):
    __tablename__ = "benchmark_constituents"
    __table_args__ = (UniqueConstraint("benchmark_id", "symbol", "month_year"),)

    id           = Column(BigInteger, primary_key=True, autoincrement=True)
    benchmark_id = Column(Integer, ForeignKey("benchmarks.id"), nullable=False)
    symbol       = Column(String(20), nullable=False)
    company_name = Column(String(255))
    industry     = Column(String(100))
    weight       = Column(Numeric(8, 6), nullable=False)
    month_year   = Column(Date, nullable=False)
    created_at   = Column(TIMESTAMP, server_default=func.now())

    benchmark = relationship("Benchmark", back_populates="constituents")


class BenchmarkMonthlyReturn(Base):
    __tablename__ = "benchmark_monthly_returns"
    __table_args__ = (UniqueConstraint("benchmark_id", "month_year", "source", name="uq_bmr_benchmark_month_source"),)

    id             = Column(BigInteger, primary_key=True, autoincrement=True)
    benchmark_id   = Column(Integer, ForeignKey("benchmarks.id"), nullable=False)
    month_year     = Column(Date, nullable=False)
    monthly_return = Column(Numeric(10, 6), nullable=False)
    source         = Column(String(10), nullable=False, server_default="tri")
    created_at     = Column(TIMESTAMP, server_default=func.now())

    benchmark = relationship("Benchmark", back_populates="monthly_returns")


class MetricsCache(Base):
    __tablename__ = "metrics_cache"
    __table_args__ = (UniqueConstraint("fund_id", "as_of_date"),)

    id                  = Column(BigInteger, primary_key=True, autoincrement=True)
    fund_id             = Column(Integer, ForeignKey("funds.id"), nullable=False)
    computed_at         = Column(TIMESTAMP, nullable=False)
    as_of_date          = Column(Date, nullable=False)

    return_1y           = Column(Numeric(10, 6))
    return_3y           = Column(Numeric(10, 6))
    return_5y           = Column(Numeric(10, 6))
    benchmark_return_1y = Column(Numeric(10, 6))
    benchmark_return_3y = Column(Numeric(10, 6))
    benchmark_return_5y = Column(Numeric(10, 6))

    upside_capture   = Column(Numeric(10, 6))
    downside_capture = Column(Numeric(10, 6))
    months_skipped   = Column(Integer, default=0)

    rolling_returns  = Column(JSONB)

    fund = relationship("Fund", back_populates="metrics_cache")


class AIExplanation(Base):
    __tablename__ = "ai_explanations"
    __table_args__ = (UniqueConstraint("fund_id", "as_of_date"),)

    id             = Column(BigInteger, primary_key=True, autoincrement=True)
    fund_id        = Column(Integer, ForeignKey("funds.id"), nullable=False)
    generated_at   = Column(TIMESTAMP, nullable=False)
    as_of_date     = Column(Date, nullable=False)
    steps          = Column(JSONB, nullable=False, server_default="[]")
    reasoning      = Column(Text)
    edge_case_type = Column(String(50))
    model_used     = Column(String(50))
    input_tokens   = Column(Integer)
    output_tokens  = Column(Integer)
    retry_count    = Column(Integer, default=0)

    fund = relationship("Fund", back_populates="ai_explanations")


class IngestionLog(Base):
    __tablename__ = "ingestion_log"

    id                = Column(Integer, primary_key=True, autoincrement=True)
    source            = Column(String(50), nullable=False)
    fund_id           = Column(Integer, ForeignKey("funds.id"))
    last_fetched_date = Column(Date, nullable=False)
    status            = Column(String(20), nullable=False)
    error_message     = Column(Text)
    created_at        = Column(TIMESTAMP, server_default=func.now())

    fund = relationship("Fund", back_populates="ingestion_logs")
