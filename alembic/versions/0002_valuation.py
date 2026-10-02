"""Phase 2: valuation engine -- market_prices, company_peers,
valuation_snapshots, and depreciation_and_amortization on financial_quarters.

Revision ID: 0002_valuation
Revises: 0001_initial
Create Date: 2025-02-01 00:00:00

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0002_valuation"
down_revision: Union[str, None] = "0001_initial"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

NUMERIC = sa.Numeric(20, 4)
PRICE = sa.Numeric(14, 4)
MULTIPLE = sa.Numeric(14, 4)
YIELD = sa.Numeric(10, 6)
MONEY = sa.Numeric(22, 4)

PEER_RELATIONSHIP_TYPE = sa.Enum(
    "INDUSTRY", "SECTOR", "MANUAL", "AUTO_SELECTED", name="peer_relationship_type"
)


def upgrade() -> None:
    # --- financial_quarters: additive column for EBITDA support ---
    op.add_column(
        "financial_quarters", sa.Column("depreciation_and_amortization", NUMERIC, nullable=True)
    )

    # --- market_prices ---
    op.create_table(
        "market_prices",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column(
            "company_id",
            sa.Integer(),
            sa.ForeignKey("companies.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("price_date", sa.Date(), nullable=False),
        sa.Column("close_price", PRICE, nullable=False),
        sa.Column("shares_outstanding", sa.Numeric(20, 4), nullable=True),
        sa.Column("market_cap", MONEY, nullable=True),
        sa.Column("source", sa.String(length=32), nullable=True),
        sa.Column("split_adjusted", sa.Boolean(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("company_id", "price_date", name="uq_company_price_date"),
    )
    op.create_index("ix_market_prices_company_id", "market_prices", ["company_id"])
    op.create_index("ix_market_prices_price_date", "market_prices", ["price_date"])

    # --- company_peers ---
    PEER_RELATIONSHIP_TYPE.create(op.get_bind(), checkfirst=True)
    op.create_table(
        "company_peers",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column(
            "company_id",
            sa.Integer(),
            sa.ForeignKey("companies.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "peer_company_id",
            sa.Integer(),
            sa.ForeignKey("companies.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("relationship_type", PEER_RELATIONSHIP_TYPE, nullable=False),
        sa.Column("similarity_score", sa.Float(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint(
            "company_id", "peer_company_id", "relationship_type", name="uq_company_peer_relationship"
        ),
    )
    op.create_index("ix_company_peers_company_id", "company_peers", ["company_id"])
    op.create_index("ix_company_peers_peer_company_id", "company_peers", ["peer_company_id"])

    # --- valuation_snapshots ---
    op.create_table(
        "valuation_snapshots",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column(
            "company_id",
            sa.Integer(),
            sa.ForeignKey("companies.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("valuation_date", sa.Date(), nullable=False),
        sa.Column("market_price", PRICE, nullable=True),
        sa.Column("market_cap", MONEY, nullable=True),
        sa.Column("enterprise_value", MONEY, nullable=True),
        sa.Column("pe_ratio", MULTIPLE, nullable=True),
        sa.Column("pe_ratio_reason", sa.String(length=64), nullable=True),
        sa.Column("forward_pe_ratio", MULTIPLE, nullable=True),
        sa.Column("forward_pe_ratio_reason", sa.String(length=64), nullable=True),
        sa.Column("peg_ratio", MULTIPLE, nullable=True),
        sa.Column("peg_ratio_reason", sa.String(length=64), nullable=True),
        sa.Column("price_to_fcf", MULTIPLE, nullable=True),
        sa.Column("price_to_fcf_reason", sa.String(length=64), nullable=True),
        sa.Column("ev_to_ebitda", MULTIPLE, nullable=True),
        sa.Column("ev_to_ebitda_reason", sa.String(length=64), nullable=True),
        sa.Column("earnings_yield", YIELD, nullable=True),
        sa.Column("earnings_yield_reason", sa.String(length=64), nullable=True),
        sa.Column("fcf_yield", YIELD, nullable=True),
        sa.Column("fcf_yield_reason", sa.String(length=64), nullable=True),
        sa.Column("pe_historical_percentile", sa.Float(), nullable=True),
        sa.Column("price_to_fcf_historical_percentile", sa.Float(), nullable=True),
        sa.Column("ev_ebitda_historical_percentile", sa.Float(), nullable=True),
        sa.Column("historical_sample_size", sa.Integer(), nullable=True),
        sa.Column("sector_median_pe", MULTIPLE, nullable=True),
        sa.Column("industry_median_pe", MULTIPLE, nullable=True),
        sa.Column("sector_median_price_to_fcf", MULTIPLE, nullable=True),
        sa.Column("industry_median_price_to_fcf", MULTIPLE, nullable=True),
        sa.Column("sector_median_ev_ebitda", MULTIPLE, nullable=True),
        sa.Column("industry_median_ev_ebitda", MULTIPLE, nullable=True),
        sa.Column("sector_peer_sample_size", sa.Integer(), nullable=True),
        sa.Column("industry_peer_sample_size", sa.Integer(), nullable=True),
        sa.Column("estimated_fair_value_low", PRICE, nullable=True),
        sa.Column("estimated_fair_value_base", PRICE, nullable=True),
        sa.Column("estimated_fair_value_high", PRICE, nullable=True),
        sa.Column("margin_of_safety_low", sa.Float(), nullable=True),
        sa.Column("margin_of_safety_base", sa.Float(), nullable=True),
        sa.Column("margin_of_safety_high", sa.Float(), nullable=True),
        sa.Column("fair_value_methods_detail", sa.JSON(), nullable=True),
        sa.Column("dcf_value_per_share", PRICE, nullable=True),
        sa.Column("dcf_confidence", sa.String(length=16), nullable=True),
        sa.Column("dcf_unavailable_reason", sa.String(length=64), nullable=True),
        sa.Column("dcf_scenarios_detail", sa.JSON(), nullable=True),
        sa.Column("historical_valuation_score", sa.Float(), nullable=True),
        sa.Column("peer_valuation_score", sa.Float(), nullable=True),
        sa.Column("cashflow_valuation_score", sa.Float(), nullable=True),
        sa.Column("earnings_valuation_score", sa.Float(), nullable=True),
        sa.Column("intrinsic_value_score", sa.Float(), nullable=True),
        sa.Column("valuation_score", sa.Float(), nullable=True),
        sa.Column(
            "valuation_methodology_type", sa.String(length=16), nullable=False, server_default="STANDARD"
        ),
        sa.Column("data_quality", sa.String(length=16), nullable=False, server_default="INSUFFICIENT"),
        sa.Column("valuation_confidence_score", sa.Float(), nullable=True),
        sa.Column("calculation_version", sa.String(length=16), nullable=False, server_default="1.0.0"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_valuation_snapshots_company_id", "valuation_snapshots", ["company_id"])
    op.create_index("ix_valuation_snapshots_valuation_date", "valuation_snapshots", ["valuation_date"])
    op.create_index("ix_valuation_snapshots_valuation_score", "valuation_snapshots", ["valuation_score"])


def downgrade() -> None:
    op.drop_table("valuation_snapshots")
    op.drop_table("company_peers")
    PEER_RELATIONSHIP_TYPE.drop(op.get_bind(), checkfirst=True)
    op.drop_index("ix_market_prices_price_date", table_name="market_prices")
    op.drop_index("ix_market_prices_company_id", table_name="market_prices")
    op.drop_table("market_prices")
    op.drop_column("financial_quarters", "depreciation_and_amortization")
