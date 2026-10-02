from datetime import date

import pytest

from app.calculations.models import ForwardEpsEstimate
from app.calculations.valuation.forward_pe import calculate_forward_pe


class TestCalculateForwardPe:
    def test_basic(self):
        estimate = ForwardEpsEstimate(eps_estimate=5.0, estimate_date=date(2024, 1, 1))
        result = calculate_forward_pe(100.0, estimate, as_of_date=date(2024, 6, 1))
        assert result.value == pytest.approx(20.0)
        assert result.reason is None

    def test_missing_estimate_is_null(self):
        result = calculate_forward_pe(100.0, None)
        assert result.value is None
        assert result.reason == "missing_forward_eps_estimate"

    def test_missing_price_is_null(self):
        estimate = ForwardEpsEstimate(eps_estimate=5.0, estimate_date=date(2024, 1, 1))
        result = calculate_forward_pe(None, estimate)
        assert result.value is None
        assert result.reason == "missing_market_price"

    def test_non_positive_estimate_is_null(self):
        estimate = ForwardEpsEstimate(eps_estimate=-1.0, estimate_date=date(2024, 1, 1))
        result = calculate_forward_pe(100.0, estimate)
        assert result.value is None
        assert result.reason == "non_positive_forward_eps_estimate"

    def test_future_estimate_rejected_for_backtest_as_of_date(self):
        """An estimate dated after as_of_date was not yet knowable on that
        date -- this is the core no-look-ahead-bias guard."""
        estimate = ForwardEpsEstimate(eps_estimate=5.0, estimate_date=date(2024, 12, 1))
        result = calculate_forward_pe(100.0, estimate, as_of_date=date(2024, 6, 1))
        assert result.value is None
        assert result.reason == "forward_estimate_not_yet_available"

    def test_estimate_dated_exactly_on_as_of_date_is_allowed(self):
        estimate = ForwardEpsEstimate(eps_estimate=5.0, estimate_date=date(2024, 6, 1))
        result = calculate_forward_pe(100.0, estimate, as_of_date=date(2024, 6, 1))
        assert result.value == pytest.approx(20.0)

    def test_no_as_of_date_allows_any_estimate(self):
        estimate = ForwardEpsEstimate(eps_estimate=5.0, estimate_date=date(2099, 1, 1))
        result = calculate_forward_pe(100.0, estimate)
        assert result.value == pytest.approx(20.0)
