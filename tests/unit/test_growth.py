import pytest

from app.calculations.growth import (
    qoq_growth,
    qoq_growth_series,
    revenue_growth_trend,
    yoy_growth,
    yoy_growth_series,
)
from app.calculations.models import TrendDirection


class TestQoQGrowth:
    def test_basic(self):
        assert qoq_growth(110.0, 100.0) == pytest.approx(0.10)

    def test_none_inputs(self):
        assert qoq_growth(None, 100.0) is None
        assert qoq_growth(110.0, None) is None

    def test_zero_previous(self):
        assert qoq_growth(110.0, 0.0) is None


class TestYoYGrowth:
    def test_basic(self):
        assert yoy_growth(140.0, 100.0) == pytest.approx(0.40)

    def test_zero_year_ago(self):
        assert yoy_growth(140.0, 0.0) is None

    def test_negative_revenue_does_not_crash(self):
        # Negative "revenue" shouldn't occur in practice but the formula
        # must not raise; (-10 / -20) - 1 == -0.5.
        result = yoy_growth(-10.0, -20.0)
        assert result == pytest.approx(-0.5)


class TestSeries:
    def test_qoq_series_length(self):
        values = [100.0, 110.0, 121.0]
        series = qoq_growth_series(values)
        assert len(series) == 2
        assert series[0] == pytest.approx(0.10)

    def test_yoy_series_offset_by_four(self):
        values = [100.0, 102.0, 104.0, 106.0, 110.0, 112.0]
        series = yoy_growth_series(values)
        assert len(series) == 2
        assert series[0] == pytest.approx((110.0 / 100.0) - 1)

    def test_yoy_series_too_short_returns_empty(self):
        assert yoy_growth_series([100.0, 110.0]) == []


class TestRevenueGrowthTrend:
    def test_accelerating_growth_rates(self):
        rates = [0.07, 0.09, 0.11, 0.14]
        assert revenue_growth_trend(rates) == TrendDirection.STRONGLY_INCREASING

    def test_decelerating_growth_rates(self):
        rates = [0.14, 0.09, 0.05, -0.02]
        assert revenue_growth_trend(rates) in (
            TrendDirection.DECREASING,
            TrendDirection.STRONGLY_DECREASING,
        )
