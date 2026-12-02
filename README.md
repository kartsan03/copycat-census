# Copycat Census

I count lookalike Solana tokens for trending names and trace the repeat fee payers behind them, using CoinGecko discovery and on-chain trades.

I built this first working slice for the Long Tail hackathon’s Analytics track in December 2026. It is a Python pipeline that produces derived JSON, static HTML and shareable SVG cards. There is no server application or build step.

## Findings — live run pending

I will fill these slots from the first reviewed live snapshot:

- **Repeat creators:** [wallets spanning multiple names; pending]
- **Copies observed:** [names, counts and search coverage; pending]
- **Stuck-buyer exposure:** [USD, complete-window coverage and unknown creators; pending]
- **Rule audit:** [labelled sample size, precision and recall; pending]

The offline demo is entirely invented and visibly labelled **SYNTHETIC DEMO** on every page and image. Its numbers are not findings. I do not label a token a scam or infer intent from a shared symbol.

## Setup

I use Python 3.11 and its standard library only. There are no packages to install. The daily-call ledger uses POSIX file locking (Linux/macOS).

A live run needs a CoinGecko Pro API key with access to the on-chain trade-range endpoints. The hackathon offers Analyst access; historical availability still needs a live check. Without a key, the offline demo exercises fetch → label → render.

[.env.example](.env.example) lists `COINGECKO_API_KEY` and `SOLANA_RPC_URL`. I copy it to a private file **outside the checkout**, fill it locally, and load it into the shell:

```sh
set -a
. /absolute/path/to/private.env
set +a
```

The program reads environment variables; it does not automatically load `.env`. I leave `SOLANA_RPC_URL` unset to use public Solana mainnet, or supply an archival RPC provider. Keys stay in request headers, never in URLs, logs or snapshots. The RPC URL can contain provider credentials and is never printed. Private caches, local snapshots and rendered `site/` output are gitignored.

## Run the offline example

From the repository root:

```sh
python3 -m census.fetch --demo --out data/snapshots/demo
python3 -m census.labels --snapshot data/snapshots/demo --out data/snapshots/demo/pairs.csv
python3 -m census.render --snapshot data/snapshots/demo --pairs data/snapshots/demo/pairs.csv --out site
python3 -m http.server 8000 --directory site
```

I open `http://localhost:8000`. The demo makes zero network requests, uses a fixed synthetic date, and has two invented names with a shared fee payer. Explorer links in the demo use invented addresses. HTML uses system serif and sans fonts, with no external assets required.

## Run a daily census

After loading credentials:

```sh
DAY=$(date -u +%F)
python3 -m census.fetch --out "data/snapshots/$DAY" --anchors 20 --fixed labels/fixed_anchors.csv --store data/store --daily-cap 6000
python3 -m census.labels --snapshot "data/snapshots/$DAY"
python3 -m census.render --snapshot "data/snapshots/$DAY" --out site
python3 -m http.server 8000 --directory site
```

I run one fetch process at a time. Defaults: 10 anchors, up to 10 search pages/name, 20 trade pages/mint at 300 trades/page, 5 signature pages/mint at 1,000 signatures/page, and 4,000 CoinGecko request attempts/day. I can set `--search-pages`, `--trade-pages`, `--rpc-pages`, `--daily-cap` and `--cache` explicitly.

CoinGecko is paced at ≤4 requests/s and RPC at ≤2 requests/s per process. Failed requests count toward the persistent daily CoinGecko cap, including retries. The cap applies to runs sharing `data/cache`; I keep that directory between runs. Successful responses are cached by URL/body hash for the UTC day, so the main coins list is reused that day. 429 and server errors back off. The cap stops acquisition cleanly and writes a partial snapshot rather than discarding already discovered pairs. Exit status zero means a snapshot was written; I check its `status`, warnings and per-row coverage before publishing. Failed or young trade windows never become headline dollar zeroes.

The output is `<snapshot-dir>/snapshot.json`: anchors, deduplicated classified mints, pool links, derived metrics, coverage, repeat creators and audit results. No raw API responses are published. Raw responses live only in the private ignored cache. The renderer writes:

- `index.html`, `rank-stuck.html`, `rank-creators.html`: name rankings, with creator overlap leading the story.
- `names/<symbol>.html`: copy metrics, daily launches, official/near matches and explorer links.
- `creators.html`: fee payers spanning multiple names, linked to the underlying mints.
- `method.html`: selection rules, limits, coverage and the hand-label audit.
- `cards/<symbol>.svg`: seven-day copy count and stuck USD from the same cohort, with coverage and attribution inside the image.

## How Coingecko API is used

I call `https://pro-api.coingecko.com/api/v3` server-side with the `x-cg-pro-api-key` header.

| Endpoint | What it drives |
| --- | --- |
| `/search/trending?show_max=coins` | Initial anchor names and symbols from trending searches. |
| `/onchain/networks/solana/trending_pools?include=base_token` | Additional Solana anchors from included base-token metadata; deduplicated by normalized symbol. |
| `/coins/list?include_platform=true` | Daily set of CoinGecko-listed Solana mint addresses; official-token exclusion and anchor identities. |
| `/onchain/search/pools?query=<symbol>&network=solana&include=base_token&page=1..10` | Same-symbol candidate mints, near matches, pool links and earliest observed pool creation times. |
| `/onchain/networks/solana/tokens/{mint}/trades/range?from=<ISO>&to=<ISO>&per_page=300` | Trades in each copy’s first observed 48 hours; `meta.next_cursor` is sent as `cursor` until exhausted or capped. Windows are ≤30 days and `to` is clamped to the snapshot time. |
| `/onchain/networks/solana/tokens/{mint}` | Token identity cross-check; an exact anchor CoinGecko identity is official, while other IDs remain available for review. |

