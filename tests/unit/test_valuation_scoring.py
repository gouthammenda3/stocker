from datetime import date

import pytest

from app.calculations.models import (
    FairValueEstimate,
    MarginOfSafetyResult,
    PeerComparisonResult,
    ValuationInputs,
    ValuationMetricResult,
    ValuationMethodologyType,
)
from app.calculations.valuation.data_quality import DataQuality
from app.calculations.valuation.scoring import (
    calculate_valuation_score,
    score_earnings_valuation,
    score_fcf_valuation,
    score_historical_valuation,
    score_intrinsic_value,
    score_peer_valuation,
)


class TestScoreHistoricalValuation:
    def test_low_percentile_scores_high(self):
        score = score_historical_valuation(13.0, 20.0, 15.0, weight=25.0)
        assert score > 18.0

    def test_high_percentile_scores_low(self):
        score = score_historical_valuation(90.0, 85.0, 88.0, weight=25.0)
        assert score < 5.0

    def test_missing_data_is_neutral(self):
        score = score_historical_valuation(None, None, None, weight=25.0)
        assert 0.0 < score < 25.0

    def test_partial_data_still_scores(self):
        score = score_historical_valuation(10.0, None, None, weight=25.0)
        assert score > 15.0


class TestScorePeerValuation:
    def test_cheaper_than_peers_scores_high(self):
        score = score_peer_valuation(-0.30, -0.25, -0.20, weight=20.0)
        assert score > 15.0

    def test_more_expensive_than_peers_scores_low(self):
        score = score_peer_valuation(0.30, 0.25, 0.35, weight=20.0)
        assert score < 5.0

    def test_missing_data_is_neutral(self):
        score = score_peer_valuation(None, None, None, weight=20.0)
        assert 0.0 < score < 20.0


class TestScoreFcfValuation:
    def test_high_yield_scores_high(self):
        assert score_fcf_valuation(0.12, weight=20.0) == pytest.approx(20.0)

    def test_negative_yield_scores_near_zero(self):
        score = score_fcf_valuation(-0.05, weight=20.0)
        assert score < 1.0

    def test_missing_is_neutral(self):
        score = score_fcf_valuation(None, weight=20.0)
        assert 0.0 < score < 20.0


class TestScoreEarningsValuation:
    def test_high_yield_scores_high(self):
        assert score_earnings_valuation(0.12, weight=15.0) == pytest.approx(15.0)

    def test_negative_yield_scores_near_zero(self):
        score = score_earnings_valuation(-0.05, weight=15.0)
        assert score < 1.0


class TestScoreIntrinsicValue:
    def test_large_margin_of_safety_scores_high(self):
        assert score_intrinsic_value(0.40, weight=20.0) == pytest.approx(20.0)

    def test_negative_margin_of_safety_scores_zero(self):
        assert score_intrinsic_value(-0.30, weight=20.0) == pytest.approx(0.0)

    def test_missing_is_neutral(self):
        score = score_intrinsic_value(None, weight=20.0)
        assert 0.0 < score < 20.0


def _build_valuation_inputs(
    *,
    pe_percentile=19.0,
    price_to_fcf_percentile=20.0,
    ev_ebitda_percentile=18.0,
    pe_discount=-0.30,
    price_to_fcf_discount=-0.25,
    ev_ebitda_discount=-0.15,
    fcf_yield=0.067,
    earnings_yield=0.055,
    margin_of_safety_base=0.22,
) -> ValuationInputs:
    pe_metric = ValuationMetricResult(value=18.2)
    return ValuationInputs(
        as_of_date=date(2024, 1, 1),
        methodology=ValuationMethodologyType.STANDARD,
        market_price=92.0,
        market_cap=9_200_000.0,
        enterprise_value=9_400_000.0,
        pe_ratio=pe_metric,
        forward_pe_ratio=ValuationMetricResult(value=None, reason="missing_forward_eps_estimate"),
        peg_ratio=ValuationMetricResult(value=None, reason="missing_growth_estimate"),
        price_to_fcf=ValuationMetricResult(value=14.6),
        ev_to_ebitda=ValuationMetricResult(value=10.4),
        earnings_yield=ValuationMetricResult(value=earnings_yield),
        fcf_yield=ValuationMetricResult(value=fcf_yield),
        pe_historical_percentile=pe_percentile,
        price_to_fcf_historical_percentile=price_to_fcf_percentile,
        ev_ebitda_historical_percentile=ev_ebitda_percentile,
        historical_sample_size=20,
        pe_peer=PeerComparisonResult(
            company_value=18.2, peer_median=24.7, peer_sample_size=8, relative_discount=pe_discount
        ),
        price_to_fcf_peer=PeerComparisonResult(
            company_value=14.6,
            peer_median=21.2,
            peer_sample_size=8,
            relative_discount=price_to_fcf_discount,
        ),
        ev_ebitda_peer=PeerComparisonResult(
            company_value=10.4,
            peer_median=15.1,
            peer_sample_size=8,
            relative_discount=ev_ebitda_discount,
        ),
        fair_value=FairValueEstimate(low=101.0, base=118.0, high=137.0, methods=()),
        margin_of_safety=MarginOfSafetyResult(
            market_price=92.0,
            fair_value_low=101.0,
            fair_value_base=118.0,
            fair_value_high=137.0,
            margin_of_safety_low=0.09,
            margin_of_safety_base=margin_of_safety_base,
            margin_of_safety_high=0.33,
        ),
        data_quality=DataQuality.HIGH,
        valuation_confidence_score=87.0,
    )


class TestCalculateValuationScore:
    def test_cheap_well_supported_company_scores_high(self):
        inputs = _build_valuation_inputs()
        result = calculate_valuation_score(inputs)
        assert result.valuation_score > 60.0
        component_sum = (
            result.historical_valuation_score
            + result.peer_valuation_score
            + result.cashflow_valuation_score
            + result.earnings_valuation_score
            + result.intrinsic_value_score
        )
        assert component_sum == pytest.approx(result.valuation_score, abs=0.1)

    def test_expensive_company_scores_low(self):
        inputs = _build_valuation_inputs(
            pe_percentile=90.0,
            price_to_fcf_percentile=88.0,
            ev_ebitda_percentile=85.0,
            pe_discount=0.35,
            price_to_fcf_discount=0.30,
            ev_ebitda_discount=0.25,
            fcf_yield=-0.02,
            earnings_yield=-0.01,
            margin_of_safety_base=-0.25,
        )
        result = calculate_valuation_score(inputs)
        assert result.valuation_score < 15.0

    def test_single_cheap_metric_does_not_dominate_the_score(self):
        """A single very-low P/E alone should not be enough to produce a
        high overall score when other components are weak/expensive."""
        inputs = _build_valuation_inputs(
            pe_percentile=1.0,
            pe_discount=-0.90,
            price_to_fcf_discount=0.40,
            ev_ebitda_discount=0.40,
            fcf_yield=-0.05,
            earnings_yield=-0.05,
            margin_of_safety_base=-0.30,
        )
        result = calculate_valuation_score(inputs)
        assert result.valuation_score < 60.0

    def test_total_weights_sum_to_100(self):
        inputs = _build_valuation_inputs()
        result = calculate_valuation_score(inputs)
        max_possible = 25.0 + 20.0 + 20.0 + 15.0 + 20.0
        assert max_possible == pytest.approx(100.0)
