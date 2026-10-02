"""SEC EDGAR client: NYSE/Nasdaq ticker universe, XBRL company facts, and
filing history.

All methods normalize SEC's raw JSON into the application's DTOs
(``QuarterlyFinancials``, ``NormalizedCompany``, ``FilingMetadata``) so no
raw vendor JSON propagates past this module.

SEC access guidance (https://www.sec.gov/os/webmaster-faq#developers):
- Always send a descriptive ``User-Agent`` identifying the requester.
- Keep request rates modest; this client applies a configurable rate
  limiter and concurrency cap (see ``app.clients.http_utils``) on top of
  SEC's documented guidance.

XBRL quarterly-figure normalization
------------------------------------
SEC's companyfacts payload reports each US-GAAP concept as a list of facts
with ``fy`` (fiscal year), ``fp`` (fiscal period: Q1/Q2/Q3/Q4/FY), ``start``/
``end`` dates (duration facts, e.g. income statement / cash flow) or just
``end`` (instant facts, e.g. balance sheet), ``val``, ``form`` and ``filed``.

- Duration facts with ``fp`` in {Q1, Q2, Q3} and a ~3-month span are used
  directly as that quarter's value.
- SEC rarely reports a standalone Q4 duration fact (10-Ks report full-year
  totals). When missing, Q4 is **derived** as ``FY - (Q1 + Q2 + Q3)``, the
  standard approximation used throughout the industry. Derived figures are
  tagged with ``form="DERIVED"`` internally for traceability (not currently
  surfaced further, but kept for future auditability).
- Instant facts (balance sheet) are keyed the same way, treating the
  fiscal-year-end instant value as equivalent to the Q4 instant value
  (a fiscal year's Q4 balance sheet *is* the fiscal-year-end balance sheet).
- Restated figures: when multiple facts exist for the same period, the most
  recently *filed* value wins.
- Multiple concept tags are tried in priority order per metric (e.g.
  revenue may be tagged ``Revenues`` or
  ``RevenueFromContractWithCustomerExcludingAssessedTax`` depending on the
  filer); the first tag with any data is used in full (tags are not mixed
  within a single metric, to avoid combining differently-defined concepts).
"""

from __future__ import annotations

from datetime import date
from typing import Any

import httpx

from app.calculations.models import QuarterlyFinancials
from app.clients.base import FilingMetadata, NormalizedCompany, NormalizedCompanyProfile
from app.clients.http_utils import RateLimiter, retryable_request
from app.core.config import Settings, get_settings
from app.core.logging import get_logger

logger = get_logger(__name__)

# --- US-GAAP concept tag priority lists (first tag with data wins) ---------
_REVENUE_TAGS = [
    "Revenues",
    "RevenueFromContractWithCustomerExcludingAssessedTax",
    "RevenueFromContractWithCustomerIncludingAssessedTax",
    "SalesRevenueNet",
    "SalesRevenueGoodsNet",
]
_GROSS_PROFIT_TAGS = ["GrossProfit"]
_OPERATING_INCOME_TAGS = ["OperatingIncomeLoss"]
_NET_INCOME_TAGS = ["NetIncomeLoss", "ProfitLoss"]
_EPS_DILUTED_TAGS = ["EarningsPerShareDiluted"]
_OCF_TAGS = [
    "NetCashProvidedByUsedInOperatingActivities",
    "NetCashProvidedByUsedInOperatingActivitiesContinuingOperations",
]
_CAPEX_TAGS = [
    "PaymentsToAcquirePropertyPlantAndEquipment",
    "PaymentsForCapitalImprovements",
    "PaymentsToAcquireProductiveAssets",
]
_CASH_TAGS = [
    "CashAndCashEquivalentsAtCarryingValue",
    "CashAndCashEquivalentsAtCarryingValueIncludingDiscontinuedOperations",
]
_ASSETS_TAGS = ["Assets"]
_EQUITY_TAGS = [
    "StockholdersEquity",
    "StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest",
]
_DEBT_CURRENT_TAGS = ["LongTermDebtCurrent", "DebtCurrent"]
_DEBT_NONCURRENT_TAGS = ["LongTermDebtNoncurrent"]
_DEPRECIATION_AMORTIZATION_TAGS = [
    "DepreciationDepletionAndAmortization",
    "DepreciationAmortizationAndAccretionNet",
    "DepreciationAndAmortization",
    "Depreciation",
]
#: dei namespace (cover-page fact, one value per filing) is preferred since
#: it is the figure a filer directly attests to; the us-gaap tag is a
#: fallback some filers use instead.
_SHARES_OUTSTANDING_DEI_TAGS = ["EntityCommonStockSharesOutstanding"]
_SHARES_OUTSTANDING_GAAP_FALLBACK_TAGS = ["CommonStockSharesOutstanding"]

