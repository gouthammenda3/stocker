# Stocker — Phase 1: NYSE Fundamental Data & Screening Platform

Stocker is the foundation of a long-term stock-analysis product. **Phase 1
builds only the deterministic data and fundamental-screening backend** — no
LLMs, no LangGraph, no news analysis, no price prediction, and no buy/sell
recommendations. Those capabilities belong to later phases.

## 1. Purpose

Phase 1 answers one question, objectively and reproducibly:

> *"Which NYSE-listed common-stock companies show persistent, multi-quarter
> fundamental strength — in revenue growth, margins, free cash flow, EPS
> growth, returns on capital, leverage, and balance-sheet health — and why?"*

Every score the system produces is a deterministic function of stored,
auditable financial data. No step in the pipeline uses an LLM or any
non-reproducible heuristic.

## 2. Architecture

```
app/
    main.py                 FastAPI app wiring (routes + lifespan only)
    api/routes/              HTTP layer — thin, no business logic
    core/                    Settings (env-driven) + structured logging
    db/                      SQLAlchemy Base, async session factory, ORM models
    schemas/                 Pydantic request/response models
    services/                Business-logic orchestration (DB + clients + calculations)
    clients/                 External data provider adapters (SEC EDGAR, market data)
    repositories/             DB access patterns, isolated from services
    calculations/            Pure, deterministic financial math — zero DB/HTTP/FastAPI deps
    jobs/                    Runnable CLI entrypoints (sync/score jobs)
tests/
    unit/                    Calculation + normalization tests, no network/DB
    integration/             Real (SQLite) persistence + real FastAPI routing, mocked providers
alembic/                     Schema migrations (source of truth for the DB schema)
```

**Separation of concerns is enforced directionally:**

- `api` depends on `schemas`, `repositories`, `services` — never on `clients` directly.
- `services` orchestrate `clients` + `repositories` + `calculations`.
- `calculations` has **no imports** from `db`, `clients`, `api`, or FastAPI —
  it is pure Python + NumPy, fully unit-testable in isolation.
- `clients` normalize all vendor-specific JSON into dataclasses
  (`app/clients/base.py`, `app/calculations/models.py`) before anything else
  in the app sees it. No raw vendor JSON propagates beyond the client layer.

### Data flow

```
SEC EDGAR (company_tickers_exchange.json, companyfacts, submissions)
        │
        ▼
app/clients/sec_client.py  ──normalize──▶  QuarterlyFinancials / NormalizedCompany
        │
        ▼
app/services/*_service.py  (fault-tolerant, per-company, concurrency-bounded)
        │
        ▼
app/repositories/*.py  ──▶  PostgreSQL (companies, financial_quarters, fundamental_scores)
        │
        ▼
app/calculations/*.py  (trend detection, growth, margins, FCF, EPS, ROIC, leverage, scoring)
        │
        ▼
app/api/routes/*.py  ──▶  FastAPI JSON responses (ranked, explainable)
```

## 3. Database Schema

### `companies`
| column | notes |
|---|---|
| id, ticker (unique, indexed), company_name, exchange, sector, industry, cik | |
| active | soft-delete flag; delisted/excluded companies are deactivated, never deleted |
| created_at, updated_at | |

### `financial_quarters`
| column | notes |
|---|---|
| id, company_id (FK), fiscal_year, fiscal_quarter | unique together (`uq_company_fiscal_period`) |
| period_end_date, filing_date | **both preserved** — required for future backtesting so the system knows when data actually became public |
| revenue, gross_profit, operating_income, net_income, eps_diluted | `NUMERIC(20,4)` / `NUMERIC(12,4)`, never `float` |
| operating_cash_flow, capital_expenditures, free_cash_flow | FCF persisted alongside the raw inputs it was derived from |
| cash_and_equivalents, total_assets, total_debt, shareholders_equity | |

Restating a quarter updates that single row in place; no other quarter is
ever touched or deleted (history preservation requirement).

### `fundamental_scores`
| column | notes |
|---|---|
| id, company_id (FK), calculation_date | **never updated** — every run inserts a new row, preserving score history |
| revenue_score, margin_score, free_cash_flow_score, eps_score, roic_score, debt_score, cash_score | component scores (sum = `fundamental_score`) |
| fundamental_score | 0–100 |
| revenue_growth_yoy, operating_margin, operating_margin_change, fcf_growth_yoy, eps_growth_yoy, roic, debt_to_equity | the underlying metrics, stored so every score is auditable without recomputation |

See `alembic/versions/0001_initial.py` for the authoritative DDL.

## 4. Installation

Requires Python 3.12+ (developed/tested on 3.13).

```powershell
cd stocker
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
copy .env.example .env
```

