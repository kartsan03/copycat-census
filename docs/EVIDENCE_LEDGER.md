# Evidence ledger

Every public claim of the census rests on a file whose hash is fixed below, at the commit that holds it. Each row
says how to check it. The checks need Python 3 and git; only the last section reads the network (a public Solana RPC,
no key).

Pinned 7 December 2026. Commits are given as short hashes; `git show <commit>:<path>` prints the file as committed.

## 1. Daily feed: one hash a day, chained

`data/feed/v1/full.json` holds every copy row. `latest.json` names its sha256 and the day before's, so each day
points at the previous one ([docs/FEED.md](FEED.md)).

| Feed of | Rows | sha256 of `full.json` | Commit | Branch |
| --- | ---: | --- | --- | --- |
| 2026-12-05 | 8,717 | `203c7f79a1e2d20194be6d4af337a7643d1e221759c32556e682217bed403dec` | `2d4c4b4` | this branch and `main` |
| 2026-12-06 | 11,342 | `72cae4617362e3be0fed04ef72e7f610b07fa4116877496ea6634c684d2c2aaa` | `831e8c4` | this branch and `main` |
| 2026-12-07 | 13,520 | `7fb97b41cdb8fe68d5d337d880471a93dce01f12b9c1def437a46c8e17be32e9` | `a271c68` | `main` |
| 2026-12-08 | 16,401 | `c5bb50fe41d0071b4988b406f46ec0fe80e33d55ba06ae14d148444ffa0860f8` | 96b38da | this branch |
| 2026-12-09 | 18,870 | `960a05624108a98468896283eedd090408cb16a4d8f67c5ab34ba1c44eae7891` | [reconstructed archive](audit/feed/2026-12-09/) | this branch |
| 2026-12-10 | 24,559 | `64a224aae4ddb1aac36dd9c4c8c8eb314ff492d0d168a3f30778db4455accb42` | 58dc67f | this branch |
| 2026-12-11 | 27,575 | `5ea104abdd4a5a0846e452c9736f4042aa95b67dd392f2cc5853857190a766c3` | e350d60 | this branch |
| 2026-12-12 | 30,306 | `d57b3a216a0d8245faa3e8bce64d6ce5282b314e18f90c8e788fa2dd185ddd00` | 6528c9f | this branch |

### December 9 recovery

The collector advanced from the December 8 Git version to December 10 without saving December 9 at the
usual Git path. On December 12 I reconstructed the missing day from the original December 9 snapshot,
using the derivation and feed code at `7459f30` with the December 8 feed as its predecessor.
The archived feed and receipt match the two SHA-256 values in the December 9 mainnet memo. The reconstructed
delta also matches the committed delta byte for byte. No new memo was issued. Verify from the repository root.

```sh
sha256sum docs/audit/feed/2026-12-09/{full,receipt}.json
python3 -m unittest discover -s tests -p test_feed_archive.py
```

The expected feed digest starts with `960a05624108`. The receipt root starts with `787e7d2e98eb`.
The automated check compares both complete digests with the local commitment record.

Offline check of a regular feed commit:

```sh
git show 831e8c4:data/feed/v1/full.json | sha256sum
git show 831e8c4:data/feed/v1/latest.json | python3 -c "import json,sys; d=json.load(sys.stdin); print(d['sha256'], d['previous'])"
```

## 2. Mainnet Memo commitments of the feed hash

Each memo includes the feed hash and the previous hash. From December 9 it also carries the receipt root.
The block time records when the transaction landed, which may be after the snapshot date. The records are in `data/feed/v1/commitments.jsonl` on `main`.