_FP_TO_QUARTER = {"Q1": 1, "Q2": 2, "Q3": 3, "Q4": 4}
_FP_TO_QUARTER_WITH_FY = {"Q1": 1, "Q2": 2, "Q3": 3, "Q4": 4, "FY": 4}

#: Coarse SIC (Standard Industrial Classification) code range -> sector
#: bucket mapping, used to derive a `sector` label from the SIC code SEC
#: already reports per company (via the submissions endpoint). This is a
#: documented approximation, not an official GICS/ICB classification;
#: industry remains the more precise `sicDescription` text from SEC.
_SIC_SECTOR_RANGES: list[tuple[int, int, str]] = [
    (100, 999, "Agriculture"),
    (1000, 1499, "Mining & Energy"),
    (1500, 1799, "Construction"),
    (2000, 3999, "Manufacturing"),
    (4000, 4799, "Transportation"),
    (4800, 4899, "Communications"),
    (4900, 4999, "Utilities"),
    (5000, 5199, "Wholesale Trade"),
    (5200, 5999, "Retail Trade"),
    (6000, 6799, "Financial Services"),
    (7000, 8999, "Services"),
    (9100, 9999, "Public Administration"),
]


def sic_to_sector(sic: str | int | None) -> str | None:
    """Map a SIC code to a coarse sector bucket; see ``_SIC_SECTOR_RANGES``."""
    if sic is None:
        return None
    try:
        code = int(sic)
    except (TypeError, ValueError):
        return None
    for low, high, sector in _SIC_SECTOR_RANGES:
        if low <= code <= high:
            return sector
    return None


def _facts_for_tags(
    company_facts: dict[str, Any],
    tags: list[str],
    *,
    taxonomy: str = "us-gaap",
    unit: str = "USD",
) -> list[dict[str, Any]]:
    namespace = company_facts.get("facts", {}).get(taxonomy, {})
    for tag in tags:
        node = namespace.get(tag)
        if node and node.get("units", {}).get(unit):
            return node["units"][unit]
    return []


def _quarterly_duration_facts(raw_facts: list[dict[str, Any]]) -> dict[tuple[int, int], dict]:
    """(fiscal_year, fiscal_quarter) -> best duration fact for Q1-Q3."""
    result: dict[tuple[int, int], dict] = {}
    for f in raw_facts:
        fp, fy, start, end = f.get("fp"), f.get("fy"), f.get("start"), f.get("end")
        if fp not in ("Q1", "Q2", "Q3") or fy is None or not start or not end:
            continue
        days = (date.fromisoformat(end) - date.fromisoformat(start)).days
        if not (70 <= days <= 100):
            continue
        key = (fy, _FP_TO_QUARTER[fp])
        existing = result.get(key)
        if existing is None or (f.get("filed") or "") >= (existing.get("filed") or ""):
            result[key] = f
    return result


def _annual_duration_facts(raw_facts: list[dict[str, Any]]) -> dict[int, dict]:
    """fiscal_year -> best full-year duration fact."""
    result: dict[int, dict] = {}
    for f in raw_facts:
        fp, fy, start, end = f.get("fp"), f.get("fy"), f.get("start"), f.get("end")
        if fp != "FY" or fy is None or not start or not end:
            continue
        if (date.fromisoformat(end) - date.fromisoformat(start)).days < 300:
            continue
        existing = result.get(fy)
        if existing is None or (f.get("filed") or "") >= (existing.get("filed") or ""):
            result[fy] = f
    return result


def _fill_derived_q4(
    quarterly: dict[tuple[int, int], dict], annual: dict[int, dict]
) -> dict[tuple[int, int], dict]:
    """Derive Q4 = FY - (Q1+Q2+Q3) where Q4 is missing but the other three
    quarters and the annual total are all available. Returns a new dict
    (does not mutate the input) with derived entries merged in."""
    merged = dict(quarterly)
    for fy, annual_fact in annual.items():
        if (fy, 4) in merged:
            continue
        q_facts = [merged.get((fy, q)) for q in (1, 2, 3)]
        if any(f is None for f in q_facts):
            continue
        derived_val = annual_fact["val"] - sum(f["val"] for f in q_facts)  # type: ignore[index]
        merged[(fy, 4)] = {
            "val": derived_val,
            "end": annual_fact["end"],
            "form": "DERIVED",
            "filed": annual_fact.get("filed"),
            "fy": fy,
            "fp": "Q4",
        }
    return merged


