import pytest

from app.calculations.margins import (
    gross_margin,
    margin_change,
    margin_trend,
    net_margin,
    operating_margin,
)
from app.calculations.models import TrendDirection


class TestMarginFormulas:
    def test_gross_margin(self):
        assert gross_margin(40.0, 100.0) == pytest.approx(0.40)

    def test_operating_margin(self):
        assert operating_margin(20.0, 100.0) == pytest.approx(0.20)

    def test_net_margin(self):
        assert net_margin(10.0, 100.0) == pytest.approx(0.10)

    def test_zero_revenue_returns_none(self):
        assert gross_margin(40.0, 0.0) is None
        assert operating_margin(20.0, 0.0) is None
        assert net_margin(10.0, 0.0) is None

    def test_none_inputs_return_none(self):
        assert operating_margin(None, 100.0) is None
        assert operating_margin(20.0, None) is None

    def test_negative_revenue_does_not_crash(self):
        result = operating_margin(-5.0, -20.0)
        assert result == pytest.approx(0.25)


class TestMarginChange:
    def test_basic(self):
        assert margin_change(0.22, 0.20) == pytest.approx(0.02)

    def test_none_inputs(self):
        assert margin_change(None, 0.20) is None


class TestMarginTrend:
    def test_expanding_margins(self):
        # Steady +2pp/quarter expansion (not accelerating) classifies as
        # INCREASING; see test_strongly_expanding_margins for acceleration.
        margins = [0.18, 0.20, 0.22, 0.24]
        assert margin_trend(margins) == TrendDirection.INCREASING

    def test_strongly_expanding_margins(self):
        margins = [0.10, 0.14, 0.20, 0.28]
        assert margin_trend(margins) == TrendDirection.STRONGLY_INCREASING

    def test_stable_margins(self):
        margins = [0.20, 0.201, 0.199, 0.202]
        assert margin_trend(margins) == TrendDirection.STABLE

    def test_deteriorating_margins(self):
        margins = [0.25, 0.20, 0.15, 0.10]
        assert margin_trend(margins) == TrendDirection.STRONGLY_DECREASING
