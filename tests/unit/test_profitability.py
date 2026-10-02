import pytest

from app.calculations.models import EPSTransition, TrendDirection
from app.calculations.profitability import calculate_roic, eps_growth, eps_growth_trend


class TestEPSGrowth:
    def test_normal_positive_growth(self):
        result = eps_growth(1.20, 1.00)
        assert result.transition == EPSTransition.NORMAL
        assert result.growth == pytest.approx(0.20)

    def test_turned_profitable(self):
        result = eps_growth(0.10, -0.20)
        assert result.transition == EPSTransition.TURNED_PROFITABLE
        assert result.growth is None

    def test_turned_unprofitable(self):
        result = eps_growth(-0.10, 0.20)
        assert result.transition == EPSTransition.TURNED_UNPROFITABLE
        assert result.growth is None

    def test_still_negative_improving(self):
        result = eps_growth(-0.10, -0.20)
        assert result.transition == EPSTransition.STILL_NEGATIVE
        assert result.growth == pytest.approx(0.5)  # loss shrank by 50%

    def test_zero_prior_is_unknown(self):
        result = eps_growth(0.10, 0.0)
        assert result.transition == EPSTransition.UNKNOWN
        assert result.growth is None

    def test_missing_values_unknown(self):
        result = eps_growth(None, 1.0)
        assert result.transition == EPSTransition.UNKNOWN


class TestEPSGrowthTrend:
    def test_increasing_eps(self):
        values = [0.50, 0.65, 0.80, 1.00]
        assert eps_growth_trend(values) in (
            TrendDirection.INCREASING,
            TrendDirection.STRONGLY_INCREASING,
        )

    def test_crossing_zero_does_not_crash(self):
        values = [-0.10, -0.02, 0.05, 0.15]
        result = eps_growth_trend(values)
        assert isinstance(result, TrendDirection)


class TestROIC:
    def test_basic(self):
        roic = calculate_roic(
            operating_income=100.0,
            total_debt=200.0,
            shareholders_equity=300.0,
            cash_and_equivalents=50.0,
        )
        # NOPAT = 100 * 0.79 = 79; invested capital = 200+300-50 = 450
        assert roic == pytest.approx(79.0 / 450.0)

    def test_non_positive_invested_capital_returns_none(self):
        roic = calculate_roic(
            operating_income=100.0,
            total_debt=10.0,
            shareholders_equity=-5.0,
            cash_and_equivalents=50.0,
        )
        assert roic is None

    def test_missing_operating_income_returns_none(self):
        roic = calculate_roic(
            operating_income=None,
            total_debt=10.0,
            shareholders_equity=100.0,
            cash_and_equivalents=5.0,
        )
        assert roic is None

    def test_missing_debt_defaults_to_zero(self):
        roic = calculate_roic(
            operating_income=50.0,
            total_debt=None,
            shareholders_equity=100.0,
            cash_and_equivalents=0.0,
        )
        assert roic == pytest.approx((50.0 * 0.79) / 100.0)

    def test_custom_tax_rate(self):
        roic = calculate_roic(
            operating_income=100.0,
            total_debt=0.0,
            shareholders_equity=100.0,
            cash_and_equivalents=0.0,
            tax_rate=0.0,
        )
        assert roic == pytest.approx(1.0)
