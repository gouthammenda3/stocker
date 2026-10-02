import pytest

from app.calculations.valuation.peg import calculate_peg_ratio, normalize_growth_rate_to_percent


class TestNormalizeGrowthRateToPercent:
    def test_decimal_form(self):
        assert normalize_growth_rate_to_percent(0.15) == pytest.approx(15.0)

    def test_whole_number_percent_form(self):
        assert normalize_growth_rate_to_percent(15.0) == pytest.approx(15.0)

    def test_negative_decimal_form(self):
        assert normalize_growth_rate_to_percent(-0.1) == pytest.approx(-10.0)


class TestCalculatePegRatio:
    def test_basic_with_decimal_growth_rate(self):
        result = calculate_peg_ratio(pe_ratio=20.0, expected_eps_growth_rate=0.10)
        assert result.value == pytest.approx(2.0)

    def test_basic_with_whole_number_growth_rate(self):
        result = calculate_peg_ratio(pe_ratio=20.0, expected_eps_growth_rate=10.0)
        assert result.value == pytest.approx(2.0)

    def test_missing_growth_estimate_is_null(self):
        result = calculate_peg_ratio(pe_ratio=20.0, expected_eps_growth_rate=None)
        assert result.value is None
        assert result.reason == "missing_growth_estimate"

    def test_non_positive_growth_estimate_is_null(self):
        result = calculate_peg_ratio(pe_ratio=20.0, expected_eps_growth_rate=-0.05)
        assert result.value is None
        assert result.reason == "non_positive_growth_estimate"

    def test_missing_pe_is_null(self):
        result = calculate_peg_ratio(pe_ratio=None, expected_eps_growth_rate=0.1)
        assert result.value is None
        assert result.reason == "missing_or_invalid_pe_ratio"

    def test_negative_pe_is_invalid(self):
        result = calculate_peg_ratio(pe_ratio=-5.0, expected_eps_growth_rate=0.1)
        assert result.value is None
        assert result.reason == "missing_or_invalid_pe_ratio"
