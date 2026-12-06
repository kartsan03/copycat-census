# Independent review

Reviewer: to be named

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
only: no label of mine, no stratum. My labels (key.csv) stay out of the repository until the review is scored.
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
