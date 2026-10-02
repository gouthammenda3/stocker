"""Classifies companies into a valuation-methodology type so standard
multiples are not blindly applied where they are known to be unreliable
(spec "Sector-Specific Limitations"): banks, REITs, insurers, and
early-stage/pre-revenue biotech.

Phase 2 fully implements ``STANDARD`` valuation. The other enum values are
descriptive flags persisted for transparency and for later phases to act
on (e.g. by routing to a P/B-based model for banks or P/FFO for REITs) --
no specialized calculation is implemented for them yet.

Classification is driven by the existing ``Company.industry`` / ``sector``
text fields (SEC SIC descriptions) rather than a numeric SIC code, since
Phase 1 already derives and stores those strings.
"""

from __future__ import annotations

from app.calculations.models import ValuationMethodologyType

_BANK_KEYWORDS = ("BANK", "BANCORP", "SAVINGS INSTITUTION", "CREDIT UNION")
_INSURANCE_KEYWORDS = ("INSURANCE",)
_REIT_KEYWORDS = ("REAL ESTATE INVESTMENT TRUST", "REIT")
#: Shared by mature pharma companies and pre-revenue biotech; disambiguated
#: via ``has_sustained_negative_earnings`` below.
_EARLY_STAGE_CANDIDATE_KEYWORDS = (
    "BIOLOGICAL PRODUCTS",
    "PHARMACEUTICAL PREPARATION",
    "BIOTECHNOLOGY",
)


def _matches(text: str | None, keywords: tuple[str, ...]) -> bool:
    if not text:
        return False
    upper = text.upper()
    return any(keyword in upper for keyword in keywords)


def classify_valuation_methodology(
    *,
    industry: str | None,
    sector: str | None,
    has_sustained_negative_earnings: bool = False,
) -> ValuationMethodologyType:
    """Industry (more specific) is checked before sector (fallback).

    ``has_sustained_negative_earnings`` should reflect multiple consecutive
    quarters of negative net income; it is what separates an EARLY_STAGE
    classification from an ordinary profitable pharmaceutical company that
    happens to share the same industry description.
    """
    for text in (industry, sector):
        if _matches(text, _BANK_KEYWORDS):
            return ValuationMethodologyType.BANK
        if _matches(text, _REIT_KEYWORDS):
            return ValuationMethodologyType.REIT
        if _matches(text, _INSURANCE_KEYWORDS):
            return ValuationMethodologyType.INSURANCE

    if has_sustained_negative_earnings and (
        _matches(industry, _EARLY_STAGE_CANDIDATE_KEYWORDS)
        or _matches(sector, _EARLY_STAGE_CANDIDATE_KEYWORDS)
    ):
        return ValuationMethodologyType.EARLY_STAGE

    return ValuationMethodologyType.STANDARD
