import pytest

from app.calculations.valuation.fair_value import (
    calculate_historical_multiple_fair_value,
    calculate_margin_of_safety,
    calculate_peer_multiple_fair_value,
    combine_fair_value_methods,
)


class TestCalculateHistoricalMultipleFairValue:
    def test_basic(self):
        value = calculate_historical_multiple_fair_value(per_share_metric=6.0, historical_multiple=24.0)
        assert value == pytest.approx(144.0)

    def test_missing_inputs(self):
        assert calculate_historical_multiple_fair_value(None, 24.0) is None
        assert calculate_historical_multiple_fair_value(6.0, None) is None
        assert calculate_historical_multiple_fair_value(6.0, -1.0) is None


class TestCalculatePeerMultipleFairValue:
    def test_basic(self):
        value = calculate_peer_multiple_fair_value(per_share_metric=6.0, peer_median_multiple=22.0)
        assert value == pytest.approx(132.0)


class TestCombineFairValueMethods:
    def test_all_methods_available(self):
        method_values = {
            "historical_pe": 144.0,
            "peer_pe": 132.0,
            "historical_price_to_fcf": 140.0,
            "peer_price_to_fcf": 125.0,
            "ev_ebitda": 138.0,
            "dcf": 150.0,
        }
        estimate = combine_fair_value_methods(method_values)
        assert estimate.base is not None
        assert estimate.low <= estimate.base <= estimate.high
        assert all(m.is_valid for m in estimate.methods)
        assert sum(m.weight for m in estimate.methods) == pytest.approx(1.0)

    def test_dcf_unavailable_renormalizes_remaining_weights(self):
        method_values = {
            "historical_pe": 144.0,
            "peer_pe": 132.0,
            "historical_price_to_fcf": None,
            "peer_price_to_fcf": None,
            "ev_ebitda": None,
            "dcf": None,
        }
        estimate = combine_fair_value_methods(method_values)
        valid_weights = [m.weight for m in estimate.methods if m.is_valid]
        assert sum(valid_weights) == pytest.approx(1.0)
        invalid = [m for m in estimate.methods if not m.is_valid]
        assert all(m.weight == 0.0 for m in invalid)
        assert all(m.reason is not None for m in invalid)

    def test_single_valid_method_collapses_range(self):
        method_values = {"historical_pe": 100.0}
        estimate = combine_fair_value_methods(method_values)
        assert estimate.low == estimate.base == estimate.high == pytest.approx(100.0)

    def test_no_valid_methods_returns_all_none(self):
        method_values = {"historical_pe": None, "peer_pe": None}
        estimate = combine_fair_value_methods(method_values)
        assert estimate.low is None
        assert estimate.base is None
        assert estimate.high is None

    def test_negative_or_zero_values_are_treated_as_invalid(self):
        method_values = {"historical_pe": -10.0, "peer_pe": 0.0, "dcf": 100.0}
        estimate = combine_fair_value_methods(method_values)
        assert estimate.base == pytest.approx(100.0)


class TestCalculateMarginOfSafety:
    def test_basic(self):
        from app.calculations.valuation.fair_value import combine_fair_value_methods

        estimate = combine_fair_value_methods({"historical_pe": 125.0, "dcf": 125.0})
        result = calculate_margin_of_safety(market_price=100.0, fair_value=estimate)
        assert result.margin_of_safety_base == pytest.approx(0.20)

    def test_missing_market_price_returns_none(self):
        from app.calculations.valuation.fair_value import combine_fair_value_methods

        estimate = combine_fair_value_methods({"historical_pe": 125.0})
        result = calculate_margin_of_safety(market_price=None, fair_value=estimate)
        assert result is None

    def test_example_from_spec(self):
        from app.calculations.models import FairValueEstimate

        fair_value = FairValueEstimate(low=105.0, base=125.0, high=145.0, methods=())
        result = calculate_margin_of_safety(market_price=100.0, fair_value=fair_value)
        assert result.margin_of_safety_base == pytest.approx(0.20)
        assert result.margin_of_safety_low == pytest.approx((105.0 - 100.0) / 105.0, abs=1e-4)
        assert result.margin_of_safety_high == pytest.approx((145.0 - 100.0) / 145.0, abs=1e-4)
