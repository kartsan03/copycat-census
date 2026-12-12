# Copycat Census: what is measured and what is assumed

The longer notes behind the README's "Limits in short". The site's method page says the same, with the coverage
table for the current snapshot.

- **Launch time** is the earliest pool creation found. The mint can be older.
- **Counts are observed candidates, not a floor.** Search returns at most 10 pages per name, and most big names hit that limit. It also does
  not return the same pools every day: of the 4,236 copies first seen before 4 December, the 4 December search did
  not return 2,152 [H8]. So every copy is followed by its address once a search has found it, and stays
  counted; copies.csv says when it was first seen and whether that day's search still returned it. Copies that
  dropped out before a name was first searched are missed. And not every candidate is a copy: in the labelled
  sample, 2 of 90 lookalikes were older same-name tokens launched before the coin existed.
- **Trend** counts only copies a search saw within 26 hours of launch, so copies launched before and after a name
  starts trending had the same time to drop out of search. The before window starts 26 hours before the name's first
  search, and a name counts only with at least 24 hours watched on each side. It is not a headline claim: on 4
  December only 3 of the 11 names measured got more lookalikes a day after they trended than before, which is no
  pattern (anchors.csv keeps the rates).
- **Coin links [H9]**: each copy's CoinGecko token info (`/info`) is read once and its websites, X handle and
  Telegram are compared with those CoinGecko lists for the coin (`/coins/{id}`). A website counts when its host is
  the same as one of the coin's homepages, after dropping a leading "www."; hosts many projects share (medium.com,
  github.com, pump.fun, x.com and the like) never count. A handle counts when it is the same, ignoring case and a
  leading @. Copies whose token info was read before 4 December 2026 are read again once; until then they are unknown.
- **GT Score [H9]**: the same token info carries GeckoTerminal's GT Score, kept as read that day. CoinGecko's pool
  filter (`/onchain/pools/megafilter`, check `good_gt_score`) keeps tokens scoring 75 or more. On 5 December, 2 of
  the 914 lookalikes that list the coin's own links scored 75 or more (median 41; lookalikes listing no coin link:
  median 30). Listing links lifts a copy's score a little, not to the bar. The same bar applied to the real thing:
  for each name with a Solana token CoinGecko lists, that token's `/info` is read once a week and its score kept in
  `anchors.csv` (`real_token_gt_score`); H9 says how many reach 75 (from the 6 December run on).
- **The coin-link list** (`data/derived/coin_links.csv` and `.json`, rebuilt every day) has one row per copy whose token
  info lists the coin's own website, X account or Telegram: the mint, the name and the coin's CoinGecko id, which
  links match, the matched host or handle, and whether the GT Score reached 75. 1,018 rows on 5 December (914 lookalikes,
  104 ticker shares).