Edit `.env` — at minimum set `SEC_USER_AGENT` to a real contact identifier
per [SEC's developer guidance](https://www.sec.gov/os/webmaster-faq#developers)
(SEC will block generic/missing User-Agents).

## 5. Environment Variables

| Variable | Purpose | Default |
|---|---|---|
| `DATABASE_URL` | Async SQLAlchemy URL (`postgresql+asyncpg://...`) | `postgresql+asyncpg://stocker:stocker@localhost:5432/stocker` |
| `SEC_USER_AGENT` | Required by SEC EDGAR for all requests | placeholder — **must be changed** |
| `MARKET_DATA_API_KEY` / `MARKET_DATA_BASE_URL` | Optional paid market-data vendor (Phase 1 default: unused, `NullMarketDataProvider`) | empty |
| `LOG_LEVEL` | Python logging level | `INFO` |
| `API_REQUEST_CONCURRENCY` | Max concurrent outbound provider requests | `5` |
| `API_REQUEST_RATE_PER_SECOND` | Token-bucket rate ceiling | `8` |
| `API_REQUEST_MAX_RETRIES` | Retry attempts (exponential backoff) on timeouts/429/5xx | `4` |
| `MIN_QUARTERS_TO_SYNC` | Quarters of history to fetch per company | `12` |

Scoring weights (`WEIGHT_REVENUE`, `WEIGHT_MARGIN`, `WEIGHT_FCF`,
`WEIGHT_EPS`, `WEIGHT_ROIC`, `WEIGHT_DEBT`, `WEIGHT_CASH`) are also
environment-configurable via `app/core/config.py` (defaults sum to 100 per
the Phase 1 spec) — not hardcoded in calculation or API code.

## 6. Database Setup & Migrations

**Option A — Docker (recommended):**

```powershell
docker compose up -d postgres
```

**Option B — local PostgreSQL:** create a database/user matching `DATABASE_URL`.

Then apply migrations (creates `companies`, `financial_quarters`, `fundamental_scores`):

```powershell
.\.venv\Scripts\python.exe -m alembic upgrade head
```

To generate a new migration after changing models:

```powershell
.\.venv\Scripts\python.exe -m alembic revision --autogenerate -m "describe change"
```

## 7. Docker

```powershell
copy .env.example .env   # required: docker-compose's app service reads .env
docker compose up --build
```

This starts `postgres` (healthchecked) and `app` (runs `alembic upgrade
head` then `uvicorn`, exposed on `http://localhost:8000`). The CLI jobs
(below) are run via `docker compose run --rm app python -m app.jobs.X` —
they are not triggered automatically, since ingestion can take a long time
and should be scheduled/observed independently of the API process.

## 8. Running the Jobs (Ingestion Pipeline)

Run in order. Each is idempotent and safe to re-run.

```powershell
# 1. Build/refresh the NYSE common-stock universe
.\.venv\Scripts\python.exe -m app.jobs.sync_companies

# 2. Fetch quarterly fundamentals (SEC EDGAR) for every active company
.\.venv\Scripts\python.exe -m app.jobs.sync_financials

# 3. Recalculate fundamental scores from stored history
.\.venv\Scripts\python.exe -m app.jobs.calculate_scores
```

Each prints an ingestion summary in the required format:

```
Companies attempted: 1846
Succeeded: 1791
Partial data: 38
Failed: 17
```

A single company's failure (missing CIK, provider error, missing
fields) never aborts the run — it is logged and counted, and processing
continues (`app/services/common.py::IngestionSummary`).

## 9. Starting the API

```powershell
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload
```

Swagger UI: `http://localhost:8000/docs` · OpenAPI JSON: `/openapi.json`.

### Endpoints

| Method | Path | Description |
|---|---|---|
| GET | `/health` | Liveness check |
| GET | `/companies` | Paginated company list (`exchange`, `active_only`, `limit`, `offset`) |
| GET | `/companies/{ticker}` | Single company detail |
| GET | `/companies/{ticker}/financials` | Full persisted quarterly history |
| GET | `/companies/{ticker}/fundamentals` | Latest fundamental score + inputs |
| GET | `/screening/fundamentals` | Ranked, criteria-filtered screen |

### Example requests

```
GET /companies?exchange=NYSE&limit=20

GET /companies/XYZ/fundamentals

GET /screening/fundamentals?min_score=75&min_revenue_growth=0.05&require_positive_fcf=true&max_debt_to_equity=1.5&min_roic=0.08&minimum_quarters=8&limit=25
```

Example response (`/screening/fundamentals`):

```json
{
  "items": [
    {
      "ticker": "XYZ",
      "company_name": "Example Corporation",
      "fundamental_score": 91.4,
      "revenue_growth_yoy": 0.14,
      "fcf_growth_yoy": 0.19,
      "operating_margin": 0.24,
      "roic": 0.21,
      "debt_to_equity": 0.42,
      "component_scores": {
        "revenue": 13.0, "margin": 14.0, "free_cash_flow": 18.0,
        "eps": 12.0, "roic": 14.0, "debt": 8.0, "cash": 8.0
      }
    }
  ],
  "total": 1,
  "criteria": { "min_score": 75.0, "...": "..." }
}
```

Every score is explainable from its `component_scores` without recomputation
(`GET /companies/{ticker}/fundamentals` returns the same auditable fields).

## 10. Running Tests

```powershell
.\.venv\Scripts\python.exe -m pytest tests -q
```

