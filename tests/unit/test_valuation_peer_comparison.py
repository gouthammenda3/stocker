import pytest

from app.calculations.valuation.peer_comparison import (
    calculate_peer_median,
    calculate_relative_discount,
    compare_to_peers,
    filter_peer_outliers,
    winsorize,
)


class TestFilterPeerOutliers:
    def test_drops_extreme_values(self):
        values = [15.0, 20.0, 800.0, 18.0, None]
        filtered = filter_peer_outliers(values, sanity_bound=200.0)
        assert filtered == [15.0, 20.0, 18.0]

    def test_drops_extreme_negative_values(self):
        values = [10.0, -250.0, 12.0]
        filtered = filter_peer_outliers(values, sanity_bound=200.0)
        assert filtered == [10.0, 12.0]


class TestWinsorize:
    def test_clamps_extremes(self):
        values = [1.0, 2.0, 3.0, 4.0, 5.0, 100.0]
        result = winsorize(values, lower_pct=5.0, upper_pct=95.0)
        assert max(result) < 100.0

    def test_small_sample_is_noop(self):
        assert winsorize([5.0]) == [5.0]


class TestCalculatePeerMedian:
    def test_basic(self):
        median, sample_size = calculate_peer_median([10.0, 20.0, 30.0], apply_winsorization=False)
        assert median == pytest.approx(20.0)
        assert sample_size == 3

    def test_insufficient_sample_returns_none(self):
        median, sample_size = calculate_peer_median([10.0, 20.0], min_sample=3)
        assert median is None
        assert sample_size == 2

    def test_outliers_excluded_before_minimum_check(self):
        median, sample_size = calculate_peer_median(
            [10.0, 20.0, 5000.0], sanity_bound=200.0, min_sample=3
        )
        assert median is None  # only 2 remain after filtering
        assert sample_size == 2


class TestCalculateRelativeDiscount:
    def test_company_cheaper_than_peers(self):
        discount = calculate_relative_discount(18.0, 26.0)
        assert discount == pytest.approx((18.0 / 26.0) - 1.0)
        assert discount < 0

    def test_company_more_expensive_than_peers(self):
        discount = calculate_relative_discount(30.0, 20.0)
        assert discount > 0

    def test_missing_inputs(self):
        assert calculate_relative_discount(None, 20.0) is None
        assert calculate_relative_discount(10.0, None) is None
        assert calculate_relative_discount(10.0, 0.0) is None


class TestCompareToPeers:
    def test_basic(self):
        result = compare_to_peers(18.0, [15.0, 20.0, 25.0, 30.0])
        assert result.peer_median is not None
        assert result.relative_discount is not None
        assert result.reason is None

    def test_missing_company_value(self):
        result = compare_to_peers(None, [15.0, 20.0, 25.0])
        assert result.reason == "missing_company_value"

    def test_insufficient_peer_sample(self):
        result = compare_to_peers(18.0, [15.0], min_sample=3)
        assert result.reason == "insufficient_peer_sample"
        assert result.peer_median is None
