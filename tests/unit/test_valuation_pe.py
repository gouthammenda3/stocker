import pytest

from app.calculations.valuation.pe import MAX_REASONABLE_PE, calculate_pe_ratio, calculate_pe_ratio_from_market_cap


class TestCalculatePeRatio:
    def test_basic(self):
        result = calculate_pe_ratio(market_price=100.0, eps_diluted_ttm=5.0)
        assert result.value == pytest.approx(20.0)
        assert result.reason is None

    def test_negative_eps_returns_null_with_reason(self):
        result = calculate_pe_ratio(market_price=100.0, eps_diluted_ttm=-2.0)
        assert result.value is None
        assert result.reason == "negative_ttm_earnings"

    def test_zero_eps_returns_null_with_reason(self):
        result = calculate_pe_ratio(market_price=100.0, eps_diluted_ttm=0.0)
        assert result.value is None
        assert result.reason == "near_zero_ttm_earnings"

    def test_extremely_small_positive_eps_is_near_zero(self):
        result = calculate_pe_ratio(market_price=100.0, eps_diluted_ttm=0.001)
        assert result.value is None
        assert result.reason == "near_zero_ttm_earnings"

    def test_missing_eps(self):
        result = calculate_pe_ratio(market_price=100.0, eps_diluted_ttm=None)
        assert result.value is None
        assert result.reason == "missing_ttm_earnings"

    def test_missing_price(self):
        result = calculate_pe_ratio(market_price=None, eps_diluted_ttm=5.0)
        assert result.value is None
        assert result.reason == "missing_market_price"

    def test_zero_price(self):
        result = calculate_pe_ratio(market_price=0.0, eps_diluted_ttm=5.0)
        assert result.value is None
        assert result.reason == "missing_market_price"

    def test_boundary_at_max_reasonable_pe(self):
        # price / eps == MAX_REASONABLE_PE exactly should still be valid.
        eps = 100.0 / MAX_REASONABLE_PE
        result = calculate_pe_ratio(market_price=100.0, eps_diluted_ttm=eps)
        assert result.value == pytest.approx(MAX_REASONABLE_PE)


class TestCalculatePeRatioFromMarketCap:
    def test_basic(self):
        result = calculate_pe_ratio_from_market_cap(market_cap=2_000.0, net_income_ttm=100.0)
        assert result.value == pytest.approx(20.0)

    def test_negative_income(self):
        result = calculate_pe_ratio_from_market_cap(market_cap=2_000.0, net_income_ttm=-10.0)
        assert result.value is None
        assert result.reason == "negative_ttm_earnings"

    def test_missing_market_cap(self):
        result = calculate_pe_ratio_from_market_cap(market_cap=None, net_income_ttm=10.0)
        assert result.value is None
        assert result.reason == "missing_market_cap"

    def test_missing_income(self):
        result = calculate_pe_ratio_from_market_cap(market_cap=1000.0, net_income_ttm=None)
        assert result.value is None
        assert result.reason == "missing_ttm_earnings"
