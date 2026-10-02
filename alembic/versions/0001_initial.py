"""Initial schema: companies, financial_quarters, fundamental_scores.

Revision ID: 0001_initial
Revises:
Create Date: 2025-01-01 00:00:00

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0001_initial"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

NUMERIC = sa.Numeric(20, 4)


def upgrade() -> None:
    op.create_table(
        "companies",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("ticker", sa.String(length=16), nullable=False),
        sa.Column("company_name", sa.String(length=256), nullable=False),
        sa.Column("exchange", sa.String(length=32), nullable=False, server_default="NYSE"),
        sa.Column("sector", sa.String(length=128), nullable=True),
        sa.Column("industry", sa.String(length=128), nullable=True),
        sa.Column("cik", sa.String(length=10), nullable=True),
        sa.Column("active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("ticker", name="uq_companies_ticker"),
    )
    op.create_index("ix_companies_ticker", "companies", ["ticker"], unique=True)
    op.create_index("ix_companies_cik", "companies", ["cik"])
    op.create_index("ix_companies_exchange_active", "companies", ["exchange", "active"])

    op.create_table(
        "financial_quarters",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column(
            "company_id",
            sa.Integer(),
            sa.ForeignKey("companies.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("fiscal_year", sa.Integer(), nullable=False),
        sa.Column("fiscal_quarter", sa.Integer(), nullable=False),
        sa.Column("period_end_date", sa.Date(), nullable=False),
        sa.Column("filing_date", sa.Date(), nullable=True),
        sa.Column("revenue", NUMERIC, nullable=True),
        sa.Column("gross_profit", NUMERIC, nullable=True),
        sa.Column("operating_income", NUMERIC, nullable=True),
        sa.Column("net_income", NUMERIC, nullable=True),
        sa.Column("eps_diluted", sa.Numeric(12, 4), nullable=True),
        sa.Column("operating_cash_flow", NUMERIC, nullable=True),
        sa.Column("capital_expenditures", NUMERIC, nullable=True),
        sa.Column("free_cash_flow", NUMERIC, nullable=True),
        sa.Column("cash_and_equivalents", NUMERIC, nullable=True),
        sa.Column("total_assets", NUMERIC, nullable=True),
        sa.Column("total_debt", NUMERIC, nullable=True),
        sa.Column("shareholders_equity", NUMERIC, nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint(
            "company_id", "fiscal_year", "fiscal_quarter", name="uq_company_fiscal_period"
        ),
    )
    op.create_index(
        "ix_financial_quarters_company_id", "financial_quarters", ["company_id"]
    )

    op.create_table(
        "fundamental_scores",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column(
            "company_id",
            sa.Integer(),
            sa.ForeignKey("companies.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("calculation_date", sa.Date(), nullable=False),
        sa.Column("revenue_score", sa.Float(), nullable=False),
        sa.Column("margin_score", sa.Float(), nullable=False),
        sa.Column("free_cash_flow_score", sa.Float(), nullable=False),
        sa.Column("eps_score", sa.Float(), nullable=False),
        sa.Column("roic_score", sa.Float(), nullable=False),
        sa.Column("debt_score", sa.Float(), nullable=False),
        sa.Column("cash_score", sa.Float(), nullable=False),
        sa.Column("fundamental_score", sa.Float(), nullable=False),
        sa.Column("revenue_growth_yoy", sa.Float(), nullable=True),
        sa.Column("operating_margin", sa.Float(), nullable=True),
        sa.Column("operating_margin_change", sa.Float(), nullable=True),
        sa.Column("fcf_growth_yoy", sa.Float(), nullable=True),
        sa.Column("eps_growth_yoy", sa.Float(), nullable=True),
        sa.Column("roic", sa.Float(), nullable=True),
        sa.Column("debt_to_equity", sa.Float(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index(
        "ix_fundamental_scores_company_id", "fundamental_scores", ["company_id"]
    )
    op.create_index(
        "ix_fundamental_scores_calculation_date", "fundamental_scores", ["calculation_date"]
    )
    op.create_index(
        "ix_fundamental_scores_fundamental_score", "fundamental_scores", ["fundamental_score"]
    )


def downgrade() -> None:
    op.drop_table("fundamental_scores")
    op.drop_table("financial_quarters")
    op.drop_index("ix_companies_exchange_active", table_name="companies")
    op.drop_index("ix_companies_cik", table_name="companies")
    op.drop_index("ix_companies_ticker", table_name="companies")
    op.drop_table("companies")
