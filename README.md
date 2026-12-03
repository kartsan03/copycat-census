# Copycat Census

A daily count of lookalike Solana tokens of well-known coins, who launches them, and what their first buyers kept.

<!-- BADGES: tests (CI) and "data as of" go here after publishing. -->

## What I found

<!-- FILL after the snapshot review: three dated findings from CLAIMS.md, each with its basis in one clause, a link
to its page on the live site and its claim id. 1 = H1 + H2 (other-chain coins copied, the wallets behind them);
2 = H4 (trend bursts); 3 = H5 + H6 (buyers' USD with no sells seen, per tier, with coverage). -->

1. **Other-chain coins, copied on Solana.** [H1, H2]
2. **Copies pile up when a name trends.** [H4]
3. **What first buyers kept.** [H5, H6]

Every number above is recomputed by one command from the committed table (see "Check it yourself").

## See it live

<!-- FILL: live URL, then 2-4 screenshots: home, a name page, the creators dossier, the check page on a phone. -->

## Check it yourself

No key and no network needed:

```sh
python3 -m census.recheck
```

It reads `data/derived/copies.csv` (one derived row per copy), `data/derived/anchors.csv` and `labels/pairs.csv`,
recomputes every headline with the functions named in [CLAIMS.md](CLAIMS.md), and prints `PASS <id> <value>` per
claim, or `FAIL` with the expected and actual value (exit code 1). CI runs it on every push.

With a CoinGecko key in the environment, it also re-pulls a seeded random sample of measured copies (trades of the
48-hour window and, for pump.fun mints, the creator from the chain) and lists every difference:

```sh
python3 -m census.recheck --live 5 --seed 0
```

Tests: `python3 -m unittest discover -s tests` (Python) and `node --test tests/*.js` (browser code and the wallet
function). No packages are installed for either.

## How the CoinGecko API is used

| Endpoint | What I take from it | Where it shows |
|---|---|---|
| `/coins/list?include_platform=true` | Which coins CoinGecko lists, and their Solana addresses | Listed mints are never counted; "coins CoinGecko lists with no Solana address" |
| `/search/trending` | Trending coins, recorded every hour | New names to follow; the start of a trend for the before/after rate |
| `/onchain/networks/solana/trending_pools` | Trending Solana pools with their base tokens, recorded every hour | New names that trend only as a pool |
| `/onchain/search/pools?query=<ticker>&network=solana` | Every pool whose token carries the ticker, up to 10 pages | The copies: mint, name and launch time (earliest pool found) |
| `/onchain/networks/solana/tokens/{mint}` | The token's CoinGecko coin id | A token that is the coin itself is set aside |
| `/onchain/networks/solana/tokens/{mint}/trades/range` | Trades in the first 48 hours after launch | Buyers, sells, USD kept, the "no sells seen" flag |

A ledger counts every request per UTC day. The daily run stops at 5,900, so the hourly recorder (about 48 calls)
always fits under 6,000 a day. A copy's closed window and its
known creator are stored and never fetched again, so each day's calls go to new copies and newly closed windows.
<!-- FILL: calls per day from data/cache/cg-calls-<date>.json for the last days. -->

## How Solana is used

In the daily run, over public Solana RPC with no key:

- **Creator.** For pump.fun mints, the creator stored in the token's bonding-curve account (bytes 49–81). For other
  mints, the fee payer of the oldest transaction found for the mint (`getSignaturesForAddress`, then
  `getTransaction`). When the fee payer differs from the curve creator, it is kept as "launched via".
- **Launch services.** One page of each creator's signatures gives its transactions per day. Wallets at 500 or more a
  day are listed apart as high-volume launchers (likely services) and never counted as repeat creators.
- **Mint facts.** `getMultipleAccounts` (100 mints a call) reads each copy's mint once: its token program, the
  Token-2022 transfer fee in effect and whether a permanent delegate is set. A fee or a delegate shows as a flag on
  the name page; both are facts about the token, not about who launched it.

In the browser (the check page):

- **Verify a creator.** The page derives the bonding-curve address itself (SHA-256, ed25519 curve test, program
  address), reads the account from a public RPC node and shows its creator next to mine, with the creation
  transaction on Solscan.
- **Copies in my wallet.** Paste an address, or connect Phantom or Solflare for the public key only (the page never
  asks to sign anything). A small read-only function, `site/api/holdings.js`, asks Solana for the wallet's token
  accounts under both token programs; it holds no key and makes no other call. The page intersects the mints with
  the copy index. With your own RPC URL, the browser asks that node directly instead.

## Method in short

- **Names.** Each day, up to 10 trending searches and 10 trending Solana pools, plus 14 fixed big names from other
  chains ([labels/fixed_anchors.csv](labels/fixed_anchors.csv)). A name stays once selected. Majors and
  stablecoins are skipped.
- **Copy.** An unlisted Solana token with exactly the coin's ticker after normalising (lower case, ASCII letters and
  digits only). Set aside: mints CoinGecko lists for the coin, the coin's own CoinGecko identity, overrides in
  [labels/known_official.csv](labels/known_official.csv), bridged or wrapped versions by name, and the token that
  itself trended under that name.
- **Two tiers.** Lookalike: the token's name is the coin's name or ticker (a trailing "token", "coin" or "official"
  is ignored). Ticker share: same ticker, another name. The headlines use lookalikes.
