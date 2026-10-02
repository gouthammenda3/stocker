"""Unit tests for StooqPriceDataProvider's pure CSV-parsing logic.

No network calls are made; Stooq's documented CSV response shape is
exercised via synthetic fixtures only, per the project's testing
guidelines ("no tests should depend on live external APIs").
"""

from datetime import date

from app.clients.price_data_client import NullPriceDataProvider, StooqPriceDataProvider


class TestStooqSymbolMapping:
    def test_symbol_appends_us_suffix(self):
        assert StooqPriceDataProvider._symbol("AAPL") == "aapl.us"


class TestStooqCsvParsing:
    def test_parses_well_formed_csv(self):
        csv_text = "Date,Open,High,Low,Close,Volume\n2024-01-02,10.0,11.0,9.5,10.5,1000\n"
        rows = StooqPriceDataProvider._parse_csv(csv_text)
        assert len(rows) == 1
        assert rows[0]["Close"] == "10.5"

    def test_unknown_symbol_returns_empty(self):
        """Stooq returns a bare 'N/A' body (no header) for unknown
        symbols."""
        assert StooqPriceDataProvider._parse_csv("N/A\n") == []

    def test_empty_body_returns_empty(self):
        assert StooqPriceDataProvider._parse_csv("") == []

    def test_row_to_observation_basic(self):
        row = {"Date": "2024-01-02", "Close": "10.5"}
        observation = StooqPriceDataProvider._row_to_observation(row)
        assert observation.price_date == date(2024, 1, 2)
        assert observation.close_price == 10.5

    def test_row_to_observation_handles_malformed_row(self):
        assert StooqPriceDataProvider._row_to_observation({"Date": "not-a-date", "Close": "x"}) is None
        assert StooqPriceDataProvider._row_to_observation({}) is None


class TestNullPriceDataProvider:
    async def test_current_price_is_none(self):
        provider = NullPriceDataProvider()
        assert await provider.get_current_price("AAPL") is None

    async def test_historical_prices_is_empty(self):
        provider = NullPriceDataProvider()
        result = await provider.get_historical_prices("AAPL", date(2023, 1, 1), date(2023, 12, 31))
        assert result == []
