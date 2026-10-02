import pytest

from app.calculations.valuation.ev_ebitda import (
    calculate_ebitda,
    calculate_enterprise_value,
    calculate_ev_to_ebitda,
)


class TestCalculateEnterpriseValue:
    def test_basic(self):
        result = calculate_enterprise_value(
            market_cap=1_000.0, total_debt=200.0, cash_and_equivalents=50.0
        )
        assert result.value == pytest.approx(1_150.0)

    def test_treats_missing_debt_and_cash_as_zero(self):
        result = calculate_enterprise_value(
            market_cap=1_000.0, total_debt=None, cash_and_equivalents=None
        )
        assert result.value == pytest.approx(1_000.0)

    def test_negative_enterprise_value_from_large_cash_pile(self):
        result = calculate_enterprise_value(
            market_cap=100.0, total_debt=0.0, cash_and_equivalents=500.0
        )
        assert result.value == pytest.approx(-400.0)

    def test_missing_market_cap(self):
        result = calculate_enterprise_value(
            market_cap=None, total_debt=100.0, cash_and_equivalents=10.0
        )
        assert result.value is None
        assert result.reason == "missing_market_cap"


class TestCalculateEbitda:
    def test_basic(self):
        result = calculate_ebitda(operating_income=100.0, depreciation_and_amortization=20.0)
        assert result.value == pytest.approx(120.0)

    def test_missing_da_does_not_fabricate_an_estimate(self):
        result = calculate_ebitda(operating_income=100.0, depreciation_and_amortization=None)
        assert result.value is None
        assert result.reason == "missing_depreciation_and_amortization"

    def test_missing_operating_income(self):
        result = calculate_ebitda(operating_income=None, depreciation_and_amortization=20.0)
        assert result.value is None
        assert result.reason == "missing_ttm_operating_income"


class TestCalculateEvToEbitda:
    def test_basic(self):
        ev = calculate_enterprise_value(1_000.0, 200.0, 50.0)
        ebitda = calculate_ebitda(100.0, 15.0)
        result = calculate_ev_to_ebitda(ev, ebitda)
        assert result.value == pytest.approx(1_150.0 / 115.0)

    def test_negative_enterprise_value_is_null(self):
        ev = calculate_enterprise_value(market_cap=100.0, total_debt=0.0, cash_and_equivalents=500.0)
        ebitda = calculate_ebitda(50.0, 10.0)
        result = calculate_ev_to_ebitda(ev, ebitda)
        assert result.value is None
        assert result.reason == "non_positive_enterprise_value"

    def test_negative_ebitda_is_null(self):
        ev = calculate_enterprise_value(1_000.0, 200.0, 50.0)
        ebitda = calculate_ebitda(operating_income=-50.0, depreciation_and_amortization=10.0)
        result = calculate_ev_to_ebitda(ev, ebitda)
        assert result.value is None
        assert result.reason == "non_positive_ttm_ebitda"

    def test_missing_ebitda_reason_propagates(self):
        ev = calculate_enterprise_value(1_000.0, 200.0, 50.0)
        ebitda = calculate_ebitda(operating_income=100.0, depreciation_and_amortization=None)
        result = calculate_ev_to_ebitda(ev, ebitda)
        assert result.value is None
        assert result.reason == "missing_depreciation_and_amortization"
