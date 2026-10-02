import pytest

from app.calculations.cashflow import (
    calculate_fcf,
    calculate_fcf_result,
    classify_fcf_trend,
    fcf_growth_yoy,
    fcf_margin,
    normalize_capex,
)
from app.calculations.models import FCFPattern


class TestNormalizeCapex:
    def test_negative_convention(self):
        assert normalize_capex(-25.0) == 25.0

    def test_positive_convention(self):
        assert normalize_capex(25.0) == 25.0

    def test_none(self):
        assert normalize_capex(None) is None


class TestCalculateFCF:
    def test_negative_capex_convention(self):
        assert calculate_fcf(100.0, -30.0) == pytest.approx(70.0)

    def test_positive_capex_convention(self):
        assert calculate_fcf(100.0, 30.0) == pytest.approx(70.0)

    def test_missing_capex_defaults_zero(self):
        assert calculate_fcf(100.0, None) == pytest.approx(100.0)

    def test_missing_ocf_returns_none(self):
        assert calculate_fcf(None, -30.0) is None


class TestFCFResult:
    def test_includes_margin(self):
        result = calculate_fcf_result(100.0, -30.0, 500.0)
        assert result.free_cash_flow == pytest.approx(70.0)
        assert result.fcf_margin == pytest.approx(0.14)


class TestFCFMargin:
    def test_zero_revenue(self):
        assert fcf_margin(70.0, 0.0) is None


class TestFCFGrowthYoY:
    def test_basic(self):
        assert fcf_growth_yoy(120.0, 100.0) == pytest.approx(0.20)

    def test_negative_prior_year_returns_none(self):
        assert fcf_growth_yoy(50.0, -20.0) is None

    def test_zero_prior_year_returns_none(self):
        assert fcf_growth_yoy(50.0, 0.0) is None


class TestClassifyFCFTrend:
    def test_consistently_increasing(self):
        values = [50.0, 60.0, 72.0, 90.0]
        assert classify_fcf_trend(values) == FCFPattern.CONSISTENTLY_INCREASING

    def test_persistent_negative(self):
        values = [-10.0, -20.0, -5.0, -15.0]
        assert classify_fcf_trend(values) == FCFPattern.NEGATIVE

    def test_declining(self):
        values = [100.0, 80.0, 60.0, 40.0]
        assert classify_fcf_trend(values) == FCFPattern.DECLINING

    def test_volatile(self):
        values = [50.0, -30.0, 60.0, -40.0, 55.0]
        assert classify_fcf_trend(values) == FCFPattern.VOLATILE

    def test_insufficient_data(self):
        assert classify_fcf_trend([50.0]) == FCFPattern.INSUFFICIENT_DATA

    def test_insufficient_data_with_gaps(self):
        assert classify_fcf_trend([50.0, None, None]) == FCFPattern.INSUFFICIENT_DATA
