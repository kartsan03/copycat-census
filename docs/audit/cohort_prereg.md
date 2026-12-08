# Dec 7-9 cohort: fixed before any outcome is read

Written 2026-12-07 00:20 UTC, before the first sighting is graded (the first one comes due on 9 Dec). The census so far looks
back at tokens that already exist. This cohort looks forward: lookalikes are recorded when they first show up, with the
rules that classified them, and only then is their state read again 48 hours after launch.

## What is fixed

- Window: tokens launched from 2026-12-07 00:00 UTC to 2026-12-09 20:00 UTC (launch time = the census `launch_time`, or for
  a live sighting the creation time of the first pool seen).
- Names: the 95 names in `docs/audit/cohort/check_names_2026-12-06.json`
  (sha256 `d706d927c05cca5cdf538a62573a398d8e263aecf04613213ffddfa779847edc`). Names added to the census after 6 Dec are not in
  the cohort.
- Rules: `census/static/mintcheck.js`, the same file the site's live check runs
  (sha256 `92dbed7dd7c9352059342c807326276f8a405debedfdc12835625b46d4b3623e`). Every sighting stores the hash it was made with;
  the report lists every hash seen, and a second one would be reported, not hidden.
- Two ways a token enters, both in `census/cohort.js`:
  1. Feed: each daily feed from 7 to 10 Dec. From the lookalikes first listed in that feed, launched in the window, of a
     tracked name, I take the first 100 by sha256(mint). The feed is hashed and that hash is written to Solana mainnet in
     a Memo each day, so the sighting record cannot be changed after the fact. Each enrolled mint is also read once through
     the site's live check (keyless GeckoTerminal) to time it and to see whether the browser gives the same tier as the feed.
  2. Live: every 5 minutes during the window, GeckoTerminal's newest Solana pools (keyless; 200 pools, which covered about
     4 minutes of launches in the first test read). Every base token whose ticker equals a tracked name's is read and classified in the browser's way;
     copies are recorded with the read time, the token's age and the read latency.
- Outcome, read once per mint, 48 hours after launch (GeckoTerminal token pools, keyless): number of pools, the top pool
  reserve in USD, the 24-hour volume in USD, the 24-hour trade count (buys plus sells) and the most unique traders in one pool.

## What I will report

1. Fresh lookup: read latency (median, 90th percentile), how often GeckoTerminal already lists the token, the age of live
   sightings, and how often the live verdict matches the feed's tier.
2. Live coverage: minutes of the window the 5-minute polls covered, and for live sightings later listed in a feed, the
   hours between the live read and the feed listing.
3. At 48 hours: the share still traded (any trade in the last 24 hours), the median top reserve and the median trade count,
   for all graded mints and split three ways by whether the token carried the real coin's own links when sighted
   (yes / no / not measured).

I state no expected direction for item 3. The numbers describe tokens and their pools; they say nothing about who made a
token or why. The report is built by `node census/cohort.js report` from the raw files, which go into the repository with it.

## Limits known now

- The live poll sees only the newest 200 pools per read, so it samples the window; the feed is the full daily list.
- GeckoTerminal's keyless API allows about 30 calls a minute; a busy reply skips that read until the next run and is counted.
- A token can be renamed after it is sighted. The outcome read uses the mint address, not the name.

## Amendment, 2026-12-07 02:30 UTC (before any outcome read)

The keyless GeckoTerminal API answered "busy" after about five quick calls. From 00:20 to 02:20 UTC every live poll stopped
after 5 of its 10 pages, and every token-info read in it came back busy. Those polls recorded no live sightings; they stay
in `polls.jsonl` as they are. The window, names, rules file, feed sample rule and outcome fields above are unchanged. Changed:

- A live poll reads 4 pages (80 pools) 4 seconds apart, then each candidate 4 seconds apart; a busy read is retried twice
  after a 20-second pause. Feed enrollment reads 6 seconds apart and outcome reads 6 seconds apart, with the same retry.
- A token whose info read still fails is classified from the pool list's own token fields (name, ticker, CoinGecko id), with
  the same rules file; its links are recorded as not measured. Each live sighting says which of the two it was classified from.
- Read latency counts only answered reads (listed or not listed), not the pauses before a retry.

At 04:30 UTC: a server error answer is now retried like a busy one (two of the 15 enrolled rows of the 7 Dec feed got a
one-off error and stay recorded as errors; their reads answered normally minutes later). Rules file unchanged.
