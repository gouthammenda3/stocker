from app.calculations.models import TrendDirection
from app.calculations.trend import detect_trend


class TestDetectTrend:
    def test_insufficient_data_returns_flag(self):
        assert detect_trend([1.0]) == TrendDirection.INSUFFICIENT_DATA
        assert detect_trend([None, None, 1.0]) == TrendDirection.INSUFFICIENT_DATA

    def test_accelerating_growth_is_strongly_increasing(self):
        # Mirrors the spec example: Q1 +7%, Q2 +9%, Q3 +11%, Q4 +14% (already
        # rate values -> use method="diff").
        rates = [0.07, 0.09, 0.11, 0.14]
        assert detect_trend(rates, method="diff") == TrendDirection.STRONGLY_INCREASING

    def test_steady_moderate_growth_is_increasing(self):
        values = [100.0, 104.0, 108.0, 112.0]
        assert detect_trend(values) == TrendDirection.INCREASING

    def test_strong_consistent_growth_is_strongly_increasing(self):
        values = [100.0, 115.0, 132.0, 150.0]
        assert detect_trend(values) == TrendDirection.STRONGLY_INCREASING

    def test_flat_series_is_stable(self):
        values = [100.0, 101.0, 99.5, 100.2]
        assert detect_trend(values) == TrendDirection.STABLE

    def test_whipsaw_series_is_volatile(self):
        values = [100.0, 130.0, 80.0, 120.0, 70.0]
        assert detect_trend(values) == TrendDirection.VOLATILE

    def test_consistent_decline_is_decreasing_or_strong(self):
        values = [100.0, 95.0, 90.0, 85.0]
        assert detect_trend(values) in (
            TrendDirection.DECREASING,
            TrendDirection.STRONGLY_DECREASING,
        )

    def test_steep_decline_is_strongly_decreasing(self):
        values = [100.0, 80.0, 60.0, 40.0]
        assert detect_trend(values) == TrendDirection.STRONGLY_DECREASING

    def test_none_gaps_are_skipped_not_fatal(self):
        values = [100.0, None, 110.0, 121.0]
        # Should not raise and should still classify with remaining points.
        result = detect_trend(values)
        assert isinstance(result, TrendDirection)

    def test_diff_method_handles_zero_crossing(self):
        # pct_change would divide by zero here; diff must not raise.
        margins = [0.0, 0.02, 0.04, 0.06]
        result = detect_trend(margins, method="diff")
        assert isinstance(result, TrendDirection)