- `tests/unit` (128 tests): calculations (growth, margins, FCF, EPS, ROIC,
  leverage, trend detection, each scoring component, final weighted score),
  SEC XBRL normalization, and universe-filtering rules — **zero network/DB
  dependency**.
- `tests/integration` (23 tests): real SQLite-backed persistence
  (soft-delete, upsert-per-period, insert-only score history, unique
  constraints), real FastAPI routing via `httpx.AsyncClient`, company/
  financial synchronization against a mocked SEC client, and a full
  sync → score → screen pipeline test.

Coverage report:

```powershell
.\.venv\Scripts\python.exe -m pytest tests --cov=app --cov-report=term-missing
```

## 11. Fundamental-Score Methodology

**Weights (sum to 100, configurable via `Settings`):**

| Component | Weight |
|---|---|
| Revenue trend | 15 |
| Operating margin trend | 15 |
| Free cash flow | 20 |
| EPS growth | 15 |
| ROIC | 15 |
| Debt / leverage | 10 |
| Cash / balance-sheet strength | 10 |

Each `score_*` function (`app/calculations/scoring.py`) maps its metric(s)
through an **explicit, documented piecewise-linear function** (never a
black box) and blends in multi-quarter trend quality so no component can be
earned from a single standout quarter alone.

- **Revenue** (`score_revenue`): 70% YoY growth magnitude + 30% trend
  consistency/acceleration (`detect_trend`).
- **Margin** (`score_margin`): 50% absolute operating-margin health + 50%
  margin trend (expanding/stable rewarded, deteriorating penalized).
- **FCF** (`score_fcf`): 50% multi-quarter FCF pattern (persistent positive
  FCF weighted most heavily), 25% YoY FCF growth, 25% FCF margin.
- **EPS** (`score_eps`): 70% YoY growth magnitude + 30% trend; explicit
  `EPSTransition` handling so a loss→profit swing is rewarded without
  producing a misleading percentage, and a single blowout quarter is
  always diluted by the 30% trend weighting.
- **ROIC** (`score_roic`): `NOPAT / Invested Capital`, where
  `NOPAT = operating_income × (1 − 0.21)` (US statutory-rate approximation)
  and `invested_capital = total_debt + equity − cash`. Documented Phase 1
  limitation: thresholds are **industry-agnostic**; sector-aware scoring is
  a planned future enhancement.
- **Debt** (`score_debt`): rewards a moderate D/E sweet spot (~0.3–0.6);
  does **not** assume zero debt is optimal; negative shareholders' equity
  is treated as an explicit risk flag rather than a sign-flipped ratio.
- **Cash** (`score_cash`): cash relative to total debt (primary) or total
  assets (fallback) as a liquidity signal.

**Trend detection** (`detect_trend`, `app/calculations/trend.py`) evaluates
*all* observed periods — not just latest-vs-previous — via mean change,
directional consistency, dispersion relative to an absolute "stable band",
and a linear-regression slope of successive changes to detect acceleration.
Output: `STRONGLY_INCREASING / INCREASING / STABLE / VOLATILE / DECREASING
/ STRONGLY_DECREASING / INSUFFICIENT_DATA`.

## 12. Known Phase 1 Limitations

These are explicit, documented trade-offs — not oversights:

1. **Universe filtering is heuristic.** SEC's ticker/exchange file does not
   classify security type; common-stock-vs-ETF/warrant/preferred/rights/
   unit/test-symbol detection relies on ticker-suffix and company-name
   keyword rules (`app/services/market_universe_service.py`). False
   positives/negatives are possible (e.g. an unconventional ticker suffix).
2. **Sector/industry is SIC-code-derived**, not official GICS/ICB
   classification — a coarse, documented approximation
   (`sic_to_sector()` in `app/clients/sec_client.py`).
3. **Q4 figures are derived** (`FY total − Q1 − Q2 − Q3`) since standalone
   Q4 figures are not separately reported in 10-Ks. Applied even to EPS,
   which is not strictly additive across quarters — an accepted
   approximation, documented inline.
4. **ROIC and scoring thresholds are industry-agnostic.** A capital-light
   software company and a capital-intensive utility are scored against the
   same breakpoints. Sector-aware scoring is a planned future enhancement.
5. **No live commercial market-data vendor is wired in by default** — the
   `MarketDataProvider` abstraction exists and `HttpMarketDataProvider` is
   a generic adapter, but Phase 1 relies on free SEC EDGAR data wherever
   practical (per the "do not couple to one paid vendor" requirement).
6. **No authentication/authorization** — out of scope for Phase 1.
7. **No LLM, LangGraph, news analysis, price prediction, technical
   indicators, portfolio analysis, or buy/sell recommendations** — by
   design; these are later-phase capabilities.

## 13. Tech Stack

Python 3.13, FastAPI, SQLAlchemy 2.x (async), Alembic, Pydantic v2 /
Pydantic Settings, Pandas, NumPy, httpx + tenacity (retry/backoff), pytest /
pytest-asyncio / respx, Docker Compose, PostgreSQL 16.