def _instant_facts_by_period(raw_facts: list[dict[str, Any]]) -> dict[tuple[int, int], dict]:
    """(fiscal_year, fiscal_quarter) -> best instant (balance sheet) fact.
    Full-year-end ("FY") instant facts are treated as Q4 since a fiscal
    year's balance sheet date equals its Q4 end date."""
    result: dict[tuple[int, int], dict] = {}
    for f in raw_facts:
        fp, fy, end = f.get("fp"), f.get("fy"), f.get("end")
        if fp not in _FP_TO_QUARTER_WITH_FY or fy is None or not end:
            continue
        key = (fy, _FP_TO_QUARTER_WITH_FY[fp])
        existing = result.get(key)
        if existing is None or (f.get("filed") or "") >= (existing.get("filed") or ""):
            result[key] = f
    return result


def _val(facts_by_period: dict[tuple[int, int], dict], key: tuple[int, int]) -> float | None:
    fact = facts_by_period.get(key)
    return float(fact["val"]) if fact is not None else None


def normalize_company_facts(
    company_facts: dict[str, Any], *, max_quarters: int = 12
) -> list[QuarterlyFinancials]:
    """Convert a raw SEC companyfacts JSON payload into an ascending
    (oldest -> newest) list of ``QuarterlyFinancials``, limited to the most
    recent ``max_quarters`` periods for which *any* data was found."""

    revenue = _fill_derived_q4(
        _quarterly_duration_facts(_facts_for_tags(company_facts, _REVENUE_TAGS)),
        _annual_duration_facts(_facts_for_tags(company_facts, _REVENUE_TAGS)),
    )
    gross_profit = _fill_derived_q4(
        _quarterly_duration_facts(_facts_for_tags(company_facts, _GROSS_PROFIT_TAGS)),
        _annual_duration_facts(_facts_for_tags(company_facts, _GROSS_PROFIT_TAGS)),
    )
    operating_income = _fill_derived_q4(
        _quarterly_duration_facts(_facts_for_tags(company_facts, _OPERATING_INCOME_TAGS)),
        _annual_duration_facts(_facts_for_tags(company_facts, _OPERATING_INCOME_TAGS)),
    )
    net_income = _fill_derived_q4(
        _quarterly_duration_facts(_facts_for_tags(company_facts, _NET_INCOME_TAGS)),
        _annual_duration_facts(_facts_for_tags(company_facts, _NET_INCOME_TAGS)),
    )
    eps_diluted = _fill_derived_q4(
        _quarterly_duration_facts(_facts_for_tags(company_facts, _EPS_DILUTED_TAGS)),
        _annual_duration_facts(_facts_for_tags(company_facts, _EPS_DILUTED_TAGS)),
    )
    ocf = _fill_derived_q4(
        _quarterly_duration_facts(_facts_for_tags(company_facts, _OCF_TAGS)),
        _annual_duration_facts(_facts_for_tags(company_facts, _OCF_TAGS)),
    )
    capex = _fill_derived_q4(
        _quarterly_duration_facts(_facts_for_tags(company_facts, _CAPEX_TAGS)),
        _annual_duration_facts(_facts_for_tags(company_facts, _CAPEX_TAGS)),
    )
    depreciation_amortization = _fill_derived_q4(
        _quarterly_duration_facts(_facts_for_tags(company_facts, _DEPRECIATION_AMORTIZATION_TAGS)),
        _annual_duration_facts(_facts_for_tags(company_facts, _DEPRECIATION_AMORTIZATION_TAGS)),
    )

    cash = _instant_facts_by_period(_facts_for_tags(company_facts, _CASH_TAGS))
    assets = _instant_facts_by_period(_facts_for_tags(company_facts, _ASSETS_TAGS))
    equity = _instant_facts_by_period(_facts_for_tags(company_facts, _EQUITY_TAGS))
    debt_current = _instant_facts_by_period(_facts_for_tags(company_facts, _DEBT_CURRENT_TAGS))
    debt_noncurrent = _instant_facts_by_period(_facts_for_tags(company_facts, _DEBT_NONCURRENT_TAGS))

    all_periods = set(revenue) | set(gross_profit) | set(operating_income) | set(net_income)
    all_periods |= set(eps_diluted) | set(ocf) | set(capex) | set(cash) | set(assets) | set(equity)
    all_periods |= set(debt_current) | set(debt_noncurrent) | set(depreciation_amortization)

    quarters: list[QuarterlyFinancials] = []
    for key in sorted(all_periods):
        fy, fq = key
        source_fact = (
            revenue.get(key)
            or operating_income.get(key)
            or net_income.get(key)
            or cash.get(key)
            or assets.get(key)
            or depreciation_amortization.get(key)
        )
        if source_fact is None:
            continue  # pragma: no cover - defensive, unreachable given all_periods construction
        period_end = date.fromisoformat(source_fact["end"])
        filed_raw = source_fact.get("filed")
        filing_date = date.fromisoformat(filed_raw) if filed_raw else None

        debt_c = _val(debt_current, key)
        debt_nc = _val(debt_noncurrent, key)
        total_debt = None
        if debt_c is not None or debt_nc is not None:
            total_debt = (debt_c or 0.0) + (debt_nc or 0.0)

        quarters.append(
            QuarterlyFinancials(
                fiscal_year=fy,
                fiscal_quarter=fq,
                period_end_date=period_end,
                filing_date=filing_date,
                revenue=_val(revenue, key),
                gross_profit=_val(gross_profit, key),
                operating_income=_val(operating_income, key),
                net_income=_val(net_income, key),
                eps_diluted=_val(eps_diluted, key),
                operating_cash_flow=_val(ocf, key),
                capital_expenditures=_val(capex, key),
                free_cash_flow=None,  # computed later by app.calculations.cashflow
                cash_and_equivalents=_val(cash, key),
                total_assets=_val(assets, key),
                total_debt=total_debt,
                shareholders_equity=_val(equity, key),
                depreciation_and_amortization=_val(depreciation_amortization, key),
            )
        )

    if max_quarters:
        quarters = quarters[-max_quarters:]
    return quarters


