# The labelled sample (2026-12-02)

- Drawn from the 2026-12-02 snapshot (41 names, 2,314 same-ticker copies), seed 20261202, stratified by the rule's
  own output and spread round-robin across names: 90 lookalike, 90 ticker share, 20 the rule set aside as official
  (to look for missed copies), 20 near matches (ticker contains the anchor's ticker).
- The labeller saw only the anchor, the token's name, ticker, mint, launch time and the CoinGecko listing columns,
  never the rule's class or tier. 15 rows were decided by a web check (URLs in the notes).
- A second, independent labeller relabelled a seeded 44-row subset (seed 20261203): 42 of 44 agreed. Both
  disagreements were "unsure" vs "namesake"; resolved as namesake. No row flipped between copy and not-copy.
  Both passes and the final label are in [second_pass.csv](second_pass.csv). One row both passes called a copy
  (Baby Useless, ticker BUseless, a near match) became "derivative" when that label was added.
- Result (claim H7 in CLAIMS.md, recomputed by `python3 -m census.recheck`): lookalike tier 88 of 90 are copies
  (the 2 others are older same-name tokens launched before the anchor existed); ticker share 53 of 89 (the 90th
  sampled row, a bridged NEAR labelled official, is now set aside by the rule's bridge-name check); no copy among the 20 rows set aside as official;
  8 of the 20 near matches are derivatives under another ticker (not counted by design).
