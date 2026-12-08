# Audit of 85 seeded cases

<!-- registry:start -->
## Automated registry check

Run 2026-12-07 09:27 UTC over all 85 cases. No person reviewed them: each case is labelled from two registries read live, with fixed rules, and the label is compared with mine.

- **CoinGecko** `/coins/{id}`: the coin's Solana addresses and its own website, X and Telegram.
- **Jupiter** token registry (keyless): the token's name, symbol, links and verified tag, as read from the chain.

Rules, in order: CoinGecko lists the address for the coin → official; no Jupiter record, Jupiter marks it verified, or a bridge or wrapper name → unsure; the name refers to the coin or the token lists the coin's own website, X or Telegram → copy; same ticker only → ticker share; neither → unsure. Unsure cases are reported, never scored.

| Measure | Result |
| --- | --- |
| Scored (registry label not unsure) | 84 of 85 |
| Agreement with my labels | 82 of 84 (97.6%) |
| Own token or not, CoinGecko address check | 75 of 75 (100.0%), Cohen's kappa 1.0 |
| Negative controls (coins' own tokens) CoinGecko still lists | 10 of 10 |
| Negative controls the registries call a copy | 0 of 10 (specificity 100.0%) |
| My copies and ticker shares CoinGecko lists as the coin's own | 0 |
| My copies and ticker shares Jupiter marks verified | 0 |
| Cases with no CoinGecko record (pool memes; address not checkable there) | 10 |

| My class | Scored | Agreed | Unsure |
| --- | --- | --- | --- |
| copy | 51 | 49 | 0 |
| official | 10 | 10 | 0 |
| ticker_share | 23 | 23 | 1 |

A ticker share claims only "same ticker, not the coin's own token", so a registry copy confirms it.

### Disagreements

| Case | Mine | Registries | Why |
| --- | --- | --- | --- |
| C057 | copy | ticker_share | same ticker, other name; my label is a hand label in labels/pairs.csv |
| C065 | copy | ticker_share | same ticker, other name; my label is a hand label in labels/pairs.csv |

### Unsure (edge cases, not scored)

| Case | Mine | Why |
| --- | --- | --- |
| C020 | ticker_share | Jupiter record has no name or symbol |

### Feed corrections

None: CoinGecko lists none of my copies or ticker shares as the coin's own address.

Per-case rows: [audit/registry_1207.csv](audit/registry_1207.csv); summary: [audit/registry_1207.json](audit/registry_1207.json). Rerun: `python3 -m census.registry_audit` (reads the CoinGecko key from the environment).
<!-- registry:end -->

## Blind human review

Not done: no person outside the build has reviewed these cases. The tools below stay ready for one.

I drew 85 cases from the 2026-12-05 derived tables with seed 1205.
I draw each stratum, keep each mint once under its first stratum, and shuffle the cases with the same seed.
Strata can overlap, so the final counts can be smaller than the requested draws. This is a fixed sample, not a population estimate.

| Stratum | Cases |
| --- | --- |
| lookalike | 20 |
| ticker_share | 20 |
| coin_links | 15 |
| older_30d | 10 |
| largest_usd | 10 |
| official | 10 |

The reviewer sees cases.csv through audit.html, either on the site or as one file that opens from disk
(`python3 -m census.audit page --out review.html`), and sends back the CSV it downloads. The file holds the cases
only: no label of mine, no stratum. My labels are in labels/audit_1205/key.csv, which the registry check above reads, so a blind review now needs a fresh draw with another seed.
Only matched hosts and handles survive in the derived tables. Blanks are unknown, including other token links and dates not retained for listed mints.
Discovery coverage is separate from agreement within this retrieved sample. Counts are observed candidates.

## Rubric

The full evidence order is in [RUBRIC.md](../labels/RUBRIC.md).

- **official**: The coin's own token on Solana, including a known bridge or wrapper.
- **copy**: Not official; uses the coin's ticker and a name that refers to the coin.
- **namesake**: Not official; shares the ticker but the name refers to another project or predates the coin.
- **derivative**: Refers to the coin under a different ticker; reported, never scored.
- **unsure**: The evidence does not settle it; reported, never scored.

An unlabelled ticker share stays a separate class in my key. It is not assumed to be a copy: it claims only
that the token shares the ticker and is not the coin's own, so a reviewer's copy or namesake confirms it.

## Results

| Measure | Result |
| --- | --- |
| Reviewed | pending |
| Scored | pending |
| Agreement (%) | pending |
| Own token or not: agreement (%) | pending |
| Own token or not: Cohen's kappa | pending |
| Known official cases labelled copy by reviewer | pending |
| My copy labels reviewed as official | pending |

| My class | Scored n | Agreed | Precision |
| --- | --- | --- | --- |

Precision uses my class as the denominator and the reviewer as the comparison. Unsure and derivative answers are reported, never scored.
Kappa is undefined when there are no scored cases or expected agreement is one.

## Disagreements

| Case | My label | Review | Note |
| --- | --- | --- | --- |

## Unscored answers

| Case | Review | Note |
| --- | --- | --- |

## Corrections

I put each confirmed error in labels/corrections.csv with the old value, new value, reason, source and date.
The next feed applies it and publishes it in its delta. A confirmed non-copy is removed with a reason.
A disagreement alone does not change a label; I record the evidence that settles it.

Run `python3 -m census.audit score --key labels/audit_1205/key.csv --review review.csv --out labels/audit_1205/result.json` to fill these tables.
