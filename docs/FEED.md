# Daily feed v1

I publish the feed after the daily 00:40 UTC run finishes. Counts are observed candidates: search is capped and can miss tokens, and 2 of 90 labelled lookalikes were not copies.
I use these labels to describe observed names and links. They say nothing about intent and are not a safety score.

I build it offline with:

```sh
python3 -m census.feed --derived data/derived --out data/feed/v1
```

Render builds the site's feed from that exact snapshot, using the same derived-row functions. It reuses the
committed feed when the date and every corrected row match. An older committed feed supplies the previous
hash and delta baseline, then render replaces its rows with the new snapshot. A demo gets its own synthetic feed.

| File | Contents |
| --- | --- |
| `full.json` | Array of rows, sorted by mint; both tiers |
| `latest.json` | Version, snapshot date, as-of time, row count, hash, previous version, scope and correction count |
| `deltas/<snapshot_date>.json` | Added and removed mints, changed fields, removal reasons |

| Row field | Type and meaning |
| --- | --- |
| `mint` | Solana mint address |
| `anchor` | Coin ticker used in the search |
| `coingecko_ids` | Array of coin IDs retained in anchors or the coin-link table; empty if unavailable |
| `token_name` | Observed token name, or null |
| `tier` | `lookalike` or `ticker_share` |
| `launch_time` | Earliest pool time found, or null; the mint may be older |
| `first_seen_at` | First observation time, or null |
| `lists_coin_links` | Array of matching `website`, `x`, `telegram`; `[]` means read with no match; null means unknown |
| `good_gt_score` | Boolean: score reached 75 when read; null means unread |
| `creator` | Address, or null |
| `creator_method` | `bonding_curve`, `fee_payer`, or unknown; a fee payer is a proxy |
| `creation_signature` | Oldest available creation evidence signature, or null |
| `evidence` | Solscan token URL and, when available, transaction URL |
| `corrected` | Applied correction records, or null |

`latest.json` has `feed_version: "1"`, `snapshot_date`, `as_of`, `rows`, `sha256`, `previous`, `scope`,
`corrections` and `attribution`. `as_of` is the snapshot time in a rendered build. It is null when a standalone
derived table has not retained that time; I do not substitute the build time. `scope` lists all names, searched
names, tiers and one-line rules. `corrections` counts applied correction records, including removals.

I hash the exact bytes of `full.json` with SHA-256. `previous` keeps the prior `snapshot_date` and `sha256`, or null
on the first build. I read it before overwriting the files. An unchanged build on the same day preserves its
previous link and delta. A revision on the same date chains to the preceding revision; archive each build if
you need that history. The hash is an integrity check, not a signed statement about who published it.

Deltas compare `tier`, `lists_coin_links`, `good_gt_score`, `creator` and `corrected`. Each change has `mint`,
`field`, `from` and `to`. On the first build every kept mint is added and `previous_date` is null.

I apply `labels/corrections.csv` before hashing. Its columns are `mint,field,old,new,reason,source,date`.
I apply records in file order; `old` records the value being corrected and the last correction to a field wins.
Boolean and array values use JSON in CSV cells; blank scalar values mean null. A `tier` correction to
`not_a_copy` removes the mint, includes it in `removed` even on the first build, and records the reason in
`removal_reasons`. I keep the correction file in the repository so the evidence can be checked.

I only add fields within v1. A breaking change gets a new `/data/feed/v2/` path.

### On-chain commitment

Each daily build can also write its `sha256` to Solana in one Memo transaction:
`copycat-census feed/v1 <snapshot_date> sha256:<hash> prev:<previous hash>`. The block time shows the hash
existed on that day, and the `prev` field links each day to the one before. `data/feed/v1/commitments.jsonl`
lists every memo sent (date, hash, cluster, signer, signature). To check them, with no key and nothing but a
public RPC:

```sh
python3 -m census.commit verify
```

Use a full Git clone. Since December 9, the memo also includes `root:<receipt hash>` before `prev:`.
The checker reads both the normal Git history and [committed archive files](EVIDENCE_LEDGER.md#december-9-recovery).
It checks the receipt root against the feed hash for each day that names one.
It rereads each transaction, checks that the memo on chain matches its record and that one committed version of
`full.json` in git history hashes to it, and notes any day with no memo. A memo shows when a hash existed, not who
checked the rows.

## Load it

Download the two files from the same feed version.

```sh
curl -fsS https://raw.githubusercontent.com/kartsan03/copycat-census/main/data/feed/v1/latest.json -o latest.json
curl -fsS https://raw.githubusercontent.com/kartsan03/copycat-census/main/data/feed/v1/full.json -o full.json
```

```python
import hashlib, json
from pathlib import Path
latest = json.loads(Path('latest.json').read_text())
body = Path('full.json').read_bytes()
assert hashlib.sha256(body).hexdigest() == latest['sha256']
by_mint = {row['mint']: row for row in json.loads(body)}
```

```js
const fs = require('node:fs');
const crypto = require('node:crypto');
const latest = JSON.parse(fs.readFileSync('latest.json'));
const body = fs.readFileSync('full.json');
if (crypto.createHash('sha256').update(body).digest('hex') !== latest.sha256) throw Error('Hash mismatch');
const byMint = new Map(JSON.parse(body).map(row => [row.mint, row]));
```

## Consumers

The check page reads `/data/feed/v1/full.json` for mint membership and corrected facts. It joins the older
copy index for supplementary observations such as 24-hour trading. Wallet balances are public reads.

`GET /api/actions/is-copy` describes the Solana Action. `POST /api/actions/is-copy?mint=<address>` returns an
inline completed result with the tier, observed links, dates, creator and name-page URL. Absence is not a clearance.
The function reads a compact index built from these same corrected feed rows. It makes no network calls,
ignores any account in the request body, returns no transaction and never asks to sign. Its icon is a local SVG.

Data: CoinGecko API, GeckoTerminal; derived counts only