def extract_shares_outstanding_series(company_facts: dict[str, Any]) -> list[tuple[date, float]]:
    """Extract an ascending (as_of_date, shares_outstanding) series from a
    companyfacts payload's ``dei:EntityCommonStockSharesOutstanding`` cover
    page fact (falling back to the less common
    ``us-gaap:CommonStockSharesOutstanding`` instant fact).

    Each filing typically reports this value once as of its cover-page
    date, so the resulting series is naturally point-in-time correct and
    safe to use for ``as_of_date`` backtesting via ``shares_outstanding_as_of``.
    """
    facts = _facts_for_tags(
        company_facts, _SHARES_OUTSTANDING_DEI_TAGS, taxonomy="dei", unit="shares"
    )
    if not facts:
        facts = _facts_for_tags(
            company_facts, _SHARES_OUTSTANDING_GAAP_FALLBACK_TAGS, taxonomy="us-gaap", unit="shares"
        )

    by_end_date: dict[str, dict[str, Any]] = {}
    for f in facts:
        end = f.get("end")
        if not end:
            continue
        existing = by_end_date.get(end)
        if existing is None or (f.get("filed") or "") >= (existing.get("filed") or ""):
            by_end_date[end] = f

    return [
        (date.fromisoformat(end), float(f["val"]))
        for end, f in sorted(by_end_date.items())
    ]


def shares_outstanding_as_of(series: list[tuple[date, float]], as_of: date) -> float | None:
    """Return the most recent shares-outstanding observation known on or
    before ``as_of`` -- the point-in-time-correct figure for backtesting,
    never a later (look-ahead-biased) share count."""
    candidates = [shares for observed_date, shares in series if observed_date <= as_of]
    return candidates[-1] if candidates else None


