import pytest

from app.calculations.models import DCFParameters
from app.calculations.valuation.intrinsic_value import (
    assess_fcf_stability,
    calculate_dcf,
    calculate_dcf_sensitivity,
)
from app.calculations.models import DataQuality


class TestDcfParametersValidation:
    def test_valid_defaults(self):
        assert DCFParameters().validate() == []

    def test_discount_rate_must_exceed_terminal_growth_rate(self):
        params = DCFParameters(discount_rate=0.02, terminal_growth_rate=0.025)
        errors = params.validate()
        assert any("discount_rate must exceed" in e for e in errors)

    def test_growth_years_out_of_bounds(self):
        params = DCFParameters(growth_years=50)
        errors = params.validate()
        assert any("growth_years" in e for e in errors)

    def test_margin_of_safety_out_of_bounds(self):
        params = DCFParameters(margin_of_safety=1.5)
        errors = params.validate()
        assert any("margin_of_safety" in e for e in errors)


class TestAssessFcfStability:
    def test_stable_positive_history(self):
        is_unstable, insufficient = assess_fcf_stability([100.0, 105.0, 110.0, 115.0, 120.0])
        assert is_unstable is False
        assert insufficient is False

    def test_negative_value_in_history_is_unstable(self):
        is_unstable, insufficient = assess_fcf_stability([100.0, -10.0, 110.0, 115.0])
        assert is_unstable is True

    def test_insufficient_history(self):
        is_unstable, insufficient = assess_fcf_stability([100.0, 110.0])
        assert insufficient is True

    def test_highly_volatile_history(self):
        is_unstable, insufficient = assess_fcf_stability([10.0, 200.0, 5.0, 150.0])
        assert is_unstable is True
        assert insufficient is False


class TestCalculateDcf:
    def test_basic_result_with_stable_history(self):
        result = calculate_dcf(
            fcf_ttm=100.0,
            shares_outstanding=10.0,
            fcf_history=[90.0, 95.0, 98.0, 100.0],
        )
        assert result.value_per_share is not None
        assert result.value_per_share > 0
        assert result.confidence == DataQuality.HIGH
        assert len(result.scenarios) == 3
        assert result.unavailable_reason is None

    def test_negative_fcf_never_forces_a_result(self):
        result = calculate_dcf(fcf_ttm=-50.0, shares_outstanding=10.0)
        assert result.value_per_share is None
        assert result.unavailable_reason == "non_positive_ttm_fcf"

    def test_zero_fcf_never_forces_a_result(self):
        result = calculate_dcf(fcf_ttm=0.0, shares_outstanding=10.0)
        assert result.value_per_share is None
        assert result.unavailable_reason == "non_positive_ttm_fcf"

    def test_missing_fcf(self):
        result = calculate_dcf(fcf_ttm=None, shares_outstanding=10.0)
        assert result.value_per_share is None
        assert result.unavailable_reason == "missing_ttm_fcf"

    def test_missing_shares_outstanding(self):
        result = calculate_dcf(fcf_ttm=100.0, shares_outstanding=None)
        assert result.value_per_share is None
        assert result.unavailable_reason == "missing_shares_outstanding"

    def test_zero_shares_outstanding(self):
        result = calculate_dcf(fcf_ttm=100.0, shares_outstanding=0.0)
        assert result.value_per_share is None
        assert result.unavailable_reason == "missing_shares_outstanding"

    def test_invalid_parameters_rejected(self):
        bad_params = DCFParameters(discount_rate=0.01, terminal_growth_rate=0.03)
        result = calculate_dcf(fcf_ttm=100.0, shares_outstanding=10.0, params=bad_params)
        assert result.value_per_share is None
        assert "invalid_dcf_parameters" in result.unavailable_reason

    def test_unstable_cash_flow_reduces_confidence(self):
        result = calculate_dcf(
            fcf_ttm=100.0,
            shares_outstanding=10.0,
            fcf_history=[10.0, 200.0, 5.0, 150.0],
        )
        assert result.confidence == DataQuality.MEDIUM

    def test_insufficient_history_reduces_confidence_to_low(self):
        result = calculate_dcf(fcf_ttm=100.0, shares_outstanding=10.0, fcf_history=[100.0])
        assert result.confidence == DataQuality.LOW


class TestCalculateDcfSensitivity:
    def test_bear_base_bull_ordering(self):
        params = DCFParameters()
        scenarios = calculate_dcf_sensitivity(100.0, 10.0, params)
        by_name = {s.name: s for s in scenarios}
        assert set(by_name) == {"bear", "base", "bull"}
        # Bull case (higher growth, lower discount rate) should produce a
        # higher per-share value than the bear case.
        assert by_name["bull"].value_per_share > by_name["bear"].value_per_share
