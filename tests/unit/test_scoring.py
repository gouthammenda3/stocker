import pytest

from app.calculations.models import (
    EPSTransition,
    FCFPattern,
    FundamentalInputs,
    LeverageResult,
    TrendDirection,
)
from app.calculations.scoring import (
    calculate_fundamental_score,
    score_cash,
    score_debt,
    score_eps,
    score_fcf,
    score_margin,
    score_revenue,
    score_roic,
)


class TestScoreRevenue:
    def test_strong_accelerating_growth_scores_high(self):
        score = score_revenue(0.18, TrendDirection.STRONGLY_INCREASING, weight=15.0)
        assert score > 13.0

    def test_persistent_contraction_scores_low(self):
        score = score_revenue(-0.15, TrendDirection.STRONGLY_DECREASING, weight=15.0)
        assert score < 2.0

    def test_missing_data_is_neutral_not_zero(self):
        score = score_revenue(None, TrendDirection.INSUFFICIENT_DATA, weight=15.0)
        assert 0.0 < score < 15.0

    def test_score_never_exceeds_weight(self):
        score = score_revenue(1.0, TrendDirection.STRONGLY_INCREASING, weight=15.0)
        assert score <= 15.0


class TestScoreMargin:
    def test_healthy_expanding_margin(self):
        score = score_margin(0.25, TrendDirection.STRONGLY_INCREASING, weight=15.0)
        assert score > 12.0

    def test_poor_deteriorating_margin(self):
        score = score_margin(0.01, TrendDirection.STRONGLY_DECREASING, weight=15.0)
        assert score < 3.0


class TestScoreFCF:
    def test_consistently_increasing_strong_margin(self):
        score = score_fcf(FCFPattern.CONSISTENTLY_INCREASING, 0.25, 0.20, weight=20.0)
        assert score > 17.0

    def test_negative_fcf_scores_low(self):
        score = score_fcf(FCFPattern.NEGATIVE, None, None, weight=20.0)
        assert score < 6.0


class TestScoreEPS:
    def test_turned_profitable_capped_below_max(self):
        score = score_eps(None, EPSTransition.TURNED_PROFITABLE, TrendDirection.INCREASING, weight=15.0)
        assert 0.0 < score < 15.0

    def test_turned_unprofitable_scores_low(self):
        score = score_eps(None, EPSTransition.TURNED_UNPROFITABLE, TrendDirection.DECREASING, weight=15.0)
        assert score < 3.0

    def test_single_quarter_does_not_dominate(self):
        # Huge one-quarter growth but a decreasing multi-quarter trend
        # should not produce a near-perfect score.
        score = score_eps(0.90, EPSTransition.NORMAL, TrendDirection.DECREASING, weight=15.0)
        assert score < 12.0


class TestScoreROIC:
    def test_strong_roic(self):
        assert score_roic(0.25, weight=15.0) == pytest.approx(15.0)

    def test_negative_roic(self):
        assert score_roic(-0.05, weight=15.0) == pytest.approx(0.0)

    def test_missing_roic_is_neutral(self):
        score = score_roic(None, weight=15.0)
        assert 0.0 < score < 15.0


class TestScoreDebt:
    def test_sweet_spot_leverage(self):
        leverage = LeverageResult(debt_to_equity=0.6, debt_to_assets=0.3, negative_equity=False)
        assert score_debt(leverage, weight=10.0) == pytest.approx(10.0)

    def test_excessive_leverage_scores_zero(self):
        leverage = LeverageResult(debt_to_equity=4.0, debt_to_assets=0.9, negative_equity=False)
        assert score_debt(leverage, weight=10.0) == pytest.approx(0.0)

    def test_negative_equity_penalized(self):
        leverage = LeverageResult(debt_to_equity=None, debt_to_assets=None, negative_equity=True)
        assert score_debt(leverage, weight=10.0) == pytest.approx(1.5)

    def test_zero_debt_not_automatically_optimal(self):
        leverage = LeverageResult(debt_to_equity=0.0, debt_to_assets=0.0, negative_equity=False)
        sweet_spot = LeverageResult(debt_to_equity=0.45, debt_to_assets=0.3, negative_equity=False)
        assert score_debt(leverage, weight=10.0) < score_debt(sweet_spot, weight=10.0)