CoinGecko data determines the universe, official exclusions, launch cohorts and all trade-derived metrics. It is central to the result.

## How Solana is used

I use real Solana pool/mint addresses and token trades. I page `getSignaturesForAddress` on each candidate mint, then call `getTransaction` with `maxSupportedTransactionVersion: 0` for its oldest available successful transaction. The first transaction account is the fee payer, used as a **creator proxy**. Capped history, missing transactions and unsupported versions become **unknown**, with retries on RPC errors. A provider’s archival truncation can still obscure the actual first transaction.

I connect known fee payers across distinct anchor names. A shared launch service or sponsor can pay for unrelated launches; overlap is evidence to inspect, not proof of common ownership. Name and creator pages link to GeckoTerminal pools, Solscan tokens and Solscan accounts. There are no signatures or payments to initiate in this slice.

## Method and hand labels

I normalize symbols to lowercase ASCII alphanumerics. A fixed, published list of majors and stablecoins is skipped. Trending searches come first, then additional Solana pool symbols; `--anchors` selects the first N unique normalized names. An unlisted trending pool does not make its own mint official.

A **copy** is an exact normalized symbol match whose mint is absent from the Solana CoinGecko list and does not have the anchor coin’s own identified Solana address. A symbol containing the anchor is a **near** match, retained separately and excluded from headline copy counts. Pool search can miss tokens, so these are observed minima. Several pools of one mint count once, using the earliest returned pool date as the launch proxy.

I edit [labels/known_official.csv](labels/known_official.csv) to exclude verified bridges or official tokens missing from the list. Its columns are `anchor,mint,note`; `*` applies to every name. Mint addresses are case-sensitive. The file starts empty: no unverified bridge assumption is baked in.

`python3 -m census.labels --snapshot <dir>` lists candidates and appends missing pairs to [labels/pairs.csv](labels/pairs.csv), preserving existing labels and notes. I fill the label with `copy`, `official`, `namesake` or `unsure`; blank is pending. These audit labels do not silently change the auto rule. Verified official overrides belong in `known_official.csv` and require refetching from cache to reclassify.

I render again after editing pairs; `--pairs <csv>` can select another audit file. The method page recalculates precision and recall without network access. Copy is positive; official/namesake are negative; unsure/blank are excluded. Recall is measured **only on labelled retrieved candidates**, including near matches labelled copy. Pairs absent from the snapshot are reported separately. It is not global discovery recall or a claimed held-out evaluation. With no labels, both scores are “not measured”. I plan to label about 200 pairs before reporting precision publicly.

For each copy I count unique wallets, buy/sell trades and **stuck buyers**: wallets that bought and never sold during the first observed 48 hours, excluding the known fee payer. Any sell removes the wallet, even a partial sale. Token addresses determine direction where available; trade IDs remove duplicates. Stuck USD sums those wallets’ reported USD buys. Missing valid USD amounts are omitted and counted on the method page.

I describe this as a lower-bound loss **proxy** for the observed no-sell wallets within the window, not a guaranteed economic loss bound. Holdings may retain value or move elsewhere; actual losses cannot be inferred. Creator-run wallets and bots make the wallet count an upper bound on “victims”, not a verified number of people. I do not sum raw buy/sell churn as loss.

The **honeypot flag** means ≥5 non-creator buys and zero non-creator sells in a complete 48-hour window with a known creator. It is a buy-only signal, not proof that selling is impossible. Incomplete windows or unknown creators get an unknown flag. Headline USD sums only complete, mature windows; cards show how many recent copies contributed. Seven-day counts use earliest observed pool dates within seven days before the snapshot.

## Limits and live checks

- Trending selection and pool search are bounded and biased toward discoverable tokens; old, dead or unindexed pools may be missing. Same symbol can mean an unrelated namesake.
- The earliest observed pool can be later than mint creation or an earlier pool. First-48-hour metrics therefore use a proxy window.
- Trades can omit venues or transfers; wallet fields can identify routers. USD values may be anomalous. Creator-controlled buyers beyond the known fee payer remain included.
- Cursor caps and the daily budget can leave windows incomplete. Young copies are provisional. A mature window with no returned trades is zero observed activity, not proof of no off-API activity.
- Public RPC history and transaction-version support need a live check. Unsupported version 1 transactions remain unknown because this slice requests version 0.
- Endpoint access, `cursor` pagination, historical depth and the API’s first-window coverage need coordinator verification with the real key. No network calls were made during implementation.
- The CoinGecko brand logo slot is intentional; I need to insert an approved Brand Kit asset before submission. Attribution already appears on every page and inside every SVG.

## Tests

```sh
cd /opt/de_lab/long_tail/repos/copycat-census
python3 -m unittest discover -s tests -v
```

The suite uses tiny synthetic CoinGecko-shaped fixtures and fake HTTP openers. It covers classification, official overrides, first-window metrics, creator exclusion, repeat creators, pagination, retries, pacing, persistent quotas, future-end clamping, key redaction, labels, HTML links/escaping, SVG validity and the offline command flow. Tests use `tempfile.TemporaryDirectory` and make no network calls.

## Screenshots and submission slots

I will add three screenshots from a reviewed live run:

1. Index: repeat creator finding and name rankings. **[pending]**
2. Name page: copy table, trade coverage and share card. **[pending]**
3. Creator page and method audit: overlap evidence and precision/recall. **[pending]**

Live demo: **[pending]** · Public repository: **[pending]** · Demo video (≤3 minutes): **[pending]**

[CoinGecko API / brand logo slot](https://www.coingecko.com/en/api)

Data provided by CoinGecko

On-chain data provided by GeckoTerminal
