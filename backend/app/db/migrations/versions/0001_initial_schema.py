"""initial schema — all 9 tables

Revision ID: 0001
Revises:
Create Date: 2024-01-01 00:00:00.000000
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "benchmarks",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("index_name", sa.String(100), nullable=False),
        sa.Column("index_code", sa.String(50)),
        sa.Column("description", sa.String(255)),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("index_name"),
    )

    op.create_table(
        "funds",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("scheme_code", sa.String(10), nullable=False),
        sa.Column("slug", sa.String(50), nullable=False),
        sa.Column("isin_growth", sa.String(20)),
        sa.Column("isin_div_reinvestment", sa.String(20)),
        sa.Column("scheme_name", sa.String(255), nullable=False),
        sa.Column("amc_name", sa.String(100)),
        sa.Column("category", sa.String(100)),
        sa.Column("plan_type", sa.String(20)),
        sa.Column("benchmark_id", sa.Integer(), sa.ForeignKey("benchmarks.id")),
        sa.Column("inception_date", sa.Date()),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("created_at", sa.TIMESTAMP(), server_default=sa.text("now()")),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("scheme_code"),
        sa.UniqueConstraint("slug"),
    )

    op.create_table(
        "nav_history",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("fund_id", sa.Integer(), sa.ForeignKey("funds.id"), nullable=False),
        sa.Column("date", sa.Date(), nullable=False),
        sa.Column("nav", sa.Numeric(12, 4), nullable=False),
        sa.Column("created_at", sa.TIMESTAMP(), server_default=sa.text("now()")),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("fund_id", "date"),
    )

    op.create_table(
        "stock_prices",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("symbol", sa.String(20), nullable=False),
        sa.Column("series", sa.String(5)),
        sa.Column("date", sa.Date(), nullable=False),
        sa.Column("close_price", sa.Numeric(12, 2), nullable=False),
        sa.Column("created_at", sa.TIMESTAMP(), server_default=sa.text("now()")),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("symbol", "date"),
    )

    op.create_table(
        "benchmark_constituents",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("benchmark_id", sa.Integer(), sa.ForeignKey("benchmarks.id"), nullable=False),
        sa.Column("symbol", sa.String(20), nullable=False),
        sa.Column("company_name", sa.String(255)),
        sa.Column("industry", sa.String(100)),
        sa.Column("weight", sa.Numeric(8, 6), nullable=False),
        sa.Column("month_year", sa.Date(), nullable=False),
        sa.Column("created_at", sa.TIMESTAMP(), server_default=sa.text("now()")),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("benchmark_id", "symbol", "month_year"),
    )

    op.create_table(
        "benchmark_monthly_returns",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("benchmark_id", sa.Integer(), sa.ForeignKey("benchmarks.id"), nullable=False),
        sa.Column("month_year", sa.Date(), nullable=False),
        sa.Column("monthly_return", sa.Numeric(10, 6), nullable=False),
        sa.Column("created_at", sa.TIMESTAMP(), server_default=sa.text("now()")),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("benchmark_id", "month_year"),
    )

    op.create_table(
        "metrics_cache",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("fund_id", sa.Integer(), sa.ForeignKey("funds.id"), nullable=False),
        sa.Column("computed_at", sa.TIMESTAMP(), nullable=False),
        sa.Column("as_of_date", sa.Date(), nullable=False),
        sa.Column("return_1y", sa.Numeric(10, 6)),
        sa.Column("return_3y", sa.Numeric(10, 6)),
        sa.Column("return_5y", sa.Numeric(10, 6)),
        sa.Column("benchmark_return_1y", sa.Numeric(10, 6)),
        sa.Column("benchmark_return_3y", sa.Numeric(10, 6)),
        sa.Column("benchmark_return_5y", sa.Numeric(10, 6)),
        sa.Column("upside_capture", sa.Numeric(10, 6)),
        sa.Column("downside_capture", sa.Numeric(10, 6)),
        sa.Column("months_skipped", sa.Integer(), server_default=sa.text("0")),
        sa.Column("rolling_returns", postgresql.JSONB()),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("fund_id", "as_of_date"),
    )

    op.create_table(
        "ai_explanations",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("fund_id", sa.Integer(), sa.ForeignKey("funds.id"), nullable=False),
        sa.Column("generated_at", sa.TIMESTAMP(), nullable=False),
        sa.Column("as_of_date", sa.Date(), nullable=False),
        sa.Column("explanation", sa.Text(), nullable=False),
        sa.Column("edge_case_type", sa.String(50)),
        sa.Column("model_used", sa.String(50)),
        sa.Column("input_tokens", sa.Integer()),
        sa.Column("output_tokens", sa.Integer()),
        sa.Column("retry_count", sa.Integer(), server_default=sa.text("0")),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("fund_id", "as_of_date"),
    )

    op.create_table(
        "ingestion_log",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("source", sa.String(50), nullable=False),
        sa.Column("fund_id", sa.Integer(), sa.ForeignKey("funds.id")),
        sa.Column("last_fetched_date", sa.Date(), nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("error_message", sa.Text()),
        sa.Column("created_at", sa.TIMESTAMP(), server_default=sa.text("now()")),
        sa.PrimaryKeyConstraint("id"),
    )

    # Explicit indexes (UNIQUE constraints above provide the rest)
    op.execute(
        "CREATE INDEX idx_stock_prices_symbol_date "
        "ON stock_prices (symbol, date DESC)"
    )
    op.execute(
        "CREATE INDEX idx_ingestion_log_source_fund "
        "ON ingestion_log (source, fund_id, created_at DESC)"
    )


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS idx_ingestion_log_source_fund")
    op.execute("DROP INDEX IF EXISTS idx_stock_prices_symbol_date")
    op.drop_table("ingestion_log")
    op.drop_table("ai_explanations")
    op.drop_table("metrics_cache")
    op.drop_table("benchmark_monthly_returns")
    op.drop_table("benchmark_constituents")
    op.drop_table("stock_prices")
    op.drop_table("nav_history")
    op.drop_table("funds")
    op.drop_table("benchmarks")
