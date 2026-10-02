import pytest

from app.calculations.valuation.historical_percentile import (
    calculate_historical_percentile,
    summarize_historical_distribution,
)


class TestCalculateHistoricalPercentile:
    def test_basic(self):
        historical = [float(x) for x in range(10, 40)]  # 30 observations: 10..39
        result = calculate_historical_percentile(18.0, historical)
        # 9 of 30 values (10..18) are <= 18 -> 30.0th percentile
        assert result == pytest.approx(30.0)

    def test_insufficient_sample_returns_none(self):
        result = calculate_historical_percentile(18.0, [10.0, 20.0, 30.0], min_observations=12)
        assert result is None

    def test_missing_current_value_returns_none(self):
        historical = [float(x) for x in range(10, 40)]
        result = calculate_historical_percentile(None, historical)
        assert result is None

    def test_current_value_above_all_history_is_100th_percentile(self):
        historical = [float(x) for x in range(1, 13)]
        result = calculate_historical_percentile(1000.0, historical)
        assert result == pytest.approx(100.0)

    def test_current_value_below_all_history_is_near_zero_percentile(self):
        historical = [float(x) for x in range(1, 13)]
        result = calculate_historical_percentile(-5.0, historical)
        assert result == pytest.approx(0.0)

    def test_ignores_none_entries_in_history(self):
        historical = [float(x) for x in range(1, 13)] + [None, None]
        result = calculate_historical_percentile(6.0, historical)
        assert result is not None


class TestSummarizeHistoricalDistribution:
    def test_basic(self):
        historical = [float(x) for x in range(1, 13)]  # 1..12
        summary = summarize_historical_distribution(historical)
        assert summary.sample_size == 12
        assert summary.median == pytest.approx(6.5)
        assert summary.p10 is not None
        assert summary.p90 is not None

    def test_insufficient_sample_returns_all_none(self):
        summary = summarize_historical_distribution([1.0, 2.0, 3.0], min_observations=12)
        assert summary.sample_size == 3
        assert summary.median is None
        assert summary.p10 is None
        assert summary.p90 is None

    def test_single_historical_point(self):
        summary = summarize_historical_distribution([42.0], min_observations=12)
        assert summary.sample_size == 1
        assert summary.median is None