class TestScoreCash:
    def test_strong_cash_relative_to_debt(self):
        score = score_cash(cash_and_equivalents=150.0, total_debt=100.0, total_assets=1000.0, weight=10.0)
        assert score == pytest.approx(10.0)

    def test_weak_cash_relative_to_debt(self):
        score = score_cash(cash_and_equivalents=5.0, total_debt=200.0, total_assets=1000.0, weight=10.0)
        assert score < 3.0

    def test_no_debt_uses_assets_ratio(self):
        score = score_cash(cash_and_equivalents=100.0, total_debt=0.0, total_assets=500.0, weight=10.0)
        assert score > 0.0

    def test_missing_cash_is_neutral(self):
        score = score_cash(cash_and_equivalents=None, total_debt=100.0, total_assets=1000.0, weight=10.0)
        assert 0.0 < score < 10.0


def _make_inputs(**overrides) -> FundamentalInputs:
    defaults = dict(
        quarters_available=12,
        revenue_growth_yoy=0.15,
        revenue_growth_trend=TrendDirection.STRONGLY_INCREASING,
        operating_margin=0.22,
        operating_margin_change=0.02,
        operating_margin_trend=TrendDirection.INCREASING,
        fcf_latest=120.0,
        fcf_margin=0.18,
        fcf_growth_yoy=0.20,
        fcf_pattern=FCFPattern.CONSISTENTLY_INCREASING,
        eps_growth_yoy=0.18,
        eps_transition=EPSTransition.NORMAL,
        eps_growth_trend=TrendDirection.INCREASING,
        roic=0.18,
        leverage=LeverageResult(debt_to_equity=0.4, debt_to_assets=0.25, negative_equity=False),
        cash_and_equivalents=300.0,
        total_debt=200.0,
        total_assets=1500.0,
    )
    defaults.update(overrides)
    return FundamentalInputs(**defaults)


class TestCalculateFundamentalScore:
    def test_strong_company_scores_high(self):
        result = calculate_fundamental_score(_make_inputs())
        assert result.fundamental_score > 80.0
        assert 0.0 <= result.fundamental_score <= 100.0

    def test_weak_company_scores_low(self):
        weak = _make_inputs(
            revenue_growth_yoy=-0.20,
            revenue_growth_trend=TrendDirection.STRONGLY_DECREASING,
            operating_margin=-0.05,
            operating_margin_trend=TrendDirection.STRONGLY_DECREASING,
            fcf_latest=-50.0,
            fcf_margin=None,
            fcf_growth_yoy=None,
            fcf_pattern=FCFPattern.NEGATIVE,
            eps_growth_yoy=None,
            eps_transition=EPSTransition.TURNED_UNPROFITABLE,
            eps_growth_trend=TrendDirection.STRONGLY_DECREASING,
            roic=-0.10,
            leverage=LeverageResult(debt_to_equity=5.0, debt_to_assets=0.95, negative_equity=False),
            cash_and_equivalents=5.0,
            total_debt=500.0,
            total_assets=600.0,
        )
        result = calculate_fundamental_score(weak)
        assert result.fundamental_score < 20.0

    def test_components_sum_to_total(self):
        result = calculate_fundamental_score(_make_inputs())
        component_sum = (
            result.revenue_score
            + result.margin_score
            + result.free_cash_flow_score
            + result.eps_score
            + result.roic_score
            + result.debt_score
            + result.cash_score
        )
        assert component_sum == pytest.approx(result.fundamental_score, abs=0.01)

    def test_custom_weights_still_sum_correctly(self):
        result = calculate_fundamental_score(
            _make_inputs(),
            weight_revenue=10.0,
            weight_margin=10.0,
            weight_fcf=20.0,
            weight_eps=20.0,
            weight_roic=15.0,
            weight_debt=15.0,
            weight_cash=10.0,
        )
        assert result.revenue_score <= 10.0
        assert result.fundamental_score <= 100.0

    def test_score_is_explainable_from_components(self):
        result = calculate_fundamental_score(_make_inputs())
        assert result.inputs.revenue_growth_yoy == 0.15
        assert result.inputs.roic == 0.18
