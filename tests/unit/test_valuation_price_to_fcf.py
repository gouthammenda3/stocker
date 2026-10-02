import pytest

from app.calculations.valuation.price_to_fcf import calculate_price_to_fcf


class TestCalculatePriceToFcf:
    def test_basic(self):
        result = calculate_price_to_fcf(market_cap=1_000.0, fcf_ttm=100.0)
        assert result.value == pytest.approx(10.0)

    def test_negative_fcf_is_null(self):
        result = calculate_price_to_fcf(market_cap=1_000.0, fcf_ttm=-50.0)
        assert result.value is None
        assert result.reason == "negative_ttm_fcf"

    def test_zero_fcf_is_null(self):
        result = calculate_price_to_fcf(market_cap=1_000.0, fcf_ttm=0.0)
        assert result.value is None
        assert result.reason == "near_zero_ttm_fcf"

    def test_missing_fcf(self):
        result = calculate_price_to_fcf(market_cap=1_000.0, fcf_ttm=None)
        assert result.value is None
        assert result.reason == "missing_ttm_fcf"

    def test_missing_market_cap(self):
        result = calculate_price_to_fcf(market_cap=None, fcf_ttm=100.0)
        assert result.value is None
        assert result.reason == "missing_market_cap"