class SECClient:
    """Thin async client for SEC EDGAR's public JSON data APIs."""

    def __init__(self, settings: Settings | None = None) -> None:
        self._settings = settings or get_settings()
        self._headers = {
            "User-Agent": self._settings.sec_user_agent,
            "Accept-Encoding": "gzip, deflate",
        }
        self._client = httpx.AsyncClient(headers=self._headers, timeout=30.0)
        self._rate_limiter = RateLimiter(self._settings.api_request_rate_per_second)

    async def __aenter__(self) -> "SECClient":
        return self

    async def __aexit__(self, *exc_info: object) -> None:
        await self.close()

    async def close(self) -> None:
        await self._client.aclose()

    async def _get_json(self, url: str) -> dict[str, Any]:
        @retryable_request(self._settings.api_request_max_retries)
        async def _do_request() -> dict[str, Any]:
            await self._rate_limiter.acquire()
            response = await self._client.get(url)
            response.raise_for_status()
            return response.json()

        return await _do_request()

    async def get_company_tickers_exchange(self) -> list[NormalizedCompany]:
        """Fetch SEC's ticker/exchange mapping file.

        Source: https://www.sec.gov/files/company_tickers_exchange.json
        Returns every listed security with its reported exchange; exchange
        and security-type filtering (ETFs, warrants, preferred, etc.) is
        intentionally left to ``market_universe_service`` where the rules
        are documented and testable in isolation from this client.
        """
        url = f"{self._settings.sec_www_base_url}/files/company_tickers_exchange.json"
        payload = await self._get_json(url)
        fields = payload.get("fields", [])
        rows = payload.get("data", [])
        idx = {name: i for i, name in enumerate(fields)}

        companies: list[NormalizedCompany] = []
        for row in rows:
            cik = row[idx["cik"]] if "cik" in idx else None
            name = row[idx["name"]] if "name" in idx else ""
            ticker = row[idx["ticker"]] if "ticker" in idx else ""
            exchange = row[idx["exchange"]] if "exchange" in idx else ""
            if not ticker:
                continue
            companies.append(
                NormalizedCompany(
                    ticker=ticker,
                    company_name=name,
                    exchange=(exchange or "").upper(),
                    cik=str(cik).zfill(10) if cik is not None else None,
                )
            )
        return companies

    async def get_company_facts(self, cik: str) -> dict[str, Any]:
        """Fetch raw companyfacts JSON for a 10-digit zero-padded CIK."""
        url = f"{self._settings.sec_base_url}/api/xbrl/companyfacts/CIK{cik.zfill(10)}.json"
        return await self._get_json(url)

    async def get_company_profile(self, cik: str) -> NormalizedCompanyProfile:
        """Derive a sector/industry profile from the submissions endpoint's
        SIC code and description (no paid market-data vendor required).
        """
        url = f"{self._settings.sec_base_url}/submissions/CIK{cik.zfill(10)}.json"
        payload = await self._get_json(url)
        sic = payload.get("sic")
        return NormalizedCompanyProfile(
            ticker=(payload.get("tickers") or [""])[0],
            sector=sic_to_sector(sic),
            industry=payload.get("sicDescription"),
        )

    async def get_normalized_quarterly_financials(
        self, cik: str, max_quarters: int = 12
    ) -> list[QuarterlyFinancials]:
        """Fetch and normalize a company's quarterly financial history."""
        raw = await self.get_company_facts(cik)
        return normalize_company_facts(raw, max_quarters=max_quarters)

    async def get_shares_outstanding_series(self, cik: str) -> list[tuple[date, float]]:
        """Fetch and normalize a company's historical shares-outstanding
        series (one observation per filing cover page), used to compute a
        point-in-time-correct market cap for a given price date.
        """
        raw = await self.get_company_facts(cik)
        return extract_shares_outstanding_series(raw)

    async def get_recent_filings(self, cik: str) -> list[FilingMetadata]:
        """Fetch recent filing metadata from the submissions endpoint.

        Source: https://data.sec.gov/submissions/CIK##########.json
        """
        url = f"{self._settings.sec_base_url}/submissions/CIK{cik.zfill(10)}.json"
        payload = await self._get_json(url)
        recent = payload.get("filings", {}).get("recent", {})
        forms = recent.get("form", [])
        filing_dates = recent.get("filingDate", [])
        accession_numbers = recent.get("accessionNumber", [])
        report_dates = recent.get("reportDate", [])
        primary_docs = recent.get("primaryDocument", [])

        filings: list[FilingMetadata] = []
        for i in range(len(forms)):
            filing_date_raw = filing_dates[i] if i < len(filing_dates) else None
            report_date_raw = report_dates[i] if i < len(report_dates) else None
            filings.append(
                FilingMetadata(
                    form=forms[i],
                    filing_date=date.fromisoformat(filing_date_raw) if filing_date_raw else None,
                    accession_number=accession_numbers[i] if i < len(accession_numbers) else "",
                    period_of_report=date.fromisoformat(report_date_raw) if report_date_raw else None,
                    primary_document=primary_docs[i] if i < len(primary_docs) else None,
                )
            )
        return filings
