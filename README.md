# Copycat Census

**On 6 December 2026, 1,162 lookalike tokens on Solana listed the real coin's own website, X account or Telegram,
among them 71 copies of Stellar (XLM) and 63 of Hedera (HBAR). Only 4 of the 1,162 had a GT Score of 75, the bar of
CoinGecko's `good_gt_score` filter, but neither did 20 of the 36 real Solana tokens of these names: the score rates a
token, it does not say which token is the coin.**

![The site in 12 seconds: the home page, one copy's evidence, and its creator read live on Solana](docs/loop.gif)

A daily count of lookalike Solana tokens of well-known coins: which of them list the real coin's links, who launches
them, and how much their first buyers put in. Every copy is in a versioned daily feed
([docs/FEED.md](docs/FEED.md): one row per mint with its evidence, daily added/removed/changed lists, corrections, and
each day's file hash chained to the day before) that a wallet or an indexer can load as it is; the copies that list
a coin's own links are also a short list ([CSV](data/derived/coin_links.csv), [JSON](data/derived/coin_links.json)).
A lookalike is a Solana token with a coin's name or ticker at an address CoinGecko does not list for that coin. That
is a mismatch with CoinGecko's registry: it does not prove the coin's issuer did not make it, and it is not a verdict
on who made it or why.

A ticker match shows that a name is reused. This census also finds the copies that carry the real coin's own links,
counts them across all 3,915 lookalikes read, and follows the buyers' money: what they paid, where the tokens went,
and, for the largest cases, who funded the buyers. Each copy on a name page links to a live check of its creator on
Solana.

## Check it in 30 seconds

From a clone of this repository, with no key and no packages. Each command exits `0` when the check passes and
`1` when it does not:

```sh
python3 -m census.recheck              # every headline number, recomputed from the committed tables
python3 -c "import hashlib,json,sys; l=json.load(open('data/feed/v1/latest.json')); sys.exit(hashlib.sha256(open('data/feed/v1/full.json','rb').read()).hexdigest() != l['sha256'])"
python3 -m census.commit verify        # the feed hashes written to Solana in Memo transactions (public RPC)
```

The same feed check against the published site:

```sh
curl -fsS https://YOUR-HOST/data/feed/v1/latest.json -o latest.json && curl -fsS https://YOUR-HOST/data/feed/v1/full.json -o full.json
python3 -c "import hashlib,json,sys; sys.exit(hashlib.sha256(open('full.json','rb').read()).hexdigest() != json.load(open('latest.json'))['sha256'])"
```

Every hash, commit and memo signature behind the findings is in [docs/EVIDENCE_LEDGER.md](docs/EVIDENCE_LEDGER.md).

## What I found (snapshot of 6 December 2026)

1. **Copies list the real coin's own links, and CoinGecko's GT Score rates them low.** Of 3,915 lookalikes whose
   CoinGecko token info was read, 1,162 list the coin's own website, X account or Telegram: 71 XLM lookalikes list
   Stellar's, 63 HBAR lookalikes Hedera's. Only 4 of the 1,162 had a GT Score of 75 or more, the bar of megafilter's
   `good_gt_score` check, so a wallet that filters on that score drops the other 1,158. A check that only asks whether
   a token lists the coin's own links passes all 1,162. The score is not an identity check: 20 of the 36 real Solana
   tokens CoinGecko lists for these names are below 75 too, and the same filter drops them. What tells the copy from
   the coin is CoinGecko's list of the coin's own Solana address, which every copy here lacks while it lists the
   coin's links. [H9 · `/onchain/networks/solana/tokens/{mint}/info`, `/coins/{id}`, `/coins/list`]

   ![1,162 of 3,915 lookalikes list the coin's own website, X or Telegram](docs/findings/h9.png)

2. **Almost all of the buy value came in the first hour, and on chain the largest buys were mostly sent on or held,
   not sold.** In the 2,074 lookalikes measured over their first 48 hours, buyers with a buy and no sale in
   CoinGecko's trade rows bought $2,180,974 (below: buy value with no sale in the trade rows): $1,286,369 in the launch
   second, together with the launch, and $894,605 by wallets that first bought later. In the 1,109 lookalikes whose
   windows were read on 5 and 6 December, 99% of it came from wallets whose first buy was within an hour of launch, 75%
   in the launch second ([table](docs/audit/speed_1206.csv)). On 6 December, 1,929 of the 2,074 had no trade at all in
   the previous 24 hours, and $1,403,933 of it had gone into them.
   [H5, H10 · `/onchain/networks/solana/tokens/{mint}/trades/range`, `/tokens/multi`]

   I read the 50 largest buyer-copy pairs behind that sum ($1,391,042, 64% of it) on Solana, and 40 of the other
   pairs drawn at random in proportion to their buy value, each over the same 48 hours
   ([reconcile](docs/audit/reconcile_1206/MONEY.md)). Of the 50 largest, 20 bought and then sent the copy out of their
   own account ($957,537), 23 still held it at 48 hours ($279,003), and 6 had sold on chain ($152,557): five QRL buyers,
   for 1.7 to 583 SOL each, and one dust sale of 0.0015 SOL. None of those six sales is in the trade rows under the buyer. Of the 40
   drawn pairs, 16 bought and burned the copy, 14 sent it out, 6 had sold on chain and 4 held it, so by that draw about 15%
   of the $783,574 not read (6 of 40) is in buyers who did sell. The figure is buy value, not money lost or still held: of 90
   random buyers who bought $100 or more after the launch second, 84 held none of the copy on 5 December.
   [H5 · Solana `getTransaction`, `getSignaturesForAddress`]

   Three creators' copies hold 43% of the buy value. In the launch second of one Warren copy
   ([kEDx…pump](https://solscan.io/token/kEDxUFqsj8sfk7NYBG3iQQPycupjLyRvw8jRzGzpump)), one wallet,
   [9nPH…4mzs](https://solscan.io/account/9nPHAGfH4DRaDutgAxnBDiYRicUiG8fGLSom2hNW4mzs), put 5,047 SOL into the pool
   ($355,666 by the trade record) for almost all of its tokens. 48 minutes later, 200 wallets sold every token they
   held in the same second and took 4,929 SOL out of the pool; the token account of each of the 200 had been opened in
   a transaction paid for by 9nPH…4mzs. The [case page](docs/cases/warren_kEDx.md) links all 101 transactions, and
   `python3 -m census.case docs/cases/warren_kEDx.json` rereads them and the 200 accounts from Solana, with no key. In the launch second of a QRL copy
   ([939j…pump](https://solscan.io/token/939jtYn2sEZxoXW5Dmg2Y3NTDJUD9PqQr6DbyWLJpump)), one wallet,
   [2Vh9…NWph](https://solscan.io/account/2Vh92FH7awJvyBNBm1qQ8hF5QQYAY2GC3z6CEj4XNWph), paid 4,992 SOL in one
   [transaction](https://solscan.io/tx/5qq2BPdkLKNc9e1hY24Q4LNUNB9AHfQTcZ4ixPiLrqDyzxXPPr82YkVu6gNrUYfeYSxB7EHHwNzW5bKBqyC3haYc)
   ($337,580 by the trade record) and then sent the copy out of its account in 34 transfers. The largest buyers of a
   QTC, a CATE and another QRL copy did the same in 655 to 753 transfers.
   Another $239,322 went into 37 copies launched by [9xkt…kZyg](https://solscan.io/account/9xktsfVwZqWfCFYusFpWvYZYU9MZJXfPaYqYco3ckZyg) on FluxBeam pools
   whose fee account it owns. When I traced its first 27 copies on 5 December, 123 wallets that bought no other
   creator's copies had put money into them: 40 got their first SOL from 9xkt…kZyg, all within 51 seconds on
   2 December, and all 22 of the others I traced bought each copy and burned it in the same transaction; so did all 9
   of its buyers in the drawn pairs. Without these three creators' copies, the buy value with no sale in the trade
   rows is $1,247,472.

   [![$1,403,933 of $2,180,974 bought with no sale in the trade rows, in lookalikes with no trade in 24 h](docs/findings/h10.png)](docs/cases/warren_kEDx.md)

3. **Coins that are not on Solana are copied there.** CoinGecko lists no Solana address for 40 of the names, so in its
   registry no Solana token with their ticker is the coin. Solana had 1,904 lookalikes of them; among the big coins from other
   chains, XLM had 173, HBAR 128 and XMR 126. [H1 · `/coins/list`, `/onchain/search/pools`]

   ![1,904 Solana lookalikes of 40 coins CoinGecko lists with no Solana token](docs/findings/h1.png)

4. **The same wallets come back.** 236 wallets launched copies of two or more names; one,
   [AGpW…ZorH](https://solscan.io/account/AGpW9UdK4S7BaU5j5G9pTUCjbWtW9uuYDDdvN7Z9ZorH), launched 47 copies of 17
   names between 30 November and 5 December. [H2 · creator from the pump.fun curve account, Solana RPC]

   ![236 wallets launched copies of 2 or more names](docs/findings/h2.png)

Every number above is recomputed by one command from the committed table (see "Check it yourself"). Search does not
return the same pools every day: of 8,717 copies first seen on an earlier day, the 6 December search did not
return 4,917, so every copy is followed by its address once found [H8]. The census grows as names trend: 95 names
on 6 December, 13 more than the day before.

## See it live

The site is rebuilt from each day's snapshot. Dark hero, live `/check` console, prospective `/cohort` flow, and phone check
(8 December 2026):

| | |
|---|---|
| ![Home: dark editorial census and live mint lookup](docs/screenshots/home_1440.png) | ![Check: live mint verification console and Signal Lens](docs/screenshots/check_1440.png) |
| ![Cohort: prospective sightings flow and 48 h outcomes](docs/screenshots/cohort_1440.png) | ![Check a wallet on a phone](docs/screenshots/check_375.png) |

## Check it yourself

No key and no network needed:

```sh
python3 -m census.recheck
```

It reads `data/derived/copies.csv` (one derived row per copy), `data/derived/anchors.csv` and `labels/pairs.csv`,
recomputes every headline with the functions named in [CLAIMS.md](CLAIMS.md), and prints `PASS <id> <value>` per
claim, or `FAIL` with the expected and actual value (exit code 1). CI runs it on every push.

One case, from the Solana chain alone (public RPC, no key, about 3 minutes): the Warren copy in finding 2, its
launch-second buy and the 200 wallets that sold in one second, read from all 101 transactions and the 200 token
accounts; 11 checks, each `PASS` or `FAIL`:

```sh
python3 -m census.case docs/cases/warren_kEDx.json
```

The money behind finding 2, from the chain alone: the 50 largest buyer-copy pairs and 40 drawn by buy value, each
reread from its own token account over the same 48 hours and sorted into buys, sales (also when the pool paid the
proceeds elsewhere), transfers and burns, with what each still held at 48 hours and who sent it its first SOL
([result](docs/audit/reconcile_1206/MONEY.md); a few hours on the public RPC node). The 30-pair check of
5 December takes about 5 minutes ([result](docs/audit/MONEY.md)):

```sh
python3 -m census.audit_money check --sample docs/audit/reconcile_1206/pairs.csv
python3 -m census.audit_money check
```

How fast that money goes in, from the committed per-copy table (no key, no network): for the copies whose 48-hour
window was read on 5 and 6 December, the buy value with no sale in the trade rows, split by when each wallet first bought and by
whether that was before or after the census first listed the copy. The table was built from that run's trade pages
(`python3 -m census.speed build`); each row's total matches the stored one for 1,644 of 1,647 copies, and only those
count:

```sh
python3 -m census.speed check
```

With a CoinGecko key in the environment, `recheck` also re-pulls a seeded random sample of measured copies (trades of
the 48-hour window and, for pump.fun mints, the creator from the chain) and lists every difference:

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
| `/onchain/networks/solana/tokens/{mint}/info` | The token's CoinGecko coin id, the website, X account and Telegram its token info lists, and its GT Score | A token that is the coin itself is set aside; copies that list the coin's own links, and how many reach GT Score 75 [H9]; the daily list |
| `/coins/{id}` | The coin's own website, X account and Telegram as CoinGecko lists them | What a copy's links are compared with [H9] |
| `/onchain/networks/solana/tokens/multi/{mints}` | Each copy's 24-hour volume at the daily run, 30 copies a call | Buy value that went into copies nobody traded that day [H10] |
| `/onchain/networks/solana/tokens/{mint}/trades/range` | Trades in the first 48 hours after launch | Buyers, sells, buy value with no sale in the rows, the "no sells seen" flag |

What only CoinGecko gives here: which coins are real and which Solana addresses are theirs (`/coins/list` and the
coin id on each token), which is what makes a token a copy at all; each coin's own website and accounts
(`/coins/{id}`); and what people search for on CoinGecko (`/search/trending`). The first 48 hours of a copy's trades
are read after that window has closed, often days later, with trades within a time range by token address
(`trades/range`), an Analyst-plan endpoint. Pool search and pool trades exist in other DEX APIs too.

A ledger counts every request per UTC day: the daily run stops at 5,900, under 6,000 with the hourly recorder. A
copy's closed window and its known creator are stored and never fetched again. Calls per day so far: 6,022 on 2
December, 5,937 on 3 December, about 10,300 on 4 December (a one-off read of token info for older copies, and the
sample checks above) and 5,940 on 5 December. On 5 and 6 December the daily run reached its cap: what it had not read
yet is unknown that day (`status: partial` in the snapshot) and is read the next day.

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

- **Verify a creator.** The page derives the bonding-curve address itself, reads the account from a public RPC node
  and shows its creator next to mine, with the creation transaction on Solscan. Each copy's evidence on its name
  page opens this check in one click (`check.html?mint=<address>`), and the read starts as the page opens.
- **Copies in my wallet.** Paste an address, or connect Phantom or Solflare for the public key only (nothing to
  sign). A read-only function, `site/api/holdings.js`, lists the wallet's token accounts under both token programs;
  it holds no key. The page matches the mints against the copy index and can draw a share card (PNG) of the result
  in the browser; nothing is uploaded.

As a Solana Action (`/api/actions/is-copy`, listed in `actions.json`): "Is this mint a copy?" takes a mint and
answers from the day's feed: lookalike or same ticker, which of the coin's own links it lists, launch and first-seen
dates, creator, and the name-page link; a mint not in the census gets "absence is not a clearance". It is read-only:
it never builds a transaction or asks to sign.

## Method in short

- **Names.** Each day, up to 10 trending searches and 10 trending Solana pools, plus 14 fixed big names from other
  chains ([labels/fixed_anchors.csv](labels/fixed_anchors.csv)). A name stays once selected. Majors and
  stablecoins are skipped.
- **Copy.** An unlisted Solana token with exactly the coin's ticker after normalising (lower case, ASCII letters and
  digits only). Set aside: every Solana mint CoinGecko lists, for this coin or as a coin in its own right, the
  coin's own CoinGecko identity, overrides in [labels/known_official.csv](labels/known_official.csv), bridged or
  wrapped versions by name, and the token that itself trended under that name.
- **Two tiers.** Lookalike: the token's name is the coin's name or ticker (a trailing "token", "coin" or "official"
  is ignored). Ticker share: same ticker, another name. The headlines use lookalikes.
- **Window.** The first 48 hours after launch, measured only once it has closed and every trade page was read.
- **Labelled set.** 220 copy candidates labelled against a written rubric ([labels/RUBRIC.md](labels/RUBRIC.md)),
  with the evidence for each label in [labels/pairs.csv](labels/pairs.csv) and the sampling in
  [labels/SAMPLE.md](labels/SAMPLE.md). A second pass over a seeded 44 of them, made without the first labels or the rule's output,
  agreed on 42 (both passes per row in [labels/second_pass.csv](labels/second_pass.csv)); both passes are mine, not an
  outside check. Precision: lookalike 88 of 90 (the 2 others are older same-name tokens), ticker share 53 of 89 (the 90th
  sampled row, a bridged NEAR, is now set aside by the rule). Classification recall among retrieved candidates:
  141 of 141 labelled copies; discovery itself is bounded by the 10-page search cap. 8 candidates are the coin under another ticker: outside the census, not scored.

## Real and simplified

Real: every number comes from live CoinGecko and Solana data pulled by the daily run; nothing is simulated, and the
`--demo` mode is labelled synthetic on every page. Simplified: search reads 10 pages per name; a creator that is not
in a pump.fun curve account is the first fee payer; USD counts only buys paid in SOL, USDC, USDT or USD1; coin links
compare hosts and handles, not page content.

Track: Analytics. This is the listing's launchpad survival study, applied to copies of famous coins: how they
launch, who launches them, and how fast trading in them stops. On 6 December, 1,929 of the 2,074 lookalikes measured
over their first 48 hours had no trade in the previous 24 hours.

## Limits in short

- **Counts are observed candidates.** Search stops at 10 pages and does not return the same pools every day, so some
  copies are missed; once seen, a copy is followed by its address. Not every candidate is a copy: in the labelled
  sample, 2 of 90 lookalikes were older same-name tokens launched before the coin existed.
- **Buy value with no sale in the trade rows** is what buyers paid who show a buy and no sale in CoinGecko's trade
  rows for the first 48 hours: not a loss and not a current balance. A sale the rows do not show counts as no sale.
  On chain, 6 of the 50 largest pairs ($152,557 of $1,391,042) and 6 of 40 pairs drawn by buy value had sold in the
  window, none of those sales in the rows under the buyer although every page was read; $783,574 of the sum is not read on chain.
  Most of the rest was sent to other wallets, burned, or held at 48 hours, and 84 of 90 random buyers held none of
  the copy on 5 December. Buys placed in the launch second are reported apart.
- **Creator profit** is not claimed. For the three top-20 creators whose full token list CoinGecko's wallet PnL
  returned, it lists none of their 28 copies, and creators' own wallets bought about as much of their copies as they
  sold in the first 48 hours.
- **A daily list comes after the money.** The census first lists a copy a median 9 hours after launch, and 99% of
  the buy value with no sale in the trade rows went in within the first hour (finding 2). The feed is a record and a lookup, not a
  warning before the first buys; the rule behind it (the coin's own links on a token that is not the coin's listed
  address) can be checked from CoinGecko data at the moment of a buy.
- **Creators** from a fee payer are a proxy; shared wallets show shared launches, not shared owners.
- **Trend** counts only copies a search saw within 26 hours of launch, with at least 24 hours watched on each side.
- **Coin links** are what a copy's token info lists on the day it was read, matched by website host or handle;
  hosts many projects share never count. It does not say who set them.
- **Labels are mine:** tier, coverage, roles and flags are computed from CoinGecko and Solana data, not CoinGecko
  fields. Nothing here says why anyone launched a token. An automated check of 85 seeded cases (10 of them the
  coins' own tokens, as negatives) against CoinGecko's per-coin record and Jupiter's token registry agrees with
  82 of the 84 labels it can score, and with all 75 own-token calls it can check; no person outside the build has
  reviewed them ([docs/AUDIT.md](docs/AUDIT.md)).

The full notes are in [docs/METHOD.md](docs/METHOD.md) and on the site's method page.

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
