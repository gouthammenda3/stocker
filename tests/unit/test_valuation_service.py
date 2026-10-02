"""Unit tests for the pure/testable helper functions in
``app.services.valuation_service`` -- TTM aggregation and sustained-loss
detection. The DB-dependent assembly functions are covered by integration
tests (``tests/integration/test_valuation_pipeline.py``).
"""

from __future__ import annotations

from datetime import date

from app.db.models.financial_quarter import FinancialQuarter
from app.services.valuation_service import _sum_ttm, has_sustained_negative_earnings


def _quarter(**overrides) -> FinancialQuarter:
    defaults = dict(
        company_id=1,
        fiscal_year=2023,
        fiscal_quarter=1,
        period_end_date=date(2023, 3, 31),
    )
    defaults.update(overrides)
    return FinancialQuarter(**defaults)


class TestSumTTM:
    def test_sums_last_four_quarters_only(self):
        quarters = [_quarter(revenue=100 + i) for i in range(6)]
        # Last four: 102, 103, 104, 105
        assert _sum_ttm(quarters, "revenue", "ABC") == 414

    def test_excludes_missing_quarters_and_logs(self):
        quarters = [_quarter(revenue=100), _quarter(revenue=None), _quarter(revenue=200), _quarter(revenue=None)]
        assert _sum_ttm(quarters, "revenue", "ABC") == 300

    def test_returns_none_when_all_trailing_quarters_missing(self):
        quarters = [_quarter(revenue=None), _quarter(revenue=None)]
        assert _sum_ttm(quarters, "revenue", "ABC") is None

    def test_returns_none_for_empty_quarter_list(self):
        assert _sum_ttm([], "revenue", "ABC") is None

    def test_sums_fewer_than_four_when_insufficient_history(self):
        quarters = [_quarter(revenue=50), _quarter(revenue=60)]
        assert _sum_ttm(quarters, "revenue", "ABC") == 110


class TestSustainedNegativeEarnings:
    def test_true_when_all_trailing_quarters_negative(self):
        quarters = [_quarter(net_income=-10), _quarter(net_income=-20), _quarter(net_income=-5), _quarter(net_income=-1)]
        assert has_sustained_negative_earnings(quarters) is True

    def test_false_when_any_trailing_quarter_is_positive(self):
        quarters = [_quarter(net_income=-10), _quarter(net_income=5), _quarter(net_income=-5), _quarter(net_income=-1)]
        assert has_sustained_negative_earnings(quarters) is False

    def test_false_when_no_net_income_data_at_all(self):
        quarters = [_quarter(net_income=None), _quarter(net_income=None)]
        assert has_sustained_negative_earnings(quarters) is False

    def test_only_considers_lookback_window(self):
        # Older quarters positive, but all within the 4-quarter lookback are negative.
        quarters = [_quarter(net_income=100), _quarter(net_income=-1), _quarter(net_income=-2), _quarter(net_income=-3), _quarter(net_income=-4)]
        assert has_sustained_negative_earnings(quarters) is True
