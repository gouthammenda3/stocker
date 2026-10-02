import pytest

from app.calculations.models import ValuationMethodologyType
from app.calculations.valuation.methodology import classify_valuation_methodology


class TestClassifyValuationMethodology:
    def test_bank(self):
        result = classify_valuation_methodology(industry="STATE COMMERCIAL BANKS", sector="Financials")
        assert result == ValuationMethodologyType.BANK

    def test_reit(self):
        result = classify_valuation_methodology(
            industry="REAL ESTATE INVESTMENT TRUSTS", sector="Real Estate"
        )
        assert result == ValuationMethodologyType.REIT

    def test_insurance(self):
        result = classify_valuation_methodology(industry="LIFE INSURANCE", sector="Financials")
        assert result == ValuationMethodologyType.INSURANCE

    def test_mature_pharma_is_standard_without_sustained_losses(self):
        result = classify_valuation_methodology(
            industry="PHARMACEUTICAL PREPARATIONS",
            sector="Health Care",
            has_sustained_negative_earnings=False,
        )
        assert result == ValuationMethodologyType.STANDARD

    def test_early_stage_biotech_with_sustained_losses(self):
        result = classify_valuation_methodology(
            industry="BIOLOGICAL PRODUCTS",
            sector="Health Care",
            has_sustained_negative_earnings=True,
        )
        assert result == ValuationMethodologyType.EARLY_STAGE

    def test_default_standard(self):
        result = classify_valuation_methodology(industry="INDUSTRIAL MACHINERY", sector="Industrials")
        assert result == ValuationMethodologyType.STANDARD

    def test_missing_industry_falls_back_to_sector(self):
        result = classify_valuation_methodology(industry=None, sector="National Commercial Banks")
        assert result == ValuationMethodologyType.BANK

    def test_missing_both_is_standard(self):
        result = classify_valuation_methodology(industry=None, sector=None)
        assert result == ValuationMethodologyType.STANDARD
