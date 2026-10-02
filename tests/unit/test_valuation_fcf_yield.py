import pytest

from app.calculations.valuation.fcf_yield import calculate_fcf_yield


class TestCalculateFcfYield:
    def test_basic(self):
        result = calculate_fcf_yield(market_cap=1_000.0, fcf_ttm=62.0)
        assert result.value == pytest.approx(0.062)

    def test_negative_fcf_is_meaningful_not_nulled(self):
        """Unlike Price-to-FCF, a negative yield is an intentional, valid
        signal (cash burn relative to market cap)."""
        result = calculate_fcf_yield(market_cap=1_000.0, fcf_ttm=-50.0)
        assert result.value == pytest.approx(-0.05)
        assert result.reason is None

    def test_zero_fcf_is_meaningful_not_nulled(self):
        result = calculate_fcf_yield(market_cap=1_000.0, fcf_ttm=0.0)
        assert result.value == pytest.approx(0.0)

    def test_missing_fcf(self):
        result = calculate_fcf_yield(market_cap=1_000.0, fcf_ttm=None)
        assert result.value is None
        assert result.reason == "missing_ttm_fcf"

    def test_missing_market_cap(self):
        result = calculate_fcf_yield(market_cap=None, fcf_ttm=62.0)
        assert result.value is None
        assert result.reason == "missing_market_cap"