- **Buyers** are wallets that bought in the first 48 hours, excluding the creator and the launch service.
- **Buy value with no sale in the trade rows** sums the buys of buyers who show a buy and no sale in CoinGecko's trade
  rows for that window. It is buy value, not a loss and not a current balance; a sale the rows do not show counts as
  no sale (see the reconcile below). It is too high when a buyer sold on a venue the trade feed does
  not cover, moved the tokens and sold from another wallet, or is the creator under another address. It is too low
  when a buy has no USD amount. Only buys paid in SOL, USDC, USDT or USD1 carry a USD amount, so a pool quoted in a
  thinly traded token cannot inflate the sum. Pool liquidity is not used for the same reason: on 3 December 2026 two
  pools pairing STONK with a same-ticker token
  ([GJ349iNo…ZAPh8](https://www.geckoterminal.com/solana/pools/GJ349iNoEq9akK5z2w1YKTMaTvfXpz6uRD5vNSrZAPh8) and
  [DRjjBaJH…keb2w](https://www.geckoterminal.com/solana/pools/DRjjBaJHX4za7qSCDbFbanod9mgfn9LkPaBoc81keb2w))
  showed $526 million and $123 million of liquidity, with $0.24 and $1,341 traded in 24 hours, while the other 236
  STONK pools the searches returned held $4.5 million between them. Windows that are open, partly paged or failed are
  unknown, never zero.
  The part that is 48-hour buy volume by wallets whose first buy came in the launch second (the same second as the
  first pool) is reported apart: such a buy is placed together with the launch or ahead of everyone else, so it is not
  a typical later buyer. All of such a wallet's buys in the 48 hours count, not only that second.
  On 4 December: $310,494 by wallets whose first buy came in the launch second and $572,184 by wallets that first bought later.
- **Do they still hold? (sample, 4 December 2026)** From the measured lookalikes, buyer-copy pairs where the buyer
  sold nothing in 48 hours were drawn at random (seed 1204) and each wallet's balance of that copy was read over
  Solana RPC (`getTokenAccountsByOwner`). Post-launch buyers: 8 of 150 still held some. Post-launch buyers of $100
  or more: 4 of 100 still held some (they had put in $3,407 of the sample's $35,614). Launch-second buyers: 18 of 50
  still held some, and those 18 had put in $0.07 of the sample's $95,473. For 30 of the 96 empty $100+ wallets, the
  copy's trades after its first 48 hours (`trades/range`, read in full) show a sale by the wallet for 3 and none for
  27; for 10 of those 27, CoinGecko's wallet transfers (`/onchain/networks/solana/wallets/{address}/transfers`,
  filtered by the copy) show a transfer out for 9. So most of this money left the buyers' wallets after 48 hours by
  transfer, not by a sale in the copy's own pools.
- **How fast the money goes in (6 December 2026)** For the 1,647 copies whose 48-hour window was read in the runs of
  5 and 6 December, `census.speed build` redid the census's sum of buy value with no sale in the trade rows from that run's trade
  pages (creator left out, buys paid in SOL or a dollar stablecoin) and split it by when each wallet first bought.
  The redone sum matched the stored one for 1,644 copies; the other 3 (stored $0, redone $25 to $117) are left out.
  In the 1,109 lookalikes: $1,300,170, of it $976,090 (75%) from wallets whose first buy was in the launch second,
  $104,741 in the rest of the first minute, $209,237 in the rest of the first hour and $10,012 later (99.2% within the
  hour). The census first listed these copies a median 9.0 hours after launch; in the 1,004 it listed before the
  window closed, $7,506 of $1,250,385 came from 997 wallets whose first buy came after the listing. Ticker shares:
  97.4% within the hour. Table: [docs/audit/speed_1206.csv](audit/speed_1206.csv); totals: `python3 -m census.speed check`.
- **Money audit (5 December 2026)** A second fixed sample (seed 1205) of 30 of the 111,047 buyer-copy pairs that count
  in the buy value with no sale in the trade rows: the 10 largest by USD, 10 random launch-second buyers and 10 random later buyers of
  $100 or more. Each buyer's own token account for the copy (the associated account under the copy's token program,
  then the other program, then the wallet's own history) was reread over the same 48 hours, and every transaction was
  sorted by its token instructions, so a buy and a burn in one transaction still show. Of the 28 read (2 wallets have
  over 1,000 later transactions), 27 sold nothing on chain; the one sale was $77. All 10 largest paid on chain; the
  four paid in dollar stablecoins match CoinGecko's USD within 0.1%. The three largest each bought once and then sent
  the copy out of the account in 668, 669 and 655 transfers. Four later buyers bought and burned in one transaction
  (all on 9xkt…kZyg copies); five launch-second "buys" of about $0 were tokens received without paying; for two, no
  copy moved in the wallet's own accounts, because CoinGecko's trade row names the fee payer. Table and rerun:
  [docs/audit/MONEY.md](audit/MONEY.md), `python3 -m census.audit_money check`.
- **Reconcile on chain (6 December 2026)** The 50 largest of the 173,256 buyer-copy pairs behind the 6 December sum
  of $2,180,974 ($1,391,042 together), and 40 of the others drawn at random (seed 1206) with a chance in proportion
  to their buy value, so each drawn pair stands for an equal share of the other $789,932. Each was reread like the
  money audit, and also: a transfer of the copy into an account whose owner paid out SOL, wrapped SOL or a dollar
  stablecoin in the same transaction counts as a sale even when the proceeds went elsewhere (a pool or curve bought
  it); what the buyer still held at 48 hours is the net of every copy movement in the window; and the sender of its
  first SOL is read from its oldest transaction when its history is under 3,000 transactions (found for 28 of 90).
  All 90 were read: $1,397,401 of the sum; $783,574 is not read. Largest 50: sold on chain 6 ($152,557: five QRL
  buyers who got 1.7 to 583 SOL, and one dust sale of 0.0015 SOL by a wallet that sent the rest out in 675
  transfers), sent out of the account 20 ($957,537), held at 48 hours 23 ($279,003), no copy moved in its own
  accounts 1 ($1,945). Drawn 40: burned 16, sent out 14, sold on chain 6, held 4, so about 15% of the dollars not
  read are likely in buyers who did sell. No sale found on chain is in CoinGecko's trade rows under the buyer. No buyer got its first
  SOL from the copy's own creator, among those traced. Table and rerun:
  [docs/audit/reconcile_1206/MONEY.md](audit/reconcile_1206/MONEY.md),
  `python3 -m census.audit_money check --sample docs/audit/reconcile_1206/pairs.csv`.
- **Where did it go? (trace, 5 December 2026)** A fresh draw (seed 1205) of 90 buyer-copy pairs from the 1,095 where
  the buyer put in $100 or more after the launch second and sold nothing in 48 hours: 84 held none of the copy. For
  the first 50 of those 84, every token instruction on the buyer's own token account for the copy was read over
  Solana RPC (`getSignaturesForAddress`, `getTransaction`; 7 could not be read). Balance changes alone miss this,
  because a token account opened and closed inside one transaction has no balance before or after it.
  - 27 bought the copy and burned all of it in the same transaction, then closed the account: 23 wallets, 18 copies,
    all launched by one wallet (9xkt…kZyg, 75 copies of 36 names since 16 October, all on FluxBeam pools). For each of
    its 27 measured copies, the pool account (SPL token-swap layout, `getAccountInfo`) names a fee account that this
    wallet owns, and each of the 324 buy transactions read minted pool tokens to that fee account. Its copies carry
    513 of the 1,095 pairs and $171,332 of their $440,611; in all of H5, $179,581 of $1,455,180.
  - 6 burned the copy in a later transaction.
  - 9 sent it to another wallet. For 4 (one CASHCAT copy), a third address moved the tokens without the buyer's
    signature, to one wallet first active about 12 minutes earlier, which sold. One SUI buyer received 960 USDC in the
    same transaction as a transfer out, outside the copy's pools.
  - For 1, no exit was found in the transactions read.
  Pool programs of H5's money (each copy's earliest pool, `getMultipleAccounts` owner): PumpSwap 46%, Raydium CLMM
  25.5%, FluxBeam 12.3%, pump.fun bonding curve 6.8%, Meteora 8.9%, others under 1%.
- **Who funds the buyers of 9xkt…kZyg's copies? (5 December 2026)** All 123 wallets that bought and sold nothing in
  its 27 measured copies ($179,581). For each, the oldest successful transaction was read (up to 40,000 signatures
  back) and the SOL that paid it: 40 wallets ($12,629) got their first SOL by a direct transfer from 9xkt…kZyg, all
  between 22:04:42 and 22:05:33 UTC on 2 December; 3 ($18) show no link; 80 ($166,934) have more than 40,000
  transactions each, so their first funder was not reached (9xkt…kZyg itself has more than 60,000). None of the 123
  bought any other creator's copy among the 8,717 in the census; the 80 bought 8 of its copies each (median).
  Exchange-like funders, whose history runs past the read limit, are never counted as links.
- **Concentration of H5 (5 December 2026)** H5 lists the three creators whose copies hold the most of it: one Warren
  copy by 5MQ8…obM2, $355,668; 27 copies by 9xkt…kZyg, $179,581; one QTC copy by 7tHG…, $91,774. Without the first
  two, $919,932. The Warren copy: in its launch second (23:18:37 UTC, 2 December) the creator bought the whole bonding
  curve for 85 SOL, the copy moved to a PumpSwap pool holding 67 SOL, and one wallet paid 4,998 SOL ($355,666) for
  203 million of its 207 million tokens (checked in the transaction: the wallet's balance fell 5,048 SOL, the pool's
  rose 5,047). At 00:07:00 UTC, 100 transactions, each signed by two wallets, sold into the pool in that one second:
  200 wallets, each holding exactly 498,267 tokens, sold all of them, and 4,929 SOL left the pool (CoinGecko's trade
  rows name one wallet per transaction, the fee payer, so they show 100 wallets and 4,919 SOL). None of the 200 bought
  the copy in its first 48 hours; each got its tokens by transfer, and the oldest transaction on each of their 200
  token accounts was paid for by 9nPH…4mzs, the wallet that made the launch-second buy. In its first 48 hours the copy
  took in 5,086 SOL of buys and paid out 5,074 SOL of sells (trade records). Recheck from the chain alone:
  `python3 -m census.case docs/cases/warren_kEDx.json` (101 transactions, 200 token accounts, public RPC, no key).
- **Creator side (checked, not claimed)**. CoinGecko's wallet PnL (`/onchain/wallets/{address}/pnl`) was read for
  the top 20 repeat creators: for the three whose whole token list came back (2 to 6 tokens), none of their 28 copies
  is in it; two came back empty, and the other 15 lists run from 138 to 186,035 tokens. In the first 48-hour trades,
  the creator wallets of measured lookalikes bought $2,064,267 and sold $2,093,784 of their copies, $1.86 million of
  the buys on two HBAR copies of one high-volume launcher; creators that are not launch services bought $98,482 and
  sold $89,132. A creator's own wallet
  does not show where buyers' money goes, so no creator profit figure is given.
- **No trade in 24 hours [H10]** means the copy's 24-hour volume on `/tokens/multi` was zero at the daily run. It
  says nobody traded the copy that day, not that its pool is closed or that a sale is impossible.
- **"No sells seen in the first 48 h"** needs a closed, fully paged window, a known creator, at least five buys by
  others and zero sells. It does not test whether selling is possible.
- **Labels are mine.** Tier, coverage, creator role and the flags are this project's own labels, computed from
  CoinGecko and Solana data. None of them is a CoinGecko field.
- **Creators** from a fee payer are a proxy: a fee payer can be a launch tool or a sponsor. Shared wallets show
  shared launches, not shared owners.
- **Wallets** are shown with counts and roles only. Nothing here says why anyone launched a token.
- **A shared name alone never makes a copy.** Identity comes from CoinGecko's `/coins/list` platform addresses: a
  same-ticker token that CoinGecko lists as a coin in its own right is set aside, whatever wallet holds it.
- **The wallet check** sees current non-zero balances only; sold or closed positions do not show. Its share card is
  drawn in the browser from the public copy index and holds counts only, no amounts: what a wallet paid is not read.
