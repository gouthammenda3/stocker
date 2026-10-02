import pytest

from app.calculations.valuation.earnings_yield import (
    calculate_earnings_yield,
    calculate_earnings_yield_from_pe,
)


class TestCalculateEarningsYield:
    def test_basic(self):
        result = calculate_earnings_yield(market_cap=1_000.0, net_income_ttm=50.0)
        assert result.value == pytest.approx(0.05)

    def test_negative_income_is_meaningful_not_nulled(self):
        result = calculate_earnings_yield(market_cap=1_000.0, net_income_ttm=-20.0)
        assert result.value == pytest.approx(-0.02)
        assert result.reason is None

    def test_missing_income(self):
        result = calculate_earnings_yield(market_cap=1_000.0, net_income_ttm=None)
        assert result.value is None
        assert result.reason == "missing_ttm_earnings"

    def test_missing_market_cap(self):
        result = calculate_earnings_yield(market_cap=None, net_income_ttm=50.0)
        assert result.value is None
        assert result.reason == "missing_market_cap"


class TestCalculateEarningsYieldFromPe:
    def test_basic(self):
        result = calculate_earnings_yield_from_pe(20.0)
        assert result.value == pytest.approx(0.05)

    def test_negative_pe_is_invalid(self):
        result = calculate_earnings_yield_from_pe(-20.0)
        assert result.value is None
        assert result.reason == "missing_or_invalid_pe_ratio"

    def test_missing_pe(self):
        result = calculate_earnings_yield_from_pe(None)
        assert result.value is None
        assert result.reason == "missing_or_invalid_pe_ratio"
