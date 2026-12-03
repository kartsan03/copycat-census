# Copycat Census: what is measured and what is assumed

The longer notes behind the README's "Limits in short". The site's method page says the same, with the coverage
table for the current snapshot.

- **Launch time** is the earliest pool creation found. The mint can be older.
- **Counts are floors.** Search returns at most 10 pages per name, and most big names hit that limit. It also does
  not return the same pools every day: of the 2,308 copies first seen on 2 December, the same search no longer
  returned 992 on 3 December [H8]. So every copy is followed by its address once a search has found it, and stays
  counted; copies.csv says when it was first seen and whether that day's search still returned it. Copies that
  dropped out before a name was first searched are missed.
- **Trend** counts only copies a search saw within 26 hours of launch, so copies launched before and after a name
  starts trending had the same time to drop out of search. The before window starts 26 hours before the name's first
  search, and a name counts only with at least 24 hours watched on each side.
- **Coin links [H9]**: each copy's CoinGecko token info (`/info`) is read once and its websites, X handle and
  Telegram are compared with those CoinGecko lists for the coin (`/coins/{id}`). A website counts when its host is
  the same as one of the coin's homepages, after dropping a leading "www."; hosts many projects share (medium.com,
  github.com, pump.fun, x.com and the like) never count. A handle counts when it is the same, ignoring case and a
  leading @. Copies whose token info was read before 4 December 2026 are read again once; until then they are unknown.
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
