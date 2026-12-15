# Copycat Census

An official website can appear on the wrong token. Paste a Solana mint to compare it with CoinGecko’s registry.

![Copycat Census. Same website, different mint. December 12 partial snapshot.](docs/masthead.png)

[Watch 81s demo](https://youtu.be/KYPdUagkI2M) · [Check the QRL example](https://copycat.cryptobebra.xyz/check?mint=C6YL8zED8Wf6vZyJ39sdpkPRerKQ56jBpwZdXrepump#examples) · [Inspect the feed receipt](data/feed/v1/receipt.json) · [Read the Solana memo](https://solscan.io/tx/5G21WSVvN1RVH6Hcvz2WTopSadUniptxFarawFGsFUPsZdqA4yfVMRVX5yhnNk1Pf1XC8uVYLSiFPQqnkYVBXzgV) · [Reclaim rent from empty copy accounts](#reclaim-rent)

A Solana token links to `theqrl.org`. CoinGecko listed no Solana mint for Quantum Resistant Ledger in
this snapshot. A copied link can look convincing. Compare the **mint address** with the registry before
drawing conclusions. A link match is an objective identity mismatch (the coin's own website, X or Telegram
on a mint CoinGecko does not list for that coin), not a fraud finding.

**December 12, 2026 · partial snapshot.** Of 18,406 lookalikes, 8,235 could be compared with official links.
**2,843 of those 8,235** listed a matching website, X profile or Telegram link. The [full feed](data/feed/v1/latest.json)
has 30,306 rows including ticker matches.

**What about the other 10,171?** For 7,078, the tracked name had no CoinGecko coin ID to compare against.
For 3,093, token metadata was missing. A [400-token audit](#follow-up-audit) found 17 matches among 124
comparable draws. Combining the weighted follow-up with the original observations gives an estimated
**28.8% of 11,328 comparable lookalikes** (approximate 95% interval 27.2–30.5%). The other 7,078 remain unknown.

[The demo video](https://youtu.be/KYPdUagkI2M) uses earlier December 10–11 snapshots. Compare dates before comparing counts.

### Which numbers come from which day

- **Film (December 10–11):** 2,074 of 6,001 lookalikes with readable token info listed an official link; the daily feed had 24,559 copy mints across 145 coins; the end card shows December 11 (2,408 of 6,772).
- **Site, Earn and every command below (December 12, partial):** 2,843 of 8,235; feed of 30,306 rows across 164 names.
- **"First findings" and the site's Case 3 money sample (December 6):** 1,162 of 3,915; $2,180,974 bought with no sale in trade rows.

[![Of 2,843 official-link matches, 1,672 came from earlier tracking](docs/findings/tracking.png)](https://copycat.cryptobebra.xyz/#tracking)

**Our December 12 search missed 58.8% of these matches.** Among the 2,843 link matches, 1,171 appeared in the sampled search
and 1,672 came from earlier address tracking. For 1,669 of those 1,672 the name search reached the ten-page cap.
This measures sampling limits. It cannot establish delisting. This split uses only the original 2,843 matches.
[See the split](https://copycat.cryptobebra.xyz/#tracking) or run `python3 -m census.tracking` on the committed
[copies](data/derived/copies.csv) and [names](data/derived/anchors.csv). Search membership comes from those tables.
[Download the chart](docs/findings/tracking.png) or [see the address checker](docs/screenshots/check.png).
If the live lookup is unavailable, the checker labels the dated feed result separately. Open **Technical evidence**
and select **Change one field and check again** to see how an altered row fails verification.

![The check page: the QRL example's verdict, its feed row anchored on Solana, and the wallet window with rent reclaim](docs/screenshots/check.png)

**Why keep yesterday's results?** The daily search missed 18,035 of 27,574 previously observed entries.
The pipeline keeps tracking earlier discoveries by mint. [Recompute H8 and H9](CLAIMS.md) from the published tables.

## Follow-up audit

Run `python3 -m census.unread_sample` to reproduce the [draw and estimates](census/unread_sample.py) from
[copies.csv](data/derived/copies.csv) and the [400 observations](data/derived/unread_sample_2026-12-12.csv).
The public feeds run from December 6 to December 12: [seven daily memos](data/feed/v1/commitments.jsonl), each naming the day before, and `python3 -m census.commit verify` checks all seven against this repository. The collector also wrote memos on December 13 and 14; those two feeds are not published here, so this repository cannot verify them. Those memos cover the feeds. The follow-up is separate.

| Returned Dec 12 | Name has listed Solana mint | Unknown | Drawn | With coin ID in group | With ID drawn | Matches |
|---|---|---:|---:|---:|---:|---:|
| No | No | 4,645 | 183 | 314 | 11 | 2 |
| No | Yes | 670 | 26 | 670 | 26 | 6 |
| Yes | No | 3,516 | 138 | 769 | 34 | 6 |
| Yes | Yes | 1,340 | 53 | 1,340 | 53 | 3 |

We allocated 400 places proportionally by largest remainder. Within each group we took the lowest SHA-256
values of `copycat-unread-audit-2026-12-12`, a newline and the mint address. No replacements.
A coin can have an ID without a listed Solana mint. The 276 draws without an ID are marked `no_coin_id`.

For each mint we used the first available CoinGecko token info in the December 12–14 snapshots (316 records)
or fetched it on December 14 (84 rows labelled `audit-2026-12-14`). [The same matcher](census/classify.py)
compared hosts and handles with the December 12 registry. The CSV publishes classifications. Repeating the
classification requires the archived inputs. A fresh API lookup may differ.

Weighting each match rate by its comparable population gives **13.68% of 3,093** (approximate 95% interval
7.76–19.61%), or about 423 additional matches. We add this estimate to 2,843 before dividing by 11,328.
The normal intervals use within-group sample variances and finite population corrections, conditional on
the comparable draw counts. They cover sampling error only. Small groups and changing metadata limit precision.
There is no defensible single rate for all 18,406 without assumptions about the 7,078 missing IDs.

## Verify in 60 seconds

| Check | Where |
|---|---|
| The live site | [Copycat Census](https://copycat.cryptobebra.xyz/) (check the snapshot date on the page) |
| Try the checker | [QRL example](https://copycat.cryptobebra.xyz/check?mint=C6YL8zED8Wf6vZyJ39sdpkPRerKQ56jBpwZdXrepump#examples): a $QRL lookalike that shows theqrl.org; CoinGecko lists no Solana token for QRL |
| Chained Solana Memo proof | [Memo of 8 Dec](https://solscan.io/tx/3rKhSNpA28zXkaCxTNsR4uPMZUdhF4Hokt1t5xt9zXzdUf7A4JQMFfDBQSiDFW4jJs1D3bpgtWpHfbVVsipnzB2F): `feed/v1 2026-12-08 sha256:c5bb… prev:7fb9…`, each day naming the hash of the day before ([ledger](docs/EVIDENCE_LEDGER.md)) |
| Recompute feed claims | `python3 -m census.recheck` (committed tables, no network) and `python3 -m census.commit verify` (memos, public RPC) |
| How the data is used | [How CoinGecko API is used](#how-coingecko-api-is-used) · [How Solana is used](#how-solana-is-used) |

Use a full Git clone for memo verification. The checker reads past feed versions and the
[reconstructed December 9 pair](docs/EVIDENCE_LEDGER.md#december-9-recovery) from Git.
A shallow clone or a ZIP lacks that history.

From a clone, with no key and no packages; each command exits `0` when its check passes and `1` when it does not:

```sh
python3 -m census.recheck              # every headline number, recomputed from the committed tables
python3 -c "import hashlib,json,sys; l=json.load(open('data/feed/v1/latest.json')); sys.exit(hashlib.sha256(open('data/feed/v1/full.json','rb').read()).hexdigest() != l['sha256'])"
python3 -m census.commit verify        # the feed hashes written to Solana in Memo transactions
```

## Inside the December 12 snapshot

![Four measured findings from the December 12 Solana lookalike snapshot](docs/findings/summary.png)

Individual charts: [Names without a Solana mint](docs/findings/h1.png) · [Repeat creators](docs/findings/h2.png) · [Official links](docs/findings/h9.png) · [Trading inactivity](docs/findings/h10.png)

## First findings (6 December snapshot; the site shows 12 December)

1. **Copies list the real coin's own links, and the GT Score rates them low.** Of 3,915 lookalikes read, 1,162 list
   the coin's own website, X account or Telegram ([Dec 6 table](https://github.com/kartsan03/copycat-census/blob/831e8c4d6ebb33b6ab675a96b1005ec37a6cfebf/data/derived/coin_links.csv)). Only 4 reach a GT Score of 75,
   but 20 of the 36 real Solana tokens of these names are below 75 too. What tells the copy from the coin is
   CoinGecko's list of the coin's own Solana address, which every copy here lacks.
   [H9 · `/onchain/networks/solana/tokens/{mint}/info`, `/coins/{id}`, `/coins/list`]

2. **Most of the buy value comes from wallets that first bought in the launch second, and the largest buys are sent
   on or held, not sold.** In the 2,074 lookalikes measured over 48 hours, buyers with no sale in the trade rows bought
   $2,180,974; $1,286,369 of it is 48-hour buy volume by wallets whose first buy came in the launch second;
   by 6 December, 1,929 of them had no trade in 24 hours. Of the 50 largest buyer-copy pairs ($1,391,042), reread on
   Solana ([reconcile](docs/audit/reconcile_1206/MONEY.md)), 20 sent the copy out, 23 held it and 6 had sold on chain,
   none of those sales in the trade rows. [H5, H10 · `/trades/range`, `/tokens/multi`, Solana `getTransaction`]

   In the launch second of one Warren copy ([kEDx…pump](https://solscan.io/token/kEDxUFqsj8sfk7NYBG3iQQPycupjLyRvw8jRzGzpump)),
   one wallet put 5,047 SOL into the pool; 48 minutes later 200 wallets whose token accounts it had paid to open sold
   every token in the same second ([case](docs/cases/warren_kEDx.md)). Another $239,322 went into 37 copies by
   [9xkt…kZyg](https://solscan.io/account/9xktsfVwZqWfCFYusFpWvYZYU9MZJXfPaYqYco3ckZyg), whose buyers included 40
   wallets it funded within 51 seconds.

3. **Coins that are not on Solana are copied there.** CoinGecko lists no Solana address for 40 of the names; Solana
   had 1,904 lookalikes of them, XLM 173, HBAR 128 and XMR 126. [H1 · `/coins/list`, `/onchain/search/pools`]

4. **The same wallets come back.** 236 wallets launched copies of two or more names; one,
   [AGpW…ZorH](https://solscan.io/account/AGpW9UdK4S7BaU5j5G9pTUCjbWtW9uuYDDdvN7Z9ZorH), launched 47 copies of 17
   names between 30 November and 5 December. [H2 · pump.fun curve account, Solana RPC]

Run `python3 -m census.recheck` for the current [claims](CLAIMS.md). The December 6 figures above refer to the earlier snapshot.

> **CoinGecko API edge cases we solved**
> - **Search forgets.** `/onchain/search/pools` does not return the same pools every day: of 8,717 copies first seen
>   earlier, the 6 December search missed 4,917. A copy is followed by its address once found [H8].
> - **A score is not an identity.** `good_gt_score` drops real tokens and copies alike, so identity comes from the
>   Solana addresses in `/coins/list` and the links in `/coins/{id}`, never from the score [H9].
> - **Trade rows miss sales.** On chain, 6 of the 50 largest pairs had sold although every trade page was read, so the
>   metric is named "buy value with no sale in the trade rows" and the largest pairs are reread on Solana [H5].

## How often did early sightings match the feed?

The December 7–9 sampler saw **632 lookalikes and 619 ticker shares** within minutes of launch.
Of those 1,251 sightings, 887 appeared in a later feed by December 12. The median lead was **13.5 hours**
for those 887. The sampler covered 1,750 of 4,080 launch minutes, so the time advantage applies only to
the tokens caught by both methods.

Separately, 313 of 315 feed checks returned the same classification. Two reads failed.
Only 15 of 1,444 distinct mints had usable 48-hour observations. That sample is too small to infer how
often these tokens keep trading. [Inspect the cohort](https://copycat.cryptobebra.xyz/cohort)
or rebuild it offline with `node --test tests/test_cohort_record.js` (Node 22).
[Read the sampling rules and limitations](docs/EVIDENCE_LEDGER.md#cohort-reproduction).

## Check it yourself

Beyond `recheck`, from the Solana chain alone (public RPC, no key):

```sh
python3 -m census.case docs/cases/warren_kEDx.json                          # 101 transactions, 200 accounts, 11 checks (~5 min, 375 public RPC calls)
python3 -m census.audit_money check --sample docs/audit/reconcile_1206/pairs.csv  # finding 2: 50 largest pairs, 40 sampled
python3 -m census.speed check                                               # when the money went in, per copy
python3 -m census.recheck --live 5 --seed 0                                 # with a CoinGecko key: re-pull a sample
```

Tests: `python3 -m unittest discover -s tests` and `node --test tests/*.js`. No packages are installed for either.

## How CoinGecko API is used

| Endpoint | What I take from it | Where it shows |
|---|---|---|
| `/coins/list?include_platform=true` | Which coins CoinGecko lists, and their Solana addresses | Listed mints are never counted; coins with no Solana address [H1] |
| `/search/trending`, `/onchain/networks/solana/trending_pools` | Trending coins and pools, every hour | New names to follow; the start of a trend |
| `/onchain/search/pools?query=<ticker>&network=solana` | Every pool whose token carries the ticker, up to 10 pages | The copies: mint, name, launch time |
| `/onchain/networks/solana/tokens/{mint}/info` | Coin id, website, X account, Telegram and GT Score | Copies that list the coin's own links [H9]; the live check |
| `/coins/{id}` | The coin's own website, X account and Telegram | What a copy's links are compared with [H9] |
| `/onchain/networks/solana/tokens/multi/{mints}` | 24-hour volume, 30 copies a call | Buy value in copies nobody traded that day [H10] |
| `/onchain/networks/solana/tokens/{mint}/trades/range` | Trades in the first 48 hours after launch | Buyers and buy value with no sale in the rows [H5] |

Only CoinGecko says which Solana addresses are a coin's own, which is what makes a token a copy at all. The default
request budget is 5,900. The December 12 run used <code>--daily-cap 25000</code> and stopped with 25,004 calls
recorded. Unfinished observations remain unknown. Closed windows are never fetched again.

## How Solana is used

- **Creator.** The pump.fun bonding-curve creator, else the fee payer of the mint's oldest transaction.
- **Mint facts.** `getMultipleAccounts` reads each copy's token program, transfer fee and permanent delegate.
- **Receipts on chain.** Each day's feed hash goes into a Memo naming the day before; the home page re-checks them.
- **In the browser.** `/check` reads a mint's creator from a public node; "Copies in my wallet" reads balances for a
  pasted or connected public key. The page itself never asks a wallet to sign.
- **Solana Action, read-only.** `/api/actions/is-copy` answers "Is this mint a copy?" from the feed.
- **Solana Action, reclaim rent.** <a id="reclaim-rent"></a>Sold a copy? Its empty token account still holds its rent, up to
  about 0.002 SOL. `/api/actions/clean-copy` builds one unsigned transaction that closes the wallet's **empty** token accounts for
  copy mints in the feed (SPL Token or Token-2022 `CloseAccount`, rent back to the same wallet, plus one Memo), up to
  20 per run. It leaves alone any account that holds tokens (nothing is burned or moved), is frozen, has another close
  authority or a Token-2022 extension that blocks closing, and any mint CoinGecko lists. It answers only after a mainnet
  simulation shows the wallet gaining exactly that rent less the fee. Your wallet signs it in any Blink client, such as
  [dial.to](https://dial.to/?action=solana-action%3Ahttps%3A%2F%2Fcopycat.cryptobebra.xyz%2Fapi%2Factions%2Fclean-copy),
  or from **Find rent to reclaim** on `/check` after a wallet check. Tests: `node --test tests/test_clean_copy_handler.js`.
  On mainnet, [this transaction](https://solscan.io/tx/GEZndB2wYKetkNSLU3Nu228inHzGGNDbLbGkv1prB9WwHyAk89ME9rk61ayCuSgiCLKCswrWpSGUzswS8KQBFxP)
  is the Action's own output, signed by the census memo wallet: it closed one empty account for a `$WLFI` copy and
  returned its 0.000754475 SOL of rent (older copy accounts hold 0.002039280 SOL).

## Method in short

- **Names.** Trending searches and Solana pools, plus 14 fixed names ([labels/fixed_anchors.csv](labels/fixed_anchors.csv)).
- **Copy.** An unlisted Solana token with exactly the coin's normalised ticker. Every mint CoinGecko lists, overrides
  in [labels/known_official.csv](labels/known_official.csv) and bridged or wrapped versions are set aside.
- **Two tiers.** Lookalike: the name is the coin's name or ticker. Ticker share: same ticker, another name.
- **Labelled set.** 220 candidates against a written rubric ([labels/RUBRIC.md](labels/RUBRIC.md)): lookalike
  precision 88 of 90, ticker share 53 of 89. A second pass of mine, blind to the first, agreed on 42 of 44.

## Real and simplified

Real: every number comes from live CoinGecko and Solana data; `--demo` is labelled synthetic on every page.
Simplified: 10 search pages per name; USD counts buys paid in SOL, USDC, USDT or USD1; coin links compare hosts and
handles. Track: Analytics.

## Limits in short

- **Counts are observed candidates.** Search stops at 10 pages; some copies are missed.
- **Buy value with no sale in the trade rows** is not a loss or a balance; $783,574 of it is not read on chain.
- **Creator profit** is not claimed, and creators from a fee payer are a proxy.
- **A daily list comes after the money:** a copy is first listed a median 9 hours after launch.
- **Labels are mine.** An automated registry check of 85 seeded cases agrees with 82 of the 84 it can score
  ([docs/AUDIT.md](docs/AUDIT.md)); no outside person has reviewed them. Full notes: [docs/METHOD.md](docs/METHOD.md).

## Run it

Python 3.11 standard library only; Node 22 for the JavaScript tests. Put `COINGECKO_API_KEY` in a private
file **outside the checkout** (see [.env.example](.env.example)); the code reads the environment only.

```sh
set -a; . /path/outside/the/repo/private.env; set +a
DAY=$(date -u +%F)
python3 -m census.fetch --out "data/snapshots/$DAY"
python3 -m census.derived --snapshot "data/snapshots/$DAY" --out data/derived
python3 -m census.render --snapshot "data/snapshots/$DAY" --out site
python3 -m census.derived --claims CLAIMS.md
python3 -m census.trending                                             # hourly, from cron
```

Preview with `python3 -m http.server 8000 --directory site`; on Vercel, `site/` deploys as is. An offline demo with
invented data: `python3 -m census.fetch --demo --out data/snapshots/demo`, then render it.

## Data terms and attribution

Raw API responses stay in gitignored folders; the repository and site carry derived rows, counts and links only.
Every page, card and badge says "Data provided by CoinGecko" and "On-chain data provided by GeckoTerminal" with its
logo. Fonts: Geist, Geist Mono, Lora, Space Grotesk and Space Mono (SIL Open Font License). Painting: Caspar David Friedrich, *Two Men
Contemplating the Moon*, The Metropolitan Museum of Art, public domain.

## Repository

`census/` pipeline and site renderer · `census/static/` browser code and styles · `labels/` names, rubric, labelled
pairs · `data/derived/` the tables behind every claim · `tests/` · [CLAIMS.md](CLAIMS.md) each headline and its function.

## Built during the hackathon

Everything here was made for the Long Tail hackathon (CoinGecko x Superteam, Analytics track), which opened on
1 December 2026. The first commit is from 2 December 2026, and the commit history shows the work.

## License

MIT License. See [LICENSE](LICENSE).