| Feed of | Memo signature | Slot | Sent (UTC) | Record commit |
| --- | --- | ---: | --- | --- |
| 2026-12-06 | `3Kjb4RqczMU2sZhsHW7wjLif2MfNAytbDUKSCxgovaWyofweUy1vUK45XehyguhUQB9VH4xCWJrTYLNQ1SFY7vpC` | 478,377,815 | 2026-12-07 00:06:20 | `1aa25a3` |
| 2026-12-07 | `3iyu9cN4Kj9Fkk8fY7c7feKrqAcHNM6bBmeNYN8pk5TRqh4kZCdGUf9qsfJmjMSLQLrKgvMbfYUVME7D3LuED48T` | 478,442,618 | 2026-12-07 03:56:52 | `a271c68` |
| 2026-12-08 | [`3rKhSNpA28…`](https://solscan.io/tx/3rKhSNpA28zXkaCxTNsR4uPMZUdhF4Hokt1t5xt9zXzdUf7A4JQMFfDBQSiDFW4jJs1D3bpgtWpHfbVVsipnzB2F) | 478,838,415 | 2026-12-08 03:22:49 | [ledger](../data/feed/v1/commitments.jsonl) |
| 2026-12-09 | [`P5daUH9Jvr…`](https://solscan.io/tx/P5daUH9JvrNzsappqVJWV1VAnPd2keq56cGYoZbWGJnyKtHZZS4rd8fEhx5RMWfHqQSrkFHWm6xNeyxRrodtf7N) | 479,241,487 | 2026-12-09 03:17:21 | [ledger](../data/feed/v1/commitments.jsonl) |
| 2026-12-10 | [`z7YtbH5C2z…`](https://solscan.io/tx/z7YtbH5C2z8qYnUmcRFxFqZPb3BNMD3i6zXTPxnTH4a5or1DcN8RPVLKizjSNkyzT7z6hZsw5hoJXDacH9BFPMS) | 479,658,621 | 2026-12-10 04:05:14 | [ledger](../data/feed/v1/commitments.jsonl) |
| 2026-12-11 | [`65Uefbw2JR…`](https://solscan.io/tx/65Uefbw2JRK8nNz8vZ3d8P8robQ2ggZFTSJCpHLHM9ejDVTdbJDimDhw912kYLcmxuC6q1p69PAeeC8kWjn9biFo) | 480,129,452 | 2026-12-11 08:07:52 | [ledger](../data/feed/v1/commitments.jsonl) |
| 2026-12-12 | [`5G21WSVvN1…`](https://solscan.io/tx/5G21WSVvN1RVH6Hcvz2WTopSadUniptxFarawFGsFUPsZdqA4yfVMRVX5yhnNk1Pf1XC8uVYLSiFPQqnkYVBXzgV) | 480,581,678 | 2026-12-12 11:03:55 | [ledger](../data/feed/v1/commitments.jsonl) |

Signer: `95C75vzaDUPzhX6fuKeVcKA2feSqgaiWq8Jyv2DVTJP4`. Each memo's `sha256` equals the feed hash in section 1 for
its day, and its `prev` equals the day before's.

Offline check that the records name the committed hashes:

```sh
git show HEAD:data/feed/v1/commitments.jsonl | python3 -c "import json,sys; [print(r['snapshot_date'], r['sha256'], r['previous'], r['signature']) for r in map(json.loads, sys.stdin)]"
```

## 3. Registry check of the 85 seeded cases

An automated check, not a person: each case is labelled from CoinGecko's per-coin record and Jupiter's token registry,
with fixed rules, and compared with my label. Results in [docs/AUDIT.md](AUDIT.md), commit `4ef161f`.

| Measure | Result |
| --- | --- |
| Agreement with my labels | 82 of 84 scored cases |
| Own token or not (CoinGecko address check) | 75 of 75, Cohen's kappa 1.0 |
| Negative controls CoinGecko still lists | 10 of 10 |
| Negative controls the registries call a copy | 0 of 10 |

| File | sha256 |
| --- | --- |
| `docs/AUDIT.md` | `eed389444332176108fa3145b4a35edb74eb40f02afb0958e5182008689c6013` |
| `docs/audit/registry_1207.json` | `386d6efe071f0d87487aad10cf515b0084823e2bd05d7b318ffec20deb8fb40f` |
| `docs/audit/registry_1207.csv` | `27fef0eccb8f9d688e55414a9dcfb8ae4a7299f98f092e3ff26ad4e6c09b6c36` |

```sh
sha256sum docs/AUDIT.md docs/audit/registry_1207.json docs/audit/registry_1207.csv
python3 -m unittest tests.test_registry_audit
```

## 4. The 7–9 December cohort, fixed before any outcome is read

The pre-registration is [docs/audit/cohort_prereg.md](audit/cohort_prereg.md). It was amended twice before the first
outcome read. Each version is in git, and the amendments only add text:

| Version | Commit | Committed (UTC) | sha256 |
| --- | --- | --- | --- |
| Original | `4e6931c` | 2026-12-07 00:19 | `f7b5d2ec33bc6c47d30ff6242352b40f362327e08b9fae33c7c0f19b0940b08b` |
| Amendment (paced reads) | `4cff9e5` | 2026-12-07 02:24 | `19194dac2a78f260fc80082f98f1fac0afc86655b81a0980ec874e316cd8db8d` |
| Amendment (retry on server error) | `51690b6` | 2026-12-07 04:18 | `db5b1e13cdfa8e9addac7a225ef99d41e72ecf7e6405d8d4ff67ee144897c9c2` |

What every sighting was classified with:

| Fixed input | sha256 |
| --- | --- |
| Rules, `census/static/mintcheck.js` (unchanged since `02e96a2`) | `92dbed7dd7c9352059342c807326276f8a405debedfdc12835625b46d4b3623e` |
| Names, `docs/audit/cohort/check_names_2026-12-06.json` | `d706d927c05cca5cdf538a62573a398d8e263aecf04613213ffddfa779847edc` |

`docs/audit/cohort/report.json` records the same three hashes (`prereg_sha256`, `rules_sha256`, `names_sha256`), and
every sighting in it carries the rules and names hashes it was made with.

```sh
for c in 4e6931c 4cff9e5 51690b6; do git show $c:docs/audit/cohort_prereg.md | sha256sum; done
sha256sum docs/audit/cohort_prereg.md census/static/mintcheck.js docs/audit/cohort/check_names_2026-12-06.json
python3 -c "import json; r=json.load(open('docs/audit/cohort/report.json')); print(r['prereg_sha256'], r['rules_sha256'], r['names_sha256'])"
```

### Cohort reproduction

Run `node --test tests/test_cohort_record.js` from the repository root with Node 22. It reconstructs the
[report](audit/cohort/report.json) at its recorded UTC cut from the [input files](audit/cohort/) and
the partial December 12 feed. It also checks the first 344,629 bytes (724 lines) of sightings against
the [December 8 commitment](audit/cohort/commitments.jsonl). That commitment covers only the prefix.
For an independent network check use `python3 -m census.commit verify --cohort docs/audit/cohort`.

The feed sample ends December 10 as specified in the pre-registration. The collector kept running.
The sample files stop before 18 additional enrollments on December 11–12. Those later feeds can still
show when an already observed mint first appeared in a feed. The outcome log includes all reads at the cut.
The report joins them only to the 1,444 distinct eligible mints.

The 48-hour outcome has limited coverage. The six-hour tolerance was set on December 10 after the
first reads. Of 1,444 mints, 15 were read in time, 415 were read late and 1,014 had no read by the cut.
Rolling 24-hour figures from late reads measure a different interval. They are excluded. The 15 usable
reads cannot establish a relationship between borrowed links and trading activity.

## 5. Rerun everything

Offline. Each command exits 0 when the check passes and 1 when it does not:

```sh
python3 -m census.recheck                    # every headline number from the committed tables
python3 -m unittest discover -s tests        # Python tests
node --test tests/*.js                       # browser code and the wallet function
python3 -c "import hashlib,json,sys; l=json.load(open('data/feed/v1/latest.json')); sys.exit(hashlib.sha256(open('data/feed/v1/full.json','rb').read()).hexdigest() != l['sha256'])"
```

Online, through a public Solana RPC with no key. It rereads each memo transaction, compares it with its record, and
checks that a committed `full.json` in git hashes to it:

```sh
python3 -m census.commit verify                    # feed memos (records on main)
python3 -m census.commit verify --cohort docs/audit/cohort  # cohort memos, and the sightings file prefix of each
```
