"""Unit tests for SEC XBRL companyfacts normalization.

Uses small synthetic fixtures shaped like real SEC companyfacts payloads
rather than live network calls, per the project's testing guidelines.
"""

from datetime import date

from app.clients.sec_client import normalize_company_facts, sic_to_sector


def _usd_fact(fy, fp, start, end, val, filed="2024-01-15", form="10-Q"):
    return {"fy": fy, "fp": fp, "start": start, "end": end, "val": val, "filed": filed, "form": form}


def _instant_fact(fy, fp, end, val, filed="2024-01-15", form="10-Q"):
    return {"fy": fy, "fp": fp, "end": end, "val": val, "filed": filed, "form": form}


def _build_company_facts(**concept_facts) -> dict:
    return {"facts": {"us-gaap": {tag: {"units": {"USD": facts}} for tag, facts in concept_facts.items()}}}


class TestNormalizeCompanyFacts:
    def test_direct_quarterly_values(self):
        revenue_facts = [
            _usd_fact(2023, "Q1", "2023-01-01", "2023-03-31", 100.0),
            _usd_fact(2023, "Q2", "2023-04-01", "2023-06-30", 110.0),
            _usd_fact(2023, "Q3", "2023-07-01", "2023-09-30", 120.0),
        ]
        company_facts = _build_company_facts(Revenues=revenue_facts)

        quarters = normalize_company_facts(company_facts)

        assert len(quarters) == 3
        assert quarters[0].fiscal_year == 2023
        assert quarters[0].fiscal_quarter == 1
        assert quarters[0].revenue == 100.0
        assert quarters[0].period_end_date == date(2023, 3, 31)
        assert quarters[2].revenue == 120.0

    def test_q4_is_derived_from_annual_minus_q1_q3(self):
        revenue_facts = [
            _usd_fact(2023, "Q1", "2023-01-01", "2023-03-31", 100.0),
            _usd_fact(2023, "Q2", "2023-04-01", "2023-06-30", 110.0),
            _usd_fact(2023, "Q3", "2023-07-01", "2023-09-30", 120.0),
            _usd_fact(2023, "FY", "2023-01-01", "2023-12-31", 460.0, form="10-K"),
        ]
        company_facts = _build_company_facts(Revenues=revenue_facts)

        quarters = normalize_company_facts(company_facts)

        q4 = next(q for q in quarters if q.fiscal_quarter == 4)
        assert q4.revenue == 130.0  # 460 - (100+110+120)
        assert q4.period_end_date == date(2023, 12, 31)

    def test_restatement_prefers_most_recently_filed(self):
        revenue_facts = [
            _usd_fact(2023, "Q1", "2023-01-01", "2023-03-31", 100.0, filed="2023-04-15"),
            _usd_fact(2023, "Q1", "2023-01-01", "2023-03-31", 105.0, filed="2023-08-01"),  # restated
        ]
        company_facts = _build_company_facts(Revenues=revenue_facts)

        quarters = normalize_company_facts(company_facts)

        assert len(quarters) == 1
        assert quarters[0].revenue == 105.0

    def test_alternate_revenue_tag_is_used_when_primary_absent(self):
        company_facts = {
            "facts": {
                "us-gaap": {
                    "SalesRevenueNet": {
                        "units": {
                            "USD": [_usd_fact(2023, "Q1", "2023-01-01", "2023-03-31", 50.0)]
                        }
                    }
                }
            }
        }
        quarters = normalize_company_facts(company_facts)
        assert quarters[0].revenue == 50.0

    def test_balance_sheet_instant_facts_use_fy_as_q4(self):
        cash_facts = [
            _instant_fact(2023, "Q1", "2023-03-31", 10.0),
            _instant_fact(2023, "FY", "2023-12-31", 40.0, form="10-K"),
        ]
        company_facts = _build_company_facts(
            Revenues=[_usd_fact(2023, "Q1", "2023-01-01", "2023-03-31", 100.0)],
            CashAndCashEquivalentsAtCarryingValue=cash_facts,
        )
        quarters = normalize_company_facts(company_facts)
        q4 = next((q for q in quarters if q.fiscal_quarter == 4), None)
        assert q4 is not None
        assert q4.cash_and_equivalents == 40.0

    def test_total_debt_combines_current_and_noncurrent(self):
        company_facts = _build_company_facts(
            Revenues=[_usd_fact(2023, "Q1", "2023-01-01", "2023-03-31", 100.0)],
            LongTermDebtCurrent=[_instant_fact(2023, "Q1", "2023-03-31", 20.0)],
            LongTermDebtNoncurrent=[_instant_fact(2023, "Q1", "2023-03-31", 80.0)],
        )
        quarters = normalize_company_facts(company_facts)
        assert quarters[0].total_debt == 100.0

    def test_missing_debt_components_result_in_none(self):
        company_facts = _build_company_facts(
            Revenues=[_usd_fact(2023, "Q1", "2023-01-01", "2023-03-31", 100.0)],
        )
        quarters = normalize_company_facts(company_facts)
        assert quarters[0].total_debt is None

    def test_max_quarters_limits_results(self):
        revenue_facts = [
            _usd_fact(2023, fp, f"2023-{m:02d}-01", f"2023-{m+2:02d}-28", 100.0 + i)
            for i, (fp, m) in enumerate(zip(["Q1", "Q2", "Q3"], [1, 4, 7]))
        ]
        revenue_facts += [
            _usd_fact(2022, fp, f"2022-{m:02d}-01", f"2022-{m+2:02d}-28", 50.0 + i)
            for i, (fp, m) in enumerate(zip(["Q1", "Q2", "Q3"], [1, 4, 7]))
        ]
        company_facts = _build_company_facts(Revenues=revenue_facts)
        quarters = normalize_company_facts(company_facts, max_quarters=2)
        assert len(quarters) == 2
        assert quarters[-1].fiscal_year == 2023

    def test_empty_facts_returns_empty_list(self):
        assert normalize_company_facts({"facts": {"us-gaap": {}}}) == []

    def test_non_quarterly_duration_is_ignored(self):
        # A duration spanning ~6 months should not be mistaken for a quarter.
        revenue_facts = [_usd_fact(2023, "Q2", "2023-01-01", "2023-06-30", 999.0)]
        company_facts = _build_company_facts(Revenues=revenue_facts)
        quarters = normalize_company_facts(company_facts)
        assert quarters == []


class TestSicToSector:
    def test_manufacturing(self):
        assert sic_to_sector(3674) == "Manufacturing"

    def test_financial_services(self):
        assert sic_to_sector("6020") == "Financial Services"

    def test_unknown_code(self):
        assert sic_to_sector(50) is None

    def test_none_input(self):
        assert sic_to_sector(None) is None

    def test_non_numeric_input(self):
        assert sic_to_sector("ABC") is None
