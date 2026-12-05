# Copycat Census: what is measured and what is assumed

The longer notes behind the README's "Limits in short". The site's method page says the same, with the coverage
table for the current snapshot.

- **Launch time** is the earliest pool creation found. The mint can be older.
- **Counts are floors.** Search returns at most 10 pages per name, and most big names hit that limit. It also does
  not return the same pools every day: of the 4,236 copies first seen before 4 December, the 4 December search did
  not return 2,152 [H8]. So every copy is followed by its address once a search has found it, and stays
  counted; copies.csv says when it was first seen and whether that day's search still returned it. Copies that
  dropped out before a name was first searched are missed.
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
- **USD in, not sold** sums the buys of buyers who sold nothing in that window. It is money put in and not taken out within
  48 hours, not a loss and not a current balance. It is too high when a buyer sold on a venue the trade feed does
  not cover, moved the tokens and sold from another wallet, or is the creator under another address. It is too low
  when a buy has no USD amount. Only buys paid in SOL, USDC, USDT or USD1 carry a USD amount, so a pool quoted in a
  thinly traded token cannot inflate the sum. Pool liquidity is not used for the same reason: on 3 December 2026 two
  pools pairing STONK with a same-ticker token
  ([GJ349iNo…ZAPh8](https://www.geckoterminal.com/solana/pools/GJ349iNoEq9akK5z2w1YKTMaTvfXpz6uRD5vNSrZAPh8) and
  [DRjjBaJH…keb2w](https://www.geckoterminal.com/solana/pools/DRjjBaJHX4za7qSCDbFbanod9mgfn9LkPaBoc81keb2w))
  showed $526 million and $123 million of liquidity, with $0.24 and $1,341 traded in 24 hours, while the other 236
  STONK pools the searches returned held $4.5 million between them. Windows that are open, partly paged or failed are
  unknown, never zero.
  The part put in by wallets whose first buy came in the launch second (the same second as the first pool) is reported
  apart: such a buy is placed together with the launch or ahead of everyone else, so it is not a typical later buyer.
  On 4 December: $310,494 in the launch second and $572,184 by wallets that first bought later.
- **Do they still hold? (sample, 4 December 2026)** From the measured lookalikes, buyer-copy pairs where the buyer
  sold nothing in 48 hours were drawn at random (seed 1204) and each wallet's balance of that copy was read over
  Solana RPC (`getTokenAccountsByOwner`). Post-launch buyers: 8 of 150 still held some. Post-launch buyers of $100
  or more: 4 of 100 still held some (they had put in $3,407 of the sample's $35,614). Launch-second buyers: 18 of 50
  still held some, and those 18 had put in $0.07 of the sample's $95,473. For 30 of the 96 empty $100+ wallets, the
  copy's trades after its first 48 hours (`trades/range`, read in full) show a sale by the wallet for 3 and none for
  27; for 10 of those 27, CoinGecko's wallet transfers (`/onchain/networks/solana/wallets/{address}/transfers`,
  filtered by the copy) show a transfer out for 9. So most of this money left the buyers' wallets after 48 hours by
  transfer, not by a sale in the copy's own pools; where it went is not followed here.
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
