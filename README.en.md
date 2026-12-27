<div align="center">

<img src="docs/logo.svg" width="112" alt="laicai">

# laicai

**A self-hosted personal asset dashboard and market analysis tool**

China A-shares · HK/US stocks · funds · bank wealth products · cash · digital assets · trading bots in one dashboard;<br>
plus a market Q&A agent, a background watcher, market-wide rankings, sentiment and limit-up analysis, and performance review

[![release](https://img.shields.io/github/v/release/SnowWarri0r/laicai?style=flat-square&label=release&color=c8a876&labelColor=201f2a)](https://github.com/SnowWarri0r/laicai/releases) [![license](https://img.shields.io/github/license/SnowWarri0r/laicai?style=flat-square&color=85a0b4&labelColor=201f2a)](./LICENSE) [![stars](https://img.shields.io/github/stars/SnowWarri0r/laicai?style=flat-square&color=d4a05c&labelColor=201f2a)](https://github.com/SnowWarri0r/laicai/stargazers) [![last commit](https://img.shields.io/github/last-commit/SnowWarri0r/laicai?style=flat-square&color=5fa86c&labelColor=201f2a)](https://github.com/SnowWarri0r/laicai/commits/main)

[![Python](https://img.shields.io/badge/Python-3.9+-c8a876?style=flat-square&labelColor=201f2a&logo=python&logoColor=c8a876)](https://www.python.org/) [![FastAPI](https://img.shields.io/badge/FastAPI-backend-7a9b8e?style=flat-square&labelColor=201f2a&logo=fastapi&logoColor=7a9b8e)](https://fastapi.tiangolo.com/) [![React](https://img.shields.io/badge/React_+_Vite-frontend-85a0b4?style=flat-square&labelColor=201f2a&logo=react&logoColor=85a0b4)](https://react.dev/) [![SQLite](https://img.shields.io/badge/SQLite-local--first-d4a05c?style=flat-square&labelColor=201f2a&logo=sqlite&logoColor=d4a05c)](https://www.sqlite.org/) [![PWA](https://img.shields.io/badge/PWA-installable-5fa86c?style=flat-square&labelColor=201f2a)](#tech-stack)

All data lives in a single SQLite file on your own machine. No cloud, no accounts.<br>
Everything it outputs is objective information and structural description. It never gives buy or sell advice.

[中文](./README.md) · **English**

<a href="#quick-start"><b>Quick start</b></a> · <a href="#features"><b>Features</b></a> · <a href="#market-qa-agent"><b>Q&A agent</b></a> · <a href="#watcher"><b>Watcher</b></a> · <a href="#optional-integrations"><b>Integrations</b></a> · <a href="#scope-and-disclaimer"><b>Disclaimer</b></a>

</div>

![Dashboard](docs/screenshots/01-dashboard.png)

> Screenshots use demo data; reproduce them with `python scripts/seed_demo.py --use`.

> **About language**: the interface, agent output and most data sources (Chinese exchanges, brokers and news outlets) are in Chinese. The project targets investors in the China A-share market; HK and US stocks are supported as additional markets.

## Why

Broker and bank apps only show the assets held on their own platform, so consolidating across platforms is manual work; spreadsheets lack market data and analysis. laicai brings positions from every platform into one interface, computes cost, P&L and risk exposure with consistent conventions, and adds market data and review tools on top.

Three design principles:

- **Local first**: quotes come from public endpoints; ledgers, credentials and settings stay in local SQLite.
- **Verifiable numbers**: cost, fees and NAV estimates follow broker and fund-platform conventions. Statistics that depend on samples report their coverage and withhold conclusions when coverage is insufficient.
- **Facts only**: user-facing text, LLM output and alerts are limited to objective information and historical statistics; directional decisions are left to the user.

## Quick start

```bash
git clone https://github.com/SnowWarri0r/laicai
cd laicai

# Backend
python3 -m venv venv && source venv/bin/activate
pip install -r requirements.txt
cp config.example.py config.py      # adjust commission_rate / commission_min etc. as needed

# Frontend
cd frontend && npm install && npm run build && cd ..

# Run
python run.py                       # open http://localhost:8888
```

The first start creates an empty `portfolio.db` in the project root. Always start with the Python inside `venv`: optional plugins are loaded through that environment's entry points.

**Demo data**

```bash
python scripts/seed_demo.py --use       # back up the current DB and load demo data; restart the server
python scripts/seed_demo.py --restore   # restore the original DB
python scripts/seed_demo.py --peek      # only write portfolio.demo.db, leave the current DB alone
```

**Start at login (macOS)**

```bash
./install.sh    # generates a launchd config from com.licai.plist.example and registers it; logs go to logs/
```

**LAN access**

The server listens on `0.0.0.0:8888` by default. Other devices on the same network can open `http://<host IP>:8888`. To prevent DNS rebinding, only IP addresses and `localhost` are accepted as the Host.

## Features

The sidebar is split by one question: does it concern my own money or not. The Q&A agent, AI memory and settings sit at the bottom; the watcher opens from the top bar. News, macro indicators, sector and institutional data have no pages of their own; the [Q&A agent](#market-qa-agent) pulls them as each question needs.

| Group | Page | Contents |
|---|---|---|
| Mine | Holdings | [Unified dashboard](#unified-dashboard), trade history, entry forms, trade plans |
| | Performance | Benchmark comparison, [sector radar](#sentiment-and-limit-ups), [equity curve](#review), holding correlation |
| | Allocation | [Template allocation gaps](#allocation), A-share sector gaps, ETF exposure, [theme X-ray of held ETFs](#etf-theme-x-ray) |
| | Review | "Market → tomorrow" tab: market overview at close, [review panorama](#review-panorama), trade plans; "My trades" tab: [daily / weekly / monthly / overall review](#review), period review, close summary, [entry review](#entry-review) |
| Market | Market | "Sentiment & limit-ups" tab: [sentiment gauge, sentiment cycle, limit-up pools and consecutive-limit ladder](#sentiment-and-limit-ups); "Rule monitor" tab: [market levels and per-stock rule lights](#watcher); "Rankings" tab: [nine-tab market rankings](#market-rankings), concept rotation board, K-line overlay |
| Bottom | Ask the market | [Market Q&A agent](#market-qa-agent) |
| | AI memory | Three tabs: profile, stock notes and answer rules; counts of items awaiting confirmation or review show as a sidebar badge |
| | Settings | Feishu push, local proxy, exchange credentials, LLM config, Knowledge Planet, extension data source |

Pages use hash routes (e.g. `#portfolio`, `#market?tab=rank`) that can be bookmarked or shared.

## Assets and ledger

<h3 id="unified-dashboard">Unified dashboard</h3>

Seven asset classes in one table, with cost, value and P&L computed on one set of conventions and aggregated in CNY.

| Class | Pricing and conventions |
|---|---|
| A-shares | Real-time quotes; total cost includes commission, stamp duty and transfer fee, matching broker apps |
| HK/US stocks | Real-time quotes, daily K-lines and intraday charts; booked at the trade-date FX rate; handles splits and reverse splits, fractional US shares and dividend withholding tax |
| Funds | Exchange-traded ETFs at market price with broker commission; OTC funds at official NAV with T+1 confirmation, redemption fees deducted FIFO by holding period |
| Wealth products | Bank fixed-term products, estimated from annualized yield and start date |
| Cash | Money-market funds and demand deposits, with optional monthly interest estimate |
| Digital assets | Exchange spot prices in real time |
| Bots | Exchange grid / DCA bots with P&L synced automatically |

The dashboard also provides class and sub-class pie charts, concentration warnings, [look-through exposure](#risk-indicators), four ways to add a position (by shares, amount + NAV, amount + units, pending confirmation), and **trade plans**: set price levels after the close, get notified when one is hit intraday, and compare the plan with actual fills after the close.

![Add-position form](docs/screenshots/05-add-lot-form.png)

<details>
<summary><b>Ledger conventions</b></summary>

- **Automatic split handling**: split factors are detected by comparing raw and forward-adjusted daily K-lines; shares × N, price ÷ N, no P&L impact.
- **Diluted cost**: realized P&L from partial sells is folded into the remaining cost and resets after a full exit, matching broker apps.
- **Fill merging**: multiple fills of one order count as one decision, judged by price ticks; see the [data-source notes](docs/data-source-notes.md#一次委托的分笔成交).
- **Multiple brokers**: each trade records its broker and uses that broker's fee schedule; trade time can be recorded to the minute.
- **DCA**: plans buy on trading days of the fund's market, and overseas-market funds (QDII etc.) also require a mainland business day.

</details>

<h3 id="otc-fund-nav-estimates">Intraday estimates for OTC funds</h3>

OTC fund NAVs are published at T+1, so two layers estimate them intraday:

1. **Top-10 weighting**: weight the real-time moves of the fund's top-10 quarterly holdings and report the share of NAV they cover.
2. **Regression**: a ridge regression over the fund's latest 120 NAV days against a set of indices and ETFs plus the top-10 weighting. It replaces layer 1 once enough history exists, and falls back to it if fitting fails.

![Fund estimate tooltip](docs/screenshots/04-fund-proxy-tooltip.png)

<details>
<summary><b>Regression factors and error</b></summary>

Factors: CSI 300, CSI 1000, ChiNext, STAR 50, Hang Seng, Hang Seng Tech, Nasdaq-100, S&P 500, PHLX Semiconductor, SGE gold, plus the top-10 weighting. Pending NAV days follow the A-share calendar: on days when A-shares are closed but HK/US markets trade, the moves roll into the next NAV day. Intraday, today's live bar is added for A-share and HK index factors and SGE gold. Models are cached in `data/fund_nav_model.json`.

Offline evaluation over the latest 180 NAV days (mean absolute error of daily change, percentage points):

| Fund type | Top-10 weighting | Regression |
|---|---|---|
| S&P 500 index QDII | 0.61 | 0.08 |
| Nasdaq-100 index QDII | 0.69 | 0.12 |
| Active IT fund | ~0.98 | ~0.62 |
| Active global tech QDII | 0.8–1.2 | 0.45–0.85 |
| Gold feeder fund | 0.25 | 0.26 |

</details>

<h3 id="allocation">Allocation</h3>

Three target allocations (conservative / balanced / aggressive) by asset size, with the page showing the gap between current and target weights. ETFs and QDII funds are mapped to 10 buckets by their underlying assets. Overseas allocation carries fixed costs (account opening, FX conversion, minimum ticket sizes), so its weight rises with asset size.

![Allocation](docs/screenshots/03-allocation.png)

<details>
<summary><b>Template values</b></summary>

Four total-asset tiers (< ¥300k, ¥300k–1M, ¥1M–5M, > ¥5M). The ¥300k–1M tier:

| Template | Cash | Wealth | Bond funds | A-shares | HK | US | Other overseas | Commodities | Crypto |
|---|---|---|---|---|---|---|---|---|---|
| Conservative | 21% | 42% | 16% | 10% | 1% | 5% | 0% | 5% | 0% |
| Balanced | 22% | 25% | 8% | 20% | 3% | 10% | 2% | 6% | 4% |
| Aggressive | 22% | 8% | 5% | 28% | 4% | 14% | 2% | 7% | 10% |

Template constraints live in `TEMPLATE_MATRIX` in `AllocationAdvisor.jsx`: conservative keeps cash + wealth + bond funds ≥ 60%; balanced splits equity and defensive assets evenly; aggressive keeps equity + crypto ≥ 70%.

</details>

<h3 id="risk-indicators">Risk indicators</h3>

Objective measures only; they produce no trading signals.

- **Portfolio volatility**: the 95% worst-case loss for the next trading day and the next 5 trading days, and each holding's contribution.
- **Look-through exposure**: funds and ETFs are expanded into their top-10 holdings, merged with directly held stocks and grouped by industry, revealing overlaps that names hide.
- **Concentration**: warns when a single sector exceeds 50% / 70%.
- **Fundamental health**: red / yellow flags.

The correlation matrix measures statistical co-movement; look-through exposure measures structural overlap in the underlying holdings. They complement each other.

<details>
<summary><b>Method</b></summary>

- **Portfolio volatility**: EWMA covariance over the last 250 trading days for A-shares, ETFs and OTC funds. A rolling backtest fixes today's holdings and estimates each past day using only earlier data; the share of days exceeding the estimate should be close to 5%. Crypto and grid bots cannot be aligned to the A-share calendar and are listed separately.
- **Look-through exposure**:
  - A and C share classes of the same fund are merged.
  - Top-10 holdings cover only part of NAV, so the result is a lower bound; funds without holdings detail are listed separately rather than counted as zero.
  - The "same source" badge on holding rows uses the look-through industry; rows below 0.5% of total assets are not badged.
  - A past date can be inspected with `?as_of=YYYY-MM-DD`: A-shares are replayed from the ledger to that day, while funds, wealth products and cash use the nearest snapshot on or before it. The data dates used are reported in `basis`.
  - The dashboard banner, `/api/portfolio/exposure` and the agent's `get_exposure` tool share one implementation.

</details>

## Market

<h3 id="market-rankings">Market rankings</h3>

A list on the left and a K-line panel on the right; `↑` `↓` move between stocks and `←` `→` switch tabs. The search box can open any stock.

| Tab | Contents |
|---|---|
| Watchlist | User-defined groups, a stock can belong to several; today's change, change since added, K-line structure, earnings previews |
| Order-book events | 22 types of exchange order-book events, refreshed every 60 s intraday |
| Gainers | Sorted by gain as a share of the stock's daily limit, so 10% and 20% limit boards compare fairly; with rotation board |
| Turnover | Ranked by turnover; with rotation board |
| Dragon-tiger list | All stocks on the latest exchange disclosure, expandable to the top-5 buy and sell seats |
| Coiled / strong | Leaders with intact structure, grouped by industry |
| Institutions | Institutional seat activity over the last 30 days |
| Earnings | Latest earnings previews, marked against holdings |
| Popularity | Composite of the THS 24-hour and 1-hour lists and the Eastmoney popularity list, weighted by rank, with each source's rank shown and holdings marked; sampled every 5 minutes during trading hours, with a separate list of stocks that climbed 10+ places or entered the top 50 in the last 30 minutes |

Click any bar for that day's intraday chart (with tick-level rendering) and dragon-tiger seats.

![Dragon-tiger seats](docs/screenshots/11-lhb-seats.png)

![Order-book events](docs/screenshots/14-changes.png)

<details>
<summary><b>Watchlist</b></summary>

- Groups are top-level views: All / Holdings / user groups / Default.
- "Default" is a real group: starring a stock puts it there, and a stock removed from its last group falls back to it. Batch operations keep at most 8 groups per stock.
- Each group keeps its own order, adjustable by drag and drop.
- Holdings join automatically as a virtual group showing unrealized P&L and days held; they disappear after a full exit.
- **Batch edit**: select several stocks (Shift for ranges), then add to a group, move to a group, remove from this group or remove from the watchlist, done in one backend transaction.
- **Batch add**: paste text and it extracts A-share and exchange-fund codes (with or without `sh`, `.SZ` style affixes), HK codes, US tickers and full stock names. Uncertain entries show candidates to pick from; confirmed stocks are added to the chosen group in one step. Stocks already in the watchlist keep their original add date and price.

</details>

<details>
<summary><b>Concept rotation board</b></summary>

A persistent panel above the gainers and turnover tabs that clusters ranked stocks by concept, showing where money is moving between themes.

- One row per concept: stocks ranked and at limit-up, turnover, average gain, five-day turnover-share trend, change versus the previous day, and leading stocks.
- Click a concept to filter the list; the panel can collapse into a one-line summary.
- Conclusions use turnover share rather than absolute turnover, so they stay comparable when the whole market's volume rises.
- **Tag cleaning**: market-wide tags such as margin-trading eligibility, index membership and region are removed; industry-chain and supplier concepts are kept.
- **Synonym merging**: concepts with heavily overlapping constituents are merged by Jaccard similarity; see the [data-source notes](docs/data-source-notes.md#概念标签) for the threshold.
- **Coverage gate**: trends are computed from the local daily-bar cache. A concept with fewer than 3 covered constituents or under half coverage gets no trend, and if the whole list is under 30% covered no conclusions are shown; the UI explains why.

</details>

<details>
<summary><b>Order-book events · Dragon-tiger list · Coiled / strong · K-line overlay</b></summary>

**Order-book events**: grouped into rallies / dives / call auction, with per-type filters. Each row shows the type-specific magnitude (speed, sealed volume, block size) and how many times the stock triggered today. The footer shows the most active stocks, a 5-minute rally / dive histogram and counts for the last 30 minutes.

**Dragon-tiger list** (the exchanges' daily disclosure of top trading seats): sorted by net buy; click to see the top-5 buy and sell seats and seat profiles (institution, northbound, known traders, quant channels). The seat-name table is `data/seat_names.json` and can be maintained by hand. Clicking a seat shows that branch's appearances over 90 days and returns 1 / 5 / 10 days after.

**Coiled / strong**: the pool is profitable leaders above ¥10B market cap with institutional ownership.

- Strong: within 12% of the 60-day high, no large bearish bar in 10 days, uptrend structure intact, not lagging the CSI 300.
- Coiled: narrow range, shrinking volume, sideways ≥ 45 days; rule-filtered candidates are then reviewed by AI on the chart.

Both are structural descriptions, not forecasts.

**K-line overlay**: zoomable candlesticks with volume, MA5/10/20/30/60, previous-close line, gap shading and hover change. The previous-close baseline of historical intraday charts is ex-rights adjusted event by event from dividend and split records, so forward-adjusted K-lines and real trade prices line up.

</details>

<h3 id="stock-detail">Stock detail</h3>

Opening any stock shows its price action, your own trades in it, and a few indicators that describe state only.

- **K-lines and intraday**: day / week / month K-lines with moving averages, cost line and MACD / KDJ sub-charts, with your buy and sell points marked to the fill time; an intraday chart with volume colored by aggressor side, where "tick rendering" reveals sub-minute spikes; plus the five-level order book and tick trades.
- **Chip distribution**: holding-cost distribution inferred from turnover (Grinblatt & Han 2005), with profit ratio, average cost and the 90% chip range, and the share of K-lines covered.
- **Position and abnormal moves**: panic-exit index, top-bottom line, and abnormal-move deviation (how much room is left before a severe-move threshold).
- **Money and company**: net buying by institutional dragon-tiger seats over 30 days; sub-industry, business summary and revenue breakdown.
- **Entry mirror**: how many times you bought in the stock's current state before, and what happened in the following 20 days; same grouping as [entry review](#entry-review).

Intraday, weekly / monthly K-lines, the order book and tick trades require the [TDX data source](#tdx-data-source); without it the detail page offers daily K-lines only.

<details>
<summary><b>Indicator definitions</b></summary>

- **K-lines**: fills of one order are merged into one marker; ex-rights and splits are normalized to one scale.
- **Chip distribution**: computed only from loaded bars.
- **Panic-exit index** (0–100): scored from the day's drop, close position, volume ratio, breakdown or new low, and losing streak, with its percentile over the last 120 days. Offline statistics over about 2.63 million stock-days (2019–2026): high scores without a limit-down show no clear difference in subsequent moves; after a limit-down, stocks stay weaker on average.
- **Institutional buying**: only disclosed dragon-tiger days are visible, so it is a sample.
- **Abnormal-move deviation** (A-share stocks): following exchange rules, computes the 3-day cumulative daily deviation and the 10-day and 30-day interval deviations against the board's benchmark composite index (Shanghai main board, Shenzhen main board, ChiNext, STAR, Beijing each have their own), plus the count of same-direction ordinary abnormal moves within 10 days. Assuming the index closes flat tomorrow, estimates the highest price that avoids a severe move, flags whether today's limit-up price would cross it, and lists how that ceiling shifts over the next 5 trading days as the windows roll. With an [extension data source](#extension-data-sources-provider), also shows exchange key-monitoring status (dates, trading days left, change since monitoring began).
- **Top-bottom line** (A-share stocks): where the price sits within the last 75 bars' high-low range on daily, 60-minute and 30-minute bars, smoothed and inverted to 0–100; ≥ 80 reads low, ≤ 20 reads high. 60- and 30-minute readings combine (low only if both are low, high if either is high), with the Shanghai Composite on the same basis.
- **Entry mirror**: the state covers today's change, position in today's range, position in the 120-day range, prior 20-day change, and price versus your own position cost.

Abnormal-move deviation and the top-bottom line also appear in the rankings stock panel.

</details>

<h3 id="sentiment-and-limit-ups">Sentiment and limit-ups</h3>

The "Sentiment & limit-ups" tab of the Market page:

- **Sentiment gauge**: limit-ups, limit-downs, failed-limit rate, highest streak, win rate and hot sectors, with a sentiment label; expands to the consecutive-limit ladder and the full lists.
- **Sentiment cycle**: limit-up count, limit-down count, win rate and highest streak over 30 trading days, overlaid to show the phase of the cycle.
- **Limit-up pools**: the day's limit-up stocks split into first-board, consecutive-board and repeat-board pools, with the ladder's promotion rates and each pool's historical average next-day open and close.

The **sector radar** (Performance page) compares each A-share holding with its Tonghuashun industry (about 90 fine-grained industries) on 60-day excess return.

Sector turnover share and sentiment data are stored locally after each close, so history grows with use. Limit-up and limit-down pools come first from [THS financial data](#ths-financial-data).

![Sentiment cycle](docs/screenshots/12-sentiment-cycle.png)

<h3 id="etf-theme-x-ray">ETF theme X-ray</h3>

For held ETFs, the Allocation page checks each ETF's claimed theme against the constituents in its quarterly report and computes a theme-match weight, to catch ETFs whose holdings do not match their names. Data lags to the end of the previous quarter.

![ETF theme X-ray](docs/screenshots/08-etf-xray.png)

<details>
<summary><b>Method</b></summary>

- Each stock is judged by its industry, never by its name.
- Funds are classified by name into four types: thematic funds get a match percentage with three warning levels; broad index, style and cross-border / commodity / bond funds only show their industry distribution.
- When a theme is finer than the industry taxonomy (e.g. semiconductor equipment, innovative drugs), the result notes that only the broad category was verified.
- Comparing ETFs across a theme is done through the [Q&A agent](#market-qa-agent).

</details>

<h3 id="global-index-bar">Global index bar</h3>

The top bar pins one index; click it for K-line and intraday charts and switch among 16 indices.

| Market | Indices | Intraday source | Turnover |
|---|---|---|---|
| A-shares | SSE Composite, SZSE Component, CSI 300, ChiNext, STAR 50, STAR 100, BSE 50 | TDX | Yes |
| Hong Kong | Hang Seng, Hang Seng Tech, HS China Enterprises | Tencent | Yes |
| US | Dow Jones, Nasdaq, S&P 500 | Yahoo 1-minute bars | Share volume only |
| Other | Nikkei 225, KOSPI, FTSE 100 | Sina global | None |

Known issues and verification methods for each source are in the [data-source notes](docs/data-source-notes.md#全球指数分时).

![Global indices](docs/screenshots/15-index-panel.png)

## Review

<h3 id="close-summary">Close summary</h3>

Generated at 15:10 on trading days from data, without an LLM: portfolio-wide P&L for the day ranked by contribution (OTC funds without a published NAV are estimated and marked); holdings or watchlist stocks on the dragon-tiger list, at limit-up or limit-down, or releasing earnings previews; market breadth, limit counts and sentiment.

The summary appears under Review → Today and is pushed to Feishu if configured.

<h3 id="review">Review</h3>

The Review page has two tabs: "Market → tomorrow" looks at the market and sets tomorrow's plan; "My trades" looks at how your own trading went. The equity curve and correlation matrix live on the Performance page.

| Tab | Contents |
|---|---|
| Market → tomorrow | Market overview at close (limit counts, failed-limit rate, win rate, highest streak, sectors and styles where money concentrated, inflow ranking and institutional dragon-tiger activity); holiday context; [review panorama](#review-panorama); trade plans |
| My trades | Close summary; discipline ledger and AI review; period statistics (win rate, profit/loss ratio, average holding period, intraday round trips); period review; [entry review](#entry-review) |
| Performance | Equity curve (time-weighted return against the CSI 300 and other benchmarks from a common start, with period return, maximum drawdown and excess return); pairwise correlation of holdings and against the CSI 300 |

![Equity curve](docs/screenshots/09-portfolio-curve.png)

<details>
<summary><b>Method</b></summary>

- **Equity curve**: daily portfolio value rebuilt from trades and price history as a TWR; HK and US holdings add Hang Seng, S&P and Nasdaq benchmarks aligned to each market's calendar; daily closing snapshots calibrate historical value.
- **Period statistics**: A-shares and funds counted together, splits not counted as trades.
- **Period review**: by year or month, buy/sell decision counts and turnover, trading costs, realized P&L bucketed by holding period, per-market fills, and 5- and 20-day results after this period's buys.
- **Discipline ledger**: you keep your own discipline list (a local JSON, default `~/data/rule-library-mine/discipline.json`, override with `LICAI_DISCIPLINE`; never shipped with the repository). Each rule can carry one mechanical check with your own numbers: buying after a big intraday rise, buying near the day's high, averaging down below cost, buying after a big 20-day run, chasing a high limit-up streak, buying a top crash-risk decile, single position over a cap, selling a loser only beyond the stop size, not pausing after consecutive losses, sizing up after consecutive losses, rebuying soon after clearing, buying and selling the same stock on one day, too many buys in a day, opening positions outside the plan (the review panorama's three lanes and the trade plan), and opening positions when the environment or sentiment label rules it out. For today / week / month / overall it reports how many trades each rule applied to, how many broke it and which ones, and compares the 20-day result after buys that broke it with buys that kept it. Rules with blank numbers are skipped; rules without a check are left to the AI review. The list is edited on the page, and each rule can record its sources (the local rule library, the trading handbook or your own rules).
- **AI review**: uses the TWR figures and that day's look-through exposure; the ledger's results go to the model as facts, and the model writes notes keyed by rule id that appear under each rule. It evaluates only what already happened. The Q&A agent can read the same results through `get_discipline_report`.
- **Holiday context**: within 7 trading days before and 5 after the Spring Festival and National Day holidays, shows days until the break and how the CSI 1000 and SSE Composite behaved around the same holiday in past years.

</details>

<h3 id="review-panorama">Review panorama</h3>

The after-close review runs as eight fixed steps: environment → sentiment → main themes → scope → scan → news → selection → plan. Each step's verdict is saved per review day and can be revisited.

- **System labels, you confirm**: environment comes from the Shanghai Composite's position against its 20- and 60-day averages and the 20-day slope (strong, range-bound, weak); sentiment uses the sentiment gauge's thresholds; main themes are the most frequent themes among the day's limit-up stocks. Each label shows its evidence and can be confirmed in one click or rewritten.
- **Stock funnel**: four columns (scope → scan → selection → plan) with band widths by stock count. Click a node to list its stocks; the right column shows the review day's intraday chart and daily K-line, and ↑ ↓ step through the list.
- **Position rules**: you maintain an "environment × sentiment → next-day position cap per lane" table; the first matching row wins. Without rules the caps show "not set".

Labels and caps are objective derivations under your own rules, not trading advice.

![Review panorama](docs/screenshots/16-review-panorama.png)

<details>
<summary><b>Funnel columns</b></summary>

- Scope: first-board, consecutive-board and repeat-board pools, the top 100 by turnover, analyzer daily lists and your watchlist.
- Scan: risk-flagged, in main theme, outside main theme.
- Selection: stocks in the main theme go to "candidates"; once placed in the aggressive, dip-buy or swing lane they are grouped by lane. An analyzer list can declare `to_select` so its off-theme stocks go to candidates too. Risk-flagged and all other off-theme stocks stop at the scan column.
- With a stock selected, the left column shows its path, reasons and lane buttons.

![Review panorama with a stock selected](docs/screenshots/17-panorama-stock.png)

</details>

<h3 id="entry-review">Entry review</h3>

Places every active buy back on its K-line, groups buys by the state visible at the previous day's close, and reports actual returns after 5 and 20 trading days. The groups that differ most from all buys are summarized at the top; per-trade detail is expandable.

<details>
<summary><b>Groups and conventions</b></summary>

- **Price state** (stocks and ETFs): buy price versus previous close, buy price's position in the day's high-low range, previous day's position in its 120-day range, prior 20-day change.
- **Position state**: whether the buy opened a new position or added more than 3% below position cost, near cost, or more than 3% above cost; position cost is rebuilt from prior fills as a moving average, sells reduce it proportionally and splits are adjusted.
- **Plugin verdicts** (stocks, needs an [analyzer plugin](#analyzer-plugins) implementing the review interface): patterns and risk tier on the day before the buy, next to market-wide statistics for the same group.

Multiple buys of one stock on one day count as one decision; OTC funds are excluded. Fill prices are converted to the forward-adjusted scale using that day's unadjusted close and must fall within the day's high-low range, otherwise the close is used and marked with an asterisk. Groups with fewer than 5 samples are dimmed.

</details>

<h2 id="market-qa-agent">Market Q&A agent</h2>

Ask in plain language about stocks and the market (price action, money flows, industry chains) or about your own holdings and trades. The agent chooses and calls data tools in parallel and streams each step as it runs.

**What it can look up**

| Area | Contents |
|---|---|
| Price action | Real-time quotes with limit-up / limit-down detection, N-day price and volume, single-bar patterns, structure scans (head and shoulders, double tops, triangles, gaps, divergence, false breakouts), multi-period summaries, abnormal-move deviation |
| Money flow | Main-force flow, dragon-tiger seats, seat tracking, institutional seats, limit-up sentiment, advance/decline distribution, sector momentum, shareholder structure |
| Fundamentals | Financials for A / HK / US stocks (converted by reporting currency), company profile and controlling shareholder, objective red-flag list (penalties, inquiries, insider selling, lock-up expiries, goodwill) |
| News | Stock news, structured announcements (US via SEC EDGAR with 8-K items explained), market and macro flashes, holdings event calendar (scheduled earnings dates, ex-dividend dates, lock-up expiries), web search, full-page reading |
| Your data | Holdings (same basis as the dashboard), trades, cost, realized P&L, days held, today's P&L, look-through exposure, watcher findings |
| Industry chain | Finds representative companies per segment online and builds a batch price-volume table |

About 50 base tools; [Knowledge Planet](#knowledge-planet), the [trading handbook](#trading-handbook), the [rule library](#rule-library) and an [extension data source](#extension-data-sources-provider) add 3, 1, 2 and 4 more. HK and US stocks are recognized by `HK.` / `US.` prefixes or uppercase US tickers.

![Industry chain table](docs/screenshots/06-chain-quote.png)

**How answers are written**

- Price and volume are the primary evidence; money-flow data is supporting evidence, and divergence is stated explicitly.
- Key numbers carry a source tier: `[实测]` local tools, `[联网]` web results with clickable source markers, `[待核实]` unverified; Knowledge Planet, handbook and rule-library content is tagged `[星球观点]`, `[手册观点]` and `[规则库]`, and none is used as numeric evidence.
- Recent events are kept apart from background; on non-trading days data is anchored to the latest trading day; US pre-market, after-hours and regular-session prices are reported separately.
- Output is objective information only, with no buy, sell, position-size or price-target advice.

![Source markers and tiers](docs/screenshots/07-ai-citations.png)

**Interface**

- **Evidence strip**: under each answer, the data it used: which stock, the data date, and whether it is measured data, a rule or an opinion; data older than the last closed trading day is marked stale, and failed fetches are marked separately.
- **Common questions**: the "常用" button next to the input groups questions by pre-market, intraday, review, single stock and holdings, with starred favorites; typing `/` plus a keyword brings up the same list. The stock-name placeholder is selected after insertion so typing replaces it.
- **Inline components**: "name (code)" opens the stock detail; K-line, intraday and comparison charts render in place and can carry price lines, bands and numbered annotations, with your actual fills that day drawn on the same chart.
- **Stock drawer**: any stock can open the same chat panel.

**Conversations and tasks**

- **Server-side runs**: each turn runs on the server; switching pages, closing the drawer or refreshing does not stop it. After a restart, an unfinished turn is marked interrupted and its completed steps remain.
- **Follow-ups while answering**: the input stays open; additions go to the turn's inbox and are read at the next step.
- **Sub-agents**: the main agent can dispatch sub-agents with separate contexts via `dispatch_tasks`, in parallel for aggregation or as background tasks whose results return as cards.
- **Scheduled tasks**: a query can be scheduled for a later time in conversation; schedules survive restarts, and results go to the original conversation and the watcher panel.

**Memory**

- **Profile**: remembers your preferences and how you refer to things; changeable circumstances (available funds, near-term positions) are dated and flagged for review after 30 days without reconfirmation.
- **Stock notes**: each night, each stock's business, value-chain position, relationships, events, conclusions reached at the time and your own views are extracted from Q&A transcripts, one page per stock with source and date on every entry. Conclusions carry a validity period and a falsification condition; expired ones are re-checked before being cited.
- **Past Q&A recall**: searches earlier conversations by stock name or keyword; quotes carry their date and are re-checked against current data.

Profile entries and notes can be reviewed and deleted on the "AI 记忆" (AI memory) page in the sidebar.

<details>
<summary><b>Memory and quality controls in detail</b></summary>

| Mechanism | Description |
|---|---|
| Regression evals | Each case comes from a real wrong answer and uses hard assertions computed from live data. `python -m evals.run` runs against the demo database and supports `--cases`, `--shard` and pass^k |
| Answer checks | Deterministic checks before finalizing (US session labels, stale news without web verification, invented index turnover, trading instructions, leaked HTML); a hit triggers a rewrite. Shares its criteria with the eval set |
| Reading rules | Cases where the user corrected the agent are mined from history and drafted into candidate rules and pre-answer checks, every Monday. They take effect only after approval in the answer-rules tab of the AI memory page (or `python scripts/rules.py`) |
| Tool-gap ledger | Errors, empty results, stale data (by trading day) or all-zero key fields are recorded; `python scripts/tool_gaps.py` shows the summary |
| Profile writes | Writes made after reading external text require confirmation; when an answer depends on an entry flagged for review, the agent first asks whether it still holds, and the page offers a one-click reconfirm |
| Nightly consolidation | After 20:40 each day, reviews the day's new conversations and proposes additions, rewrites, merges or removals for the profile; each proposal cites the user's words, kept only if the quote appears verbatim in that user message, and takes effect after confirmation |
| Stock notes | Market figures and positions/trades are excluded. The system prompt carries only an index of stocks that have notes, and the agent reads a page on demand; notes can also be expanded in the stock drawer. Validity is short for technical and flow calls and long for fundamental ones; a later session confirming a conclusion extends it, one refuting it retires it. Falsification or confirmation conditions that market data can decide (price crossing a level, the day's change, price versus a daily moving average) are stored as structured conditions that the watcher checks on trading days; a hit is marked on the entry |

**Sub-agent limits**: sub-agents cannot dispatch further tasks or write to the profile or trade plans; at most 3 run at once, 5 per dispatch and 10 per turn.

**Safety boundaries**: sub-agents that process third-party text (such as full announcements) can only use tools that query public data by code, with parameters limited to codes, dates and numbers; the text is wrapped in random delimiters and declared non-executable. Tool restrictions apply both when tools are offered and when they are executed.

</details>

<h2 id="watcher">Watcher</h2>

Background detectors watch your holdings, your watchlist and the whole market. Findings are deduplicated and shown in the watcher panel in the top bar; they stay on the page and are not pushed to Feishu. Each has a one-line conclusion with details collapsed, and the Q&A agent can read them too.

| Area | Detector | Schedule |
|---|---|---|
| Ledger | **Books drift**: compares each holding's share count with the broker; on a mismatch, lists the day's trades missing from the ledger, imports them on confirmation and syncs cash to the broker; when shares match and only cash differs, offers a cash sync | After close |
| | **Settlement review**: a dry run over the last two weeks of settlement statements, listing actual fees to fill in, missing trades and share-count mismatches; writes on confirmation (mismatches are listed, never changed) | Weekly, after close |
| | **New buys**: new A-share buys, with outcomes of your past buys in the same state | Trading days |
| Holdings and watchlist | **VWAP break**: rallies above intraday VWAP, then breaks below and stays there | Every minute 10:00–15:00 |
| | **Severe-move red line**: using the index's actual move today, has triggered a severe abnormal move or is within 3% of it | 14:30–14:57 |
| | **Late rally / limit close**: last-30-minute gain above a threshold, or closing at limit-up | After close |
| | **Red flags**: red-flag count ≥ 2 and higher than the previous day (needs plugin `risk_flags`) | After close |
| | **Exchange key monitoring**: on the exchange's key-monitoring list, with another note near expiry (needs an [extension data source](#extension-data-sources-provider)) | Trading days |
| | **Isolated spike**: up ≥ 4.5% in 5 minutes without sealing the limit while same-industry stocks average under 0.5% | Every minute 9:45–15:00 |
| | **Overextended**: newly reaches one of four lines (recent surges, distance from MA10, 20-day gain, distance to the severe-move line) | After close |
| | **Losing and weakening**: price ≥ 5% below cost while under MA10 or with 5-day volatility clearly expanding (holdings only) | 14:30–16:00 |
| | **After-hours block**: fixed-price trading at 15:05–15:30 is ≥ 3% of the day's turnover | After 15:31 |
| | **Lock-up expiry**: expiry within 5 trading days covering ≥ 5% of free float | Trading days |
| | **Announcements**: pre-filtered by keyword, judged by a model, then read in full by a sub-agent; shown only when substantive | Every 30 minutes |
| | **Conclusion check**: a falsification / confirmation condition on a stock-notes conclusion is met | Every 10 minutes on trading days |
| Funds | **Estimate miss**: published NAV deviates from the regression estimate by more than 3× the fund's historical error | Daily 9:00–23:00 |
| | **Drawdown**: daily or 5-day decline in the fund's worst 1% / 2% over two years | Daily 9:00–23:00 |
| Whole market | **Broad ETF volume burst**: SSE 50, CSI 300, CSI A500, CSI 500, CSI 1000 and STAR 50 ETFs are watched separately; 5-minute turnover reaches that index's own multiple of the same slot's average, with the direction of the index over that stretch | Every minute 9:40–14:57 |
| | **Market sentiment**: clear 15-minute changes in the limit-up/limit-down picture in both directions, ebb (more limit-downs, higher failed-limit rate, yesterday's streak leaders falling hard) and recovery (fewer limit-downs, lower failed-limit rate, streak leaders resealing or recovering from deep losses); also first crossings of limit-down count, failed-limit rate and yesterday's limit-ups' average return, floor-to-ceiling moves, and the leading sector (most limit-ups) changing ≥ 3 times within about an hour | Every 5 minutes 9:35–14:55 |
| | **Style switch**: 10-day relative strength of large vs small caps, or dividend vs growth, changes sides by more than 1 point | After close |

"Market → Rule monitor" draws these rules as an always-on board: broad ETF bursts (including the last 5 trading days), closing-auction share and premium; style strength; levels of limit-downs, failed-limit rate, futures basis and sector turnover share; rule lights for holdings and the 20 most popular stocks; and, after the close, market-wide lists of stocks within 15% of the severe-move line, fast risers that rarely seal the limit, and after-hours blocks. Trading days not fully watched are listed. It states the current condition only; a plugin can attach its own historical statistics to each rule through `rule_watch` in `watch_events`.

- **Follow-up digging**: new findings pass program rules, then a lightweight model decides whether to investigate; if so, a background sub-agent looks for the cause and attaches it to the finding, or stays silent if nothing is found. "查原因" (find cause) can also be triggered manually.
- **Self-check**: every detector run is recorded (completed / skipped with reason / failed), and missed runs, repeated failures and data anomalies are flagged at the top of the panel, where the check can be re-run on the spot (the broker cash check reads again). Collapsed findings can still be expanded or restored the same day.
- **What happened after**: after the close, each finding gets its return 30 minutes later, at that day's close, the next day and 5 days later. The bottom of the panel summarizes, per finding type, the average return versus the market over the same span at the close, next day and 5 days, greying types with fewer than 10 findings; market-sentiment findings are about the market itself, so they show the market's own return next to the market after any trading day as a baseline.

<details>
<summary><b>Thresholds and setup</b></summary>

- ETF bursts and market sentiment are calibrated on history (each sentiment item fires about one to two days a month): the ETF burst per index on two years of 5-minute bars since late 2024 (multiples of 3–10, about two to three days a month per index), market sentiment on per-slot counts rebuilt from market-wide 5-minute bars since mid-2024 (ST, Beijing exchange and new listings excluded). Both state the change only.
- Market-sentiment thresholds: within 15 minutes, limit-downs up ≥ 15 / down ≥ 10, failed-limit rate up ≥ 20 / down ≥ 15 points, and among yesterday's 2+ day streaks ≥ 3 more falling over 7% / ≥ 3 more resealing after breaking / ≥ 2 more back above yesterday's close after falling over 7%; from 9:45, ≥ 50 limit-downs, a failed-limit rate ≥ 55% and yesterday's limit-ups averaging ≤ -1.5% are each recorded once a day.
- "What happened after" uses TDX 1-minute and daily bars, with the market as the average of the SSE A-share and SZSE composite indices; findings outside trading hours start from the close. Same-day findings of one type on one stock count once in the summary.
- Same-day new buys merge into one finding; limit closes distinguish one-price limits; each conclusion condition is recorded once; watchlist findings rank after holdings.
- Books drift and the settlement review need three commands in the local `config.py`: `watch_cash_cmd` prints a broker snapshot (available cash, optionally with positions); `watch_trades_cmd` and `watch_jgd_cmd` dry-run and apply the day's trades and settlement statements. Output formats are in `services/broker_sync.py`. Because they are executed, they are read only from the local config file and never stored in the database.

</details>

<h2 id="optional-integrations">Optional integrations</h2>

Everything below is optional. Without it, the related UI hides itself or explains what is missing, and everything else works as usual.

| Integration | What it adds | How to enable |
|---|---|---|
| [LLM](#llm) | Q&A agent, watcher follow-up, AI sentiment commentary and AI review | Environment variables or "LLM 配置" in settings |
| [TDX data source](#tdx-data-source) | Intraday, weekly / monthly K-lines, order book, tick trades | `TDX_BASE_URL` |
| [THS financial data](#ths-financial-data) | Primary source for the limit-up / limit-down pools | `HITHINK_FINANCE_API_KEY` in `.env` |
| [Feishu and exchanges](#notifications-and-exchanges) | Push briefings and price alerts; sync digital-asset positions | Settings page |
| [Knowledge Planet](#knowledge-planet) | Community opinion in Q&A | "知识星球" in settings |
| [Trading handbook](#trading-handbook) | Sources for discipline rules; handbook search in Q&A | Local Markdown file |
| [Rule library](#rule-library) | Rule and source search in Q&A | Local directory |
| [Extension data sources](#extension-data-sources-provider) | Data public endpoints lack (seat identities, key-monitoring list, etc.) | Install a provider package |
| [Analyzer plugins](#analyzer-plugins) | Your own models and pattern recognition on daily K-lines | Install an analyzer package |

If overseas endpoints (LLM APIs, exchanges, Yahoo) need a proxy, set it under "本地代理" in settings (auto-detection available); LLM requests can also have their own proxy in "LLM 配置" or via `LLM_PROXY`. Domestic data sources connect directly.

<h3 id="llm">LLM</h3>

Three protocols are supported: Anthropic Messages, OpenAI Responses and OpenAI Chat Completions, so official APIs and relay endpoints both work. It can also use the subscription of a Claude Code or Codex signed in on the same machine.

| Method | Configuration |
|---|---|
| Local Claude Code | `LLM_API_FORMAT=claude-code`; requests go out through the local interactive Claude Code under its own sign-in |
| Local Codex | `LLM_API_FORMAT=codex`; uses the local Codex's ChatGPT sign-in |
| Claude Code OAuth | Install and log in to the Claude Code CLI; credentials are read from the macOS keychain |
| Anthropic API key | `export ANTHROPIC_API_KEY=sk-ant-...` |
| Compatible endpoint / relay | `LLM_API_FORMAT` (`anthropic` / `openai-responses` / `openai-chat`), `LLM_BASE_URL`, `LLM_API_KEY`, and as needed `LLM_API_KEY_HEADER`, `LLM_API_KEY_PREFIX`, `LLM_MODEL_MAP` |

Every AI feature picks its model by tier only; `LLM_MODEL_MAP` or the settings page decides the actual model:

| Tier | Used for |
|---|---|
| `smart` | Ask the Market, sentiment / sector / portfolio readings |
| `balanced` | News, morning brief, fundamentals, multi-lens and other batch analysis |
| `fast` | Watcher dig triage |

These can also be set under "LLM 配置" in settings; precedence is environment variable > settings page > default.

<details>
<summary><b>Endpoints, tier defaults and the local-subscription bridges</b></summary>

**Endpoints**: the request URL is the base URL plus the protocol path (`/v1/messages`, `/v1/responses`, `/v1/chat/completions`); a base URL that already ends in `/v1` is not doubled. Both OpenAI protocols authenticate with `Authorization: Bearer` by default and fall back to `OPENAI_API_KEY` when `LLM_API_KEY` is unset. Web search is an Anthropic server tool and is only enabled on the official Anthropic endpoint and through local Claude Code; prompt caching and adaptive thinking are likewise official-endpoint only. Server overload (429 / 529) is retried with exponential backoff; timeouts are not retried.

**Unset tiers are filled in this order**, and the settings page shows each tier's actual model and where it came from:

1. Detection: on save, the models the current endpoint offers are listed (`/v1/models`; Codex reads its local model cache) and the result is persisted. When the base URL identifies a provider (OpenAI, DeepSeek, Qwen, Zhipu, Kimi, Gemini, xAI, OpenRouter), each tier gets the newest model of that provider's matching line, e.g. OpenAI astra / sol / luna, DeepSeek pro / flash, Qwen max / plus / flash; relays follow the family of whichever tier you filled.
2. Anthropic and local Claude Code use the defaults: Opus 5.5 / Sonnet 5.5 / Sonnet 5.5.
3. Without a model list, OpenAI, DeepSeek and Qwen fall back to built-in preset names (marked as possibly stale on the settings page); other endpoints reuse a filled tier.
4. If nothing fits, saving shows a warning and calls fail with a configuration error.

**Local Claude Code** (`services/cc_bridge`):

- Each conversation gets an interactive Claude Code process running in a pseudo-terminal. The system prompt goes in through `--system-prompt-file`; Claude Code's own tools are all turned off except web search (WebSearch). Messages are written into the prompt as a bracketed paste, then sent with Enter.
- The agent's tools are registered as a stdio MCP server. When Claude Code calls one, the MCP side holds the call and hands it back to the agent's own loop; the result releases it. Mid-answer additions, answer self-checks and sub-agent tool allowlists therefore work as before.
- Replies are read from the main request stream, copied by a preloaded script (`tap.js`, loaded through `BUN_OPTIONS=--preload`), so text streams as it is written. The session transcript is only used to confirm a message was sent and to catch API errors.
- When the history matches what a process has already handled, only the new part goes to that process: tool results release the held calls, and a new question is pasted in. Otherwise a new process starts with the whole history written as one message.
- Processes are reclaimed after 10 idle minutes, with at most 6 at once; one-shot calls (sentiment commentary, nightly consolidation and the like) run at most 3 at a time. All of them end with the server.
- Claude Code must be installed and signed in. The working directory is `~/.cache/licai/cc-bridge/work`; trust in it is confirmed automatically on the first run.

**Local Codex** (`services/llm_codex.py`):

- Requests go to the ChatGPT backend's `/codex/responses`, streamed and not stored. Top-level instructions are Codex's own system prompt (from `~/.codex/models_cache.json`), with the caller's system prompt as the first developer message. Headers carry Codex CLI's originator and User-Agent, and prompt caching is grouped by the `session-id` header.
- An access token about to expire is refreshed with the refresh token, and the new tokens are written back to `~/.codex/auth.json` for Codex to keep using. The write holds a file lock and first checks the file still holds the sign-in the refresh started from.
- The three tiers pick astra / sol / luna from the local model cache; a missing tier uses Codex's configured default model, or whatever `LLM_MODEL_MAP` names. Web search is not available.

</details>

<h3 id="tdx-data-source">TDX data source</h3>

Intraday charts, weekly / monthly K-lines, the order book and tick trades rely on a locally deployed TDX (Tongdaxin) market-data protocol server. [SnowWarri0r/tdx-api](https://github.com/SnowWarri0r/tdx-api) is recommended: it fixes market prefixes for some ETFs and the `kline-history` date range, and makes the port configurable. laicai always sends explicit `sh` / `sz` / `bj` prefixes, so upstream also works.

```bash
export TDX_BASE_URL=http://localhost:8080    # or tdx_base_url in config.py
```

The log line `TDX 数据源已启用` confirms the connection.

<h3 id="ths-financial-data">THS financial data</h3>

The limit-up, failed-limit-up, limit-down and previous-limit-up pools come first from the [THS (Tonghuashun) financial data service](https://github.com/HiThink-Tech/Financial-API); the sentiment gauge, the sentiment cycle and the watcher's market-sentiment detector all use them. Without a key, or when a request fails, each pool falls back to Eastmoney's limit-up pools with the same scope (ST excluded).

```bash
# .env (ignored by git)
HITHINK_FINANCE_API_KEY=your-api-key
```

THS limit-up rows carry no industry, so hot sectors fill it from the all-A industry table and group the rest by the first theme in the limit-up reason.

<h3 id="notifications-and-exchanges">Feishu notifications and exchange sync</h3>

- **Feishu**: enter the webhook under "飞书 Webhook URL" in settings. Close summaries, trade-plan hits and fundamental warnings are pushed there.
- **Exchange**: enter API key, secret and passphrase under "OKX API 凭证"; read-only permission is recommended. Spot and bot positions sync automatically; the server contains no order-placing code.

<h3 id="knowledge-planet">Knowledge Planet</h3>

Adds community opinion to the Q&A agent through three read-only tools: recent topics, keyword search, and attachment text (docx / pdf). It connects through Knowledge Planet's official MCP endpoint.

Setup: settings → "知识星球" → enter the official MCP endpoint URL → load your planets → select → save.

<details>
<summary><b>Access limits</b></summary>

- **Read-only allowlist**: only read tools are allowed; the generic API tool is limited to `GET` requests for file links.
- **Owner filter**: per planet, off by default.
- **No storage of source text**: content is passed to the model in memory only.
- **Attachments on demand**: read one at a time by `file_id`, size-capped, never bulk-downloaded.
- **Separate credibility tier**: tagged `[星球观点]` with author and date.
- The endpoint URL contains an API key, so it is stored only in the local database, displayed and logged in redacted form, and must be `https`.
- `services/mcp_http.py` is a minimal MCP streamable-HTTP client.

</details>

> Content rights and platform terms are between you and Knowledge Planet. Use your own account and follow each planet's rules.

<h3 id="trading-handbook">Trading handbook</h3>

Reads a local Markdown handbook (default `~/data/handbook.md`, override with `LICAI_HANDBOOK`) organized as chapter / section / rule; the format is documented in `services/trade_handbook.py`. The handbook is read locally and never shipped with the repository.

- **Discipline list**: rules on the list can cite handbook rules as their source.
- **Q&A agent**: adds `search_handbook`, which looks up rules by situation or keyword; results are tagged `[手册观点]`, and rules tied to a past regulation are labeled as such.

Without the file both work as before.

<h3 id="rule-library">Rule library</h3>

Reads a local rule-library directory (default `~/data/rule-library`, override with `LICAI_RULE_LIBRARY`) and adds two Q&A tools: `search_rule_library` looks up rules and topic cards by situation or keyword, and `search_rule_notes` searches or reads the source articles behind them. Results are tagged `[规则库]` and `[规则库原文]`. The library is read locally and never shipped with the repository; without the directory neither tool appears.

<details>
<summary><b>Directory contents, my rules and evidence rechecks</b></summary>

All three parts of the library are optional; field formats are documented in `services/rule_library.py`:

- `rules.json`: rules grouped by trading style (limit-up chasing / swing / dip buying / review / general), each with category, title, text, timing, confidence and tags;
- `themes.json`: topic cards with premises, invalidation conditions and recent changes;
- `notes.sqlite`: the source articles behind the rules, with an FTS5 full-text index.

Two more optional directories use the same `rules.json` format and live apart from the library, so re-syncing the library leaves them untouched:

- **My rules** (default `~/data/rule-library-mine`, env `LICAI_RULE_LIBRARY_MINE`): playbook rules the user wrote. Ranked slightly higher in search, always returned alongside search results, and applied first when discussing entries, exits and sizing.
- **External research** (default `~/data/rule-library-ext`, env `LICAI_RULE_LIBRARY_EXT`): rules distilled from third-party empirical studies and research articles, with source and sample definition; no ranking boost.

Entries in either directory may carry `evidence`: the conclusion and key figures, the data cutoff `as_of`, the sample window, a falsification condition, and an optional recheck spec (backtest script, metric and original value). `python scripts/rule_recheck.py` counts only events after the cutoff, reruns the backtest and appends the result to the recheck history without touching the original evidence; it compares direction with the original and reports consistent, weaker, reversed, diverged or insufficient sample. The agent cites the cutoff date and the latest out-of-sample result alongside the evidence.

</details>

<h3 id="extension-data-sources-provider">Extension data sources (provider)</h3>

All built-in data sources are public endpoints that need no account. Several kinds of data are only available from commercial terminals and require your own credentials:

| Data | What public sources cover |
|---|---|
| Identity labels for dragon-tiger seats (known traders, quant channels) | Eastmoney gives branch names only; `data/seat_names.json` fills part of the gap |
| Sector-level call-auction events | Order-book events cover stock-level auction events only |
| Quarterly institutional sector changes | Institutional dragon-tiger seats reflect short-term trading only |
| Limit-up history beyond three weeks | Eastmoney's limit-up pool covers about three weeks |
| Exchange key-monitoring list | Exchanges disclose it piecemeal in stock announcements, with no consolidated list |
| Intraday text commentary (what is moving and which stocks; included in the Q&A news and per-stock news tools) | Public newsflashes focus on macro, policy and company announcements and rarely describe intraday moves line by line |

This repository defines the protocol only (`services/providers/base.py`) and ships no implementation. A package implementing it must be explicitly selected in settings after installation:

```bash
pip install -e /path/to/your-provider
# select it under "扩展数据源" in settings, or:
export MARKET_PROVIDER='mypkg.myprovider:Provider'
```

Packages registered in the `licai.providers` entry-point group appear as candidates in settings; listing them reads packaging metadata only and does not import package code. Protocol, capability list and a minimal example are in [docs/providers.md](docs/providers.md).

> Credentials and terms of service are between you and the data provider; judge compliance yourself.

<h3 id="analyzer-plugins">Analyzer plugins</h3>

Providers add data; analyzers add a computation layer on top of daily K-lines. Your own price-volume models, pattern recognition or risk scoring can be packaged as plugins.

| | provider | analyzer |
|---|---|---|
| Purpose | Add a data source | Compute on daily K-lines |
| Active at once | One | Any number |
| Entry-point group | `licai.providers` | `licai.analyzers` |

```bash
pip install -e /path/to/your-analyzer   # register in the licai.analyzers entry-point group; restart to load
export LICAI_ANALYZERS=off              # disable all analyzers, for troubleshooting
```

A plugin declares `name`, `display_name`, `min_bars` and optionally `context_symbols` (index K-lines it needs); `analyze(code, bars, stock_name, live_last, context)` returns a generic display structure (chips, items, timeline, status line and footnotes). Optional interfaces:

- `review_points` / `review_catalog`: historical verdicts and comparison statistics for [entry review](#entry-review).
- `risk_flags`: data for the watcher's red-flag detector.
- `verdicts`: a combined reading per stock (label, basis, optional risk ratio), shown in the rule monitor, review panorama and trade plans; the Q&A agent can read it with `get_rule_lights` along with the rule lights. The plugin owns the content; the app only displays it.
- `watch_events`: thresholds and historical statistics for the watcher's close events and VWAP break, and per-rule statistics for the rule monitor.
- Daily lists: one of the sources of the Scope column in the [review panorama](#review-panorama).

The full contract is in the module docstring of `services/analyzers.py`. A failing plugin affects only itself; with no plugins installed, the related UI does not appear.

## Tech stack

- **Backend**: FastAPI, SQLite, akshare, and public endpoints from Sina, Eastmoney, Tonghuashun, Tencent, Yahoo and SEC EDGAR.
- **LLM**: Anthropic Messages API, tool-calling agent with SSE streaming.
- **Frontend**: React, Vite, Tailwind CSS, installable as a PWA.
- **Optional dependencies**: pypdf and python-docx (only for Knowledge Planet attachment text).

The frontend build lives in `static/` and takes effect immediately after rebuilding. Open pages compare their bundle with `/api/app-version` and show a refresh prompt when they differ.

**Security**: data-changing requests are accepted only from the app's own pages; HTTP and WebSocket requests both validate the Host header against DNS rebinding.

## Project layout

<details>
<summary><b>Directory overview</b></summary>

```
licai/
├── api/                    # FastAPI routes (holdings, external assets, market, Q&A, settings, brokers)
├── services/
│   ├── stock_agent         # Q&A agent: tool definitions and tool-calling loop
│   ├── agent_tasks         # sub-agents and scheduled tasks
│   ├── ask_runs            # server-side lifecycle and event persistence of a Q&A turn
│   ├── agent_guides        # answer guides loaded on demand
│   ├── answer_guard        # deterministic pre-answer checks
│   ├── rule_forge          # drafting reading rules from user corrections
│   ├── user_memory         # user memory
│   ├── ask_recall          # past Q&A recall
│   ├── memory_dream        # nightly memory consolidation
│   ├── stock_notes         # per-stock notes
│   ├── ask_evidence        # evidence strip under answers
│   ├── note_checks         # structured conditions on note conclusions
│   ├── watcher             # watcher detectors
│   ├── watch_dig           # watcher follow-up digging
│   ├── watch_health        # watcher self-check
│   ├── broker_sync         # ledger vs broker (snapshot, day trades, settlement statements)
│   ├── position_ledger     # total cost incl. commission, stamp duty, transfer fee
│   ├── trade_fills         # fill merging
│   ├── exposure            # look-through exposure (with as_of)
│   ├── portfolio_risk      # portfolio volatility
│   ├── portfolio_curve     # TWR curve, drawdown, correlation, daily snapshots
│   ├── fund_proxy          # OTC fund top-10 estimate
│   ├── fund_nav_model      # OTC fund regression estimate
│   ├── trade_plan          # trade plans
│   ├── watchlist           # watchlist (groups, batch-add parsing)
│   ├── concept_tags        # concept tag cleaning and synonym merging
│   ├── concept_trend       # concept turnover-share trends (coverage-gated)
│   ├── stock_changes       # order-book event parsing
│   ├── lhb_detail          # dragon-tiger seats, profiles and tracking
│   ├── sentiment_history   # sentiment cycle archive
│   ├── sector_share        # sector turnover-share archive
│   ├── etf_xray            # ETF theme X-ray
│   ├── discipline          # discipline list and per-trade checks
│   ├── entry_review        # entry review
│   ├── period_review       # period review
│   ├── abnormal_move       # abnormal-move deviation
│   ├── topbottom           # top-bottom line position
│   ├── etf_burst           # broad ETF intraday volume burst
│   ├── rule_watch          # rule monitor board (stock lights, market levels, post-close scan)
│   ├── after_hours         # after-hours fixed-price trading scan
│   ├── market_ebb          # intraday sentiment frames (ebb and recovery, levels, sector rotation)
│   ├── watch_outcome       # what happened after watcher findings
│   ├── limit_pools         # limit-up / failed / limit-down pools (THS first, Eastmoney fallback)
│   ├── key_monitor         # exchange key-monitoring list
│   ├── live_feed           # intraday text commentary (extension source)
│   ├── popularity          # multi-source popularity and 30-minute rank changes
│   ├── rule_library        # trading rule library (incl. my rules, external research)
│   ├── panic_index         # panic-exit index
│   ├── exright             # ex-rights restoration
│   ├── eod_summary         # close summary
│   ├── event_calendar      # event calendar
│   ├── market_data         # market data
│   ├── external_assets     # funds, HK/US stocks, digital assets, futures quotes
│   ├── llm_client          # LLM client (multiple endpoints)
│   ├── llm_codex           # calls through the local Codex's ChatGPT sign-in
│   ├── llm_models          # provider detection and per-tier defaults
│   ├── cc_bridge/          # calls through the local interactive Claude Code (pty + MCP tool handoff)
│   ├── proxy_config        # network proxy
│   ├── origin_guard        # origin and Host validation
│   ├── mcp_http            # minimal MCP client
│   ├── zsxq_client         # read-only Knowledge Planet access
│   ├── analyzers           # analyzer loading and contract
│   └── providers/          # extension data-source protocol (no implementations)
├── evals/                  # Q&A regression evals
├── frontend/               # React + Vite
├── scripts/                # demo data, reading rules, tool gaps, rule evidence rechecks, etc.
├── docs/                   # data-source notes, provider protocol, screenshots
├── config.example.py       # config template
├── database.py             # SQLite schema and data access
└── run.py                  # server entry point
```

</details>

## Contributing

Issues and PRs are welcome. Numbers that disagree with your broker app and small usability problems are often more valuable than new features; please include reproduction steps and the values you saw.

**Development**

Set up as in [Quick start](#quick-start). Use demo data during development and rebuild after frontend changes:

```bash
python scripts/seed_demo.py --use
cd frontend && npm run build
```

Restart `run.py` after Python changes.

**Tests**

```bash
python -m pytest tests/ -q      # backend
cd frontend && npm test         # frontend
```

Both suites run offline in a few seconds; please make sure they pass before opening a PR. Frontend tests cover the pure-function layer (fees, fund classification, exchange vs OTC detection, overlap thresholds, portfolio aggregation and daily P&L); UI interactions still need checking in a browser.

**Conventions**

- Comments explain why, not what; update module docstrings when the logic they describe changes.
- Tests must be verifiable in reverse: reverting the fix should make them fail.
- When adding or changing a data source, cross-check it against a second source and record it in the [data-source notes](docs/data-source-notes.md).
- Statistics based on local caches must report coverage and gate on it, marking themselves unavailable when coverage is insufficient.
- Include screenshots for UI changes.
- Never commit `portfolio.db`, backups or local config.
- User-facing text, prompts and indicator explanations give objective information only; see [Scope and disclaimer](#scope-and-disclaimer).

**Areas to contribute**

- Broker statement import (order contract numbers allow exact fill merging)
- Portfolio metrics (Sharpe ratio, drawdown decomposition, etc.)
- Internationalization and wider market coverage
- Data-convention corrections

## Scope and disclaimer

- This project is a read-only personal asset dashboard. It only displays and analyzes data from the user's own accounts and provides no trade execution, exchange, matching, managed investing or referral features.
- The digital-asset module reads balances and history from the user's own account through a read-only API key only; the server has no order-placing code path (see the module docstring of `services/okx_client.py`).
- All output is objective information and structural description and does not constitute investment advice. Digital-asset business activities are illegal financial activities in mainland China, and personal investment risk is borne by the user; using this tool does not change that legal status.

## Privacy

- All data is stored in local SQLite and never uploaded.
- Public quotes need no account; exchange, LLM and Feishu credentials are stored in the local database.
- `portfolio.db` is in `.gitignore`.
- `backups/` keeps daily backups for the last 30 days.

## Known limitations

- Some Eastmoney endpoints are rate-limited or unreachable on certain networks; Tonghuashun, Sina and Tencent serve as fallbacks, and some modules may be empty while limits last.
- The LibreSSL in macOS's bundled Python 3.9 has unstable TLS handshakes with some endpoints; a curl subprocess is used as a fallback.
- Free data sources have misaligned fields, inconsistent units and discontinued symbols; see the [data-source notes](docs/data-source-notes.md).
- Overseas endpoints (LLM APIs, exchanges, Yahoo) may require your own network setup.

## License

[GNU AGPL-3.0](./LICENSE)

laicai is a complete application rather than a library; AGPL requires modified versions offered as a network service to be open-sourced as well. Self-hosting and personal modification are unrestricted.

## Star History

![Star History Chart](docs/star-history.svg)

> The star history chart is generated daily by a [GitHub Action](.github/workflows/star-chart.yml) in this repository, with no third-party service.
