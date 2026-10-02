"""Unit tests for pure helper functions in ``app.services.peer_service``
and ``app.services.valuation_scoring_service``.
"""

from __future__ import annotations

from app.services.peer_service import group_companies_by_field
from app.services.valuation_scoring_service import _ev_ebitda_implied_value_per_share


class _StubCompany:
    def __init__(self, id: int, industry: str | None = None, sector: str | None = None):
        self.id = id
        self.industry = industry
        self.sector = sector


class TestGroupCompaniesByField:
    def test_groups_companies_sharing_the_same_value(self):
        companies = [
            _StubCompany(1, industry="Software"),
            _StubCompany(2, industry="Software"),
            _StubCompany(3, industry="Banking"),
        ]
        groups = group_companies_by_field(companies, "industry")
        assert groups == {"Software": [1, 2], "Banking": [3]}

    def test_excludes_companies_missing_the_field(self):
        companies = [_StubCompany(1, industry="Software"), _StubCompany(2, industry=None)]
        groups = group_companies_by_field(companies, "industry")
        assert groups == {"Software": [1]}

    def test_empty_input_returns_empty_groups(self):
        assert group_companies_by_field([], "industry") == {}


class TestEvEbitdaImpliedValuePerShare:
    def test_computes_implied_equity_value_per_share(self):
        # EBITDA=100, multiple=10 -> EV=1000, debt=200, cash=50 -> equity=850, /100 shares = 8.5
        value = _ev_ebitda_implied_value_per_share(
            100.0, 10.0, total_debt=200.0, cash_and_equivalents=50.0, shares_outstanding=100.0
        )
        assert value == 8.5

    def test_none_when_ebitda_missing_or_non_positive(self):
        assert _ev_ebitda_implied_value_per_share(
            None, 10.0, total_debt=0.0, cash_and_equivalents=0.0, shares_outstanding=100.0
        ) is None
        assert _ev_ebitda_implied_value_per_share(
            -5.0, 10.0, total_debt=0.0, cash_and_equivalents=0.0, shares_outstanding=100.0
        ) is None

    def test_none_when_multiple_missing_or_non_positive(self):
        assert _ev_ebitda_implied_value_per_share(
            100.0, None, total_debt=0.0, cash_and_equivalents=0.0, shares_outstanding=100.0
        ) is None

    def test_none_when_shares_outstanding_missing_or_non_positive(self):
        assert _ev_ebitda_implied_value_per_share(
            100.0, 10.0, total_debt=0.0, cash_and_equivalents=0.0, shares_outstanding=None
        ) is None

    def test_none_when_implied_equity_value_is_non_positive(self):
        # EBITDA=10, multiple=2 -> EV=20, debt=500 (heavily levered) -> equity negative
        value = _ev_ebitda_implied_value_per_share(
            10.0, 2.0, total_debt=500.0, cash_and_equivalents=0.0, shares_outstanding=100.0
        )
        assert value is None

    def test_debt_and_cash_default_to_zero_when_none(self):
        value = _ev_ebitda_implied_value_per_share(
            50.0, 4.0, total_debt=None, cash_and_equivalents=None, shares_outstanding=200.0
        )
        assert value == 1.0
