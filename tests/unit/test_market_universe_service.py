from app.clients.base import NormalizedCompany
from app.services.market_universe_service import (
    ExclusionReason,
    classify_exclusion,
    filter_common_stock_universe,
)


def _co(ticker: str, name: str = "Example Corp", exchange: str = "NYSE") -> NormalizedCompany:
    return NormalizedCompany(ticker=ticker, company_name=name, exchange=exchange)


class TestClassifyExclusion:
    def test_plain_common_stock_is_included(self):
        assert classify_exclusion(_co("XOM", "Exxon Mobil Corporation")) is None

    def test_warrant_suffix_excluded(self):
        assert classify_exclusion(_co("ABC.WS")) == ExclusionReason.WARRANT
        assert classify_exclusion(_co("ABC-WT")) == ExclusionReason.WARRANT

    def test_rights_suffix_excluded(self):
        assert classify_exclusion(_co("ABC.R")) == ExclusionReason.RIGHTS

    def test_preferred_suffix_excluded(self):
        assert classify_exclusion(_co("ABC.PRA")) == ExclusionReason.PREFERRED
        assert classify_exclusion(_co("ABC-PR")) == ExclusionReason.PREFERRED

    def test_unit_suffix_excluded(self):
        assert classify_exclusion(_co("ABC.U")) == ExclusionReason.UNIT

    def test_etf_name_excluded(self):
        assert classify_exclusion(_co("SPY", "SPDR S&P 500 ETF Trust")) == ExclusionReason.FUND_OR_ETF

    def test_closed_end_fund_name_excluded(self):
        assert classify_exclusion(_co("ABC", "Example Income Fund")) == ExclusionReason.FUND_OR_ETF

    def test_reit_with_trust_in_name_is_not_excluded(self):
        # "Trust" alone must not trigger fund exclusion (many legitimate
        # REITs use "Trust" in their legal name).
        assert classify_exclusion(_co("O", "Realty Income Trust Corporation")) is None

    def test_test_symbol_excluded(self):
        assert classify_exclusion(_co("ZVZZT", "Test Company")) == ExclusionReason.TEST_SYMBOL

    def test_missing_ticker_excluded(self):
        assert classify_exclusion(_co("", "No Ticker Co")) == ExclusionReason.MISSING_TICKER_OR_NAME

    def test_missing_name_excluded(self):
        assert classify_exclusion(_co("ABC", "")) == ExclusionReason.MISSING_TICKER_OR_NAME


class TestFilterCommonStockUniverse:
    def test_wrong_exchange_excluded(self):
        companies = [_co("MSFT", exchange="NASDAQ")]
        result = filter_common_stock_universe(companies)
        assert result.included == []
        assert result.excluded[0][1] == ExclusionReason.WRONG_EXCHANGE

    def test_mixed_universe_split_correctly(self):
        companies = [
            _co("XOM", "Exxon Mobil Corporation"),
            _co("ABC.WS", "Example Corp Warrants"),
            _co("SPY", "SPDR S&P 500 ETF Trust"),
            _co("MSFT", "Microsoft Corp", exchange="NASDAQ"),
        ]
        result = filter_common_stock_universe(companies)
        assert [c.ticker for c in result.included] == ["XOM"]
        assert len(result.excluded) == 3

    def test_exclusion_counts_breakdown(self):
        companies = [
            _co("ABC.WS", "Warrant Co"),
            _co("DEF.WS", "Another Warrant Co"),
            _co("GHI.R", "Rights Co"),
        ]
        result = filter_common_stock_universe(companies)
        counts = result.exclusion_counts()
        assert counts["WARRANT"] == 2
        assert counts["RIGHTS"] == 1
