import pytest

from app.calculations.leverage import calculate_leverage, debt_to_assets, debt_to_equity


class TestDebtToEquity:
    def test_basic(self):
        assert debt_to_equity(50.0, 100.0) == pytest.approx(0.5)

    def test_negative_equity_returns_none(self):
        assert debt_to_equity(50.0, -10.0) is None

    def test_zero_equity_returns_none(self):
        assert debt_to_equity(50.0, 0.0) is None

    def test_missing_inputs(self):
        assert debt_to_equity(None, 100.0) is None
        assert debt_to_equity(50.0, None) is None


class TestDebtToAssets:
    def test_basic(self):
        assert debt_to_assets(50.0, 200.0) == pytest.approx(0.25)

    def test_zero_assets_returns_none(self):
        assert debt_to_assets(50.0, 0.0) is None


class TestCalculateLeverage:
    def test_flags_negative_equity(self):
        result = calculate_leverage(total_debt=50.0, shareholders_equity=-20.0, total_assets=100.0)
        assert result.negative_equity is True
        assert result.debt_to_equity is None

    def test_healthy_company(self):
        result = calculate_leverage(total_debt=50.0, shareholders_equity=150.0, total_assets=300.0)
        assert result.negative_equity is False
        assert result.debt_to_equity == pytest.approx(50.0 / 150.0)
        assert result.debt_to_assets == pytest.approx(50.0 / 300.0)