- **Window.** The first 48 hours after launch, measured only once it has closed and every trade page was read.
- **Labelled set.** 220 copy candidates labelled against a written rubric ([labels/RUBRIC.md](labels/RUBRIC.md)),
  with the evidence for each label in [labels/pairs.csv](labels/pairs.csv) and the sampling in
  [labels/SAMPLE.md](labels/SAMPLE.md). An independent second pass over 44 of them agreed on 42. Precision:
  lookalike 88 of 90, ticker share 53 of 90. Recall: 141 of 141 labelled copies were found, within what the
  ticker search returns (not a count of every copy on Solana). 8 candidates are the coin under another ticker: outside
  the census and not scored.

## What is measured and what is assumed

- **Launch time** is the earliest pool creation found. The mint can be older.
- **Counts are floors.** Search returns at most 10 pages per name, and most big names hit that limit. It also does
  not return the same pools every day: of the 2,314 copies in the 2 December table, 998 were missing from the
  3 December one (the same search no longer returned 992; 6 had been set aside as official). So every copy is
  followed by its address once a search has found it, and stays counted; copies.csv says when it was first seen and
  whether that day's search still returned it. Copies that dropped out before a name was first searched are missed.
- **Trend** counts only copies a search saw within 26 hours of launch, so copies launched before and after a name
  starts trending had the same time to drop out of search. The before window starts 26 hours before the name's first
  search, and a name counts only with at least 24 hours watched on each side.
- **Buyers** are wallets that bought in the first 48 hours, excluding the creator and the launch service.
- **USD kept** sums the buys of buyers who sold nothing in that window. It is money put in and not taken out within
  48 hours, not a loss and not a current balance. It is too high when a buyer sold on a venue the trade feed does
  not cover, moved the tokens and sold from another wallet, or is the creator under another address. It is too low
  when a buy has no USD amount. Only buys paid in SOL, USDC, USDT or USD1 carry a USD amount, so a pool quoted in a
  thinly traded token cannot inflate the sum. Windows that are open, partly paged or failed are unknown, never zero.
  The part kept by wallets whose first buy came in the launch second (the same second as the first pool) is reported
  apart: such a buy is placed together with the launch or ahead of everyone else, so it is not a typical later buyer.
- **"No sells seen in the first 48 h"** needs a closed, fully paged window, a known creator, at least five buys by
  others and zero sells. It does not test whether selling is possible.
- **Labels are mine.** Tier, coverage, creator role and the flags are this project's own labels, computed from
  CoinGecko and Solana data. None of them is a CoinGecko field.
- **Creators** from a fee payer are a proxy: a fee payer can be a launch tool or a sponsor. Shared wallets show
  shared launches, not shared owners.
- **Wallets** are shown with counts and roles only. Nothing here says why anyone launched a token.
- **The wallet check** sees current non-zero balances only; sold or closed positions do not show.

## Run it

Python 3.11 standard library only; Node 18 or newer for the JavaScript tests.

Copy [.env.example](.env.example) to a private file **outside the checkout**, fill in `COINGECKO_API_KEY`, and load
it into the shell. The code reads the environment only, never a file, and keeps the key out of URLs, logs and
outputs.

```sh
set -a; . /path/outside/the/repo/private.env; set +a
DAY=$(date -u +%F)
python3 -m census.fetch --out "data/snapshots/$DAY"                    # names, copies, creators, closed windows
python3 -m census.render --snapshot "data/snapshots/$DAY" --out site   # static site, cards, badges
python3 -m census.derived --snapshot "data/snapshots/$DAY" --out data/derived
python3 -m census.derived --claims CLAIMS.md
python3 -m census.trending                                             # hourly, from cron
```

Preview with `python3 -m http.server 8000 --directory site`. A plain static server has no function, so there the
wallet check asks for your own RPC URL; everything else works. On Vercel, `site/` deploys as is and
`site/api/holdings.js` runs as the one function.

Offline demo with invented data, marked "Synthetic demo" on every page:

```sh
python3 -m census.fetch --demo --out data/snapshots/demo
python3 -m census.render --snapshot data/snapshots/demo --out /tmp/site_demo
```

## Data terms and attribution

Raw API responses stay in gitignored folders (`data/cache`, `data/snapshots`, `data/trending`, `data/store`). The
repository and the site carry derived per-copy rows, counts, sums and links only: no prices, no trade rows, no pool
lists.

Every page, card and badge says "Data powered by CoinGecko" and "On-chain data powered by GeckoTerminal", each with
its logo. Fonts: Space Grotesk and Space Mono (SIL Open Font License), shipped with the site.

## Repository

```
census/          pipeline: fetch, classify, metrics, trend, store, render, derived, recheck
census/static/   browser code (check page, Solana helpers) and api/holdings.js
labels/          fixed names, known official mints, labelled pairs, rubric, sampling
data/derived/    the committed per-copy and per-name tables behind every claim
tests/           Python and JavaScript tests
CLAIMS.md        each headline, its file, its function and the count it rests on
```

## Built during the hackathon

Everything here was made for the Long Tail hackathon (CoinGecko x Superteam, Analytics track), which opened on
1 December 2026. The first commit is from 2 December 2026, and the commit history shows the work.
