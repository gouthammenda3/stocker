"""Unit tests for Phase 2 SEC-client additions: depreciation & amortization
normalization and shares-outstanding extraction/point-in-time lookup."""

from datetime import date

from app.clients.sec_client import (
    extract_shares_outstanding_series,
    normalize_company_facts,
    shares_outstanding_as_of,
)


def _usd_fact(fy, fp, start, end, val, filed="2024-01-15", form="10-Q"):
    return {"fy": fy, "fp": fp, "start": start, "end": end, "val": val, "filed": filed, "form": form}


def _instant_fact(fy, fp, end, val, filed="2024-01-15", form="10-Q"):
    return {"fy": fy, "fp": fp, "end": end, "val": val, "filed": filed, "form": form}


class TestDepreciationAndAmortizationNormalization:
    def test_quarterly_da_is_normalized(self):
        company_facts = {
            "facts": {
                "us-gaap": {
                    "DepreciationDepletionAndAmortization": {
                        "units": {
                            "USD": [
                                _usd_fact(2023, "Q1", "2023-01-01", "2023-03-31", 20.0),
                                _usd_fact(2023, "Q2", "2023-04-01", "2023-06-30", 22.0),
                            ]
                        }
                    }
                }
            }
        }
        quarters = normalize_company_facts(company_facts)
        assert len(quarters) == 2
        assert quarters[0].depreciation_and_amortization == 20.0
        assert quarters[1].depreciation_and_amortization == 22.0

    def test_missing_da_tag_leaves_field_none(self):
        company_facts = {
            "facts": {
                "us-gaap": {
                    "Revenues": {
                        "units": {
                            "USD": [_usd_fact(2023, "Q1", "2023-01-01", "2023-03-31", 100.0)]
                        }
                    }
                }
            }
        }
        quarters = normalize_company_facts(company_facts)
        assert quarters[0].depreciation_and_amortization is None


class TestExtractSharesOutstandingSeries:
    def test_extracts_from_dei_namespace(self):
        company_facts = {
            "facts": {
                "dei": {
                    "EntityCommonStockSharesOutstanding": {
                        "units": {
                            "shares": [
                                _instant_fact(2023, "Q1", "2023-04-01", 1_000_000.0, filed="2023-04-15"),
                                _instant_fact(2023, "Q2", "2023-07-01", 1_050_000.0, filed="2023-07-15"),
                            ]
                        }
                    }
                }
            }
        }
        series = extract_shares_outstanding_series(company_facts)
        assert series == [
            (date(2023, 4, 1), 1_000_000.0),
            (date(2023, 7, 1), 1_050_000.0),
        ]

    def test_falls_back_to_us_gaap_when_dei_missing(self):
        company_facts = {
            "facts": {
                "us-gaap": {
                    "CommonStockSharesOutstanding": {
                        "units": {"shares": [_instant_fact(2023, "Q1", "2023-04-01", 500_000.0)]}
                    }
                }
            }
        }
        series = extract_shares_outstanding_series(company_facts)
        assert series == [(date(2023, 4, 1), 500_000.0)]

    def test_restatement_prefers_most_recently_filed(self):
        company_facts = {
            "facts": {
                "dei": {
                    "EntityCommonStockSharesOutstanding": {
                        "units": {
                            "shares": [
                                _instant_fact(2023, "Q1", "2023-04-01", 1_000_000.0, filed="2023-04-15"),
                                _instant_fact(2023, "Q1", "2023-04-01", 1_010_000.0, filed="2023-05-01"),
                            ]
                        }
                    }
                }
            }
        }
        series = extract_shares_outstanding_series(company_facts)
        assert series == [(date(2023, 4, 1), 1_010_000.0)]

    def test_empty_when_no_shares_facts_present(self):
        assert extract_shares_outstanding_series({"facts": {}}) == []


class TestSharesOutstandingAsOf:
    def test_returns_most_recent_observation_on_or_before_as_of(self):
        series = [
            (date(2023, 1, 1), 1_000_000.0),
            (date(2023, 6, 1), 1_050_000.0),
            (date(2024, 1, 1), 1_100_000.0),
        ]
        assert shares_outstanding_as_of(series, date(2023, 12, 1)) == 1_050_000.0

    def test_never_uses_a_future_observation(self):
        """Core no-look-ahead-bias guard: an as_of_date before any
        observation must return None, never a later share count."""
        series = [(date(2024, 1, 1), 1_100_000.0)]
        assert shares_outstanding_as_of(series, date(2023, 1, 1)) is None

    def test_exact_match_on_as_of_date(self):
        series = [(date(2023, 6, 1), 1_050_000.0)]
        assert shares_outstanding_as_of(series, date(2023, 6, 1)) == 1_050_000.0

    def test_empty_series_returns_none(self):
        assert shares_outstanding_as_of([], date(2023, 1, 1)) is None
