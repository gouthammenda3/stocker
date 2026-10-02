import pytest

from app.calculations.models import DataQuality
from app.calculations.valuation.data_quality import (
    assess_data_quality,
    calculate_valuation_confidence,
)


class TestAssessDataQuality:
    def test_no_market_price_is_insufficient(self):
        quality = assess_data_quality(
            has_market_price=False,
            valid_metric_count=5,
            historical_sample_size=20,
            peer_sample_size=10,
            fcf_is_stable=True,
        )
        assert quality == DataQuality.INSUFFICIENT

    def test_no_valid_metrics_is_insufficient(self):
        quality = assess_data_quality(
            has_market_price=True,
            valid_metric_count=0,
            historical_sample_size=20,
            peer_sample_size=10,
            fcf_is_stable=True,
        )
        assert quality == DataQuality.INSUFFICIENT

    def test_full_coverage_is_high(self):
        quality = assess_data_quality(
            has_market_price=True,
            valid_metric_count=5,
            historical_sample_size=20,
            peer_sample_size=10,
            fcf_is_stable=True,
        )
        assert quality == DataQuality.HIGH

    def test_thin_data_is_low(self):
        quality = assess_data_quality(
            has_market_price=True,
            valid_metric_count=1,
            historical_sample_size=2,
            peer_sample_size=0,
            fcf_is_stable=False,
        )
        assert quality == DataQuality.LOW

    def test_partial_coverage_is_medium(self):
        quality = assess_data_quality(
            has_market_price=True,
            valid_metric_count=3,
            historical_sample_size=20,
            peer_sample_size=0,
            fcf_is_stable=False,
        )
        assert quality == DataQuality.MEDIUM


class TestCalculateValuationConfidence:
    def test_high_quality_yields_high_confidence(self):
        confidence = calculate_valuation_confidence(
            DataQuality.HIGH,
            valid_metric_count=7,
            historical_sample_size=40,
            peer_sample_size=10,
        )
        assert confidence > 85.0

    def test_insufficient_quality_yields_low_confidence(self):
        confidence = calculate_valuation_confidence(
            DataQuality.INSUFFICIENT,
            valid_metric_count=0,
            historical_sample_size=0,
            peer_sample_size=0,
        )
        assert confidence < 20.0

    def test_confidence_capped_at_100(self):
        confidence = calculate_valuation_confidence(
            DataQuality.HIGH,
            valid_metric_count=100,
            historical_sample_size=1000,
            peer_sample_size=1000,
        )
        assert confidence <= 100.0
