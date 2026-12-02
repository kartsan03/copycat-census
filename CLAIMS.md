# Copycat Census claims

Counts use anchor/mint pairs unless stated otherwise. Blank values are unknown and excluded.
Definitions and exact values are in `data/derived/summary.json`. Recheck: `python3 -m census.recheck`.

| Claim id | Statement | Source files | Function in census.derived | Count behind claim |
| --- | --- | --- | --- | --- |
| H1 | 916 lookalikes of 21 coins CoinGecko lists with no Solana address; top: XLM (159), CASHCAT (142), XMR (118). | data/derived/copies.csv | other_chain_lookalikes | 1639 of 1639 listing statuses known |
| H2 | 26 repeat creator wallets. Top wallet CJYNMqDZcDwDshCSRgBmtDJmgzdvE5AejmvP918w51iL: 4 anchors (BUFFETT, Bonk, CLAUDIA, SI), 7 distinct mints, 7 with creation signatures. | data/derived/copies.csv | repeat_creators | 329 eligible creators; 303 have unknown volume |
| H3 | 165 high-volume launcher wallets; 325 of 2314 copies (14.04%) list one in either role. | data/derived/copies.csv | high_volume_launchers | 405 of 2314 volume statuses known |
| H4 | 0 anchors have higher rates after t0. | data/derived/anchors.csv | trend_bursts | 0 of 0 eligible anchors measured |
| H5 | lookalike: USD kept by buyers who did not sell not measured yet; 0 had no trades seen; ticker_share: USD kept by buyers who did not sell not measured yet; 0 had no trades seen. | data/derived/copies.csv | usd_kept_lookalike | 0 of 1639 lookalike copies measured; 0 of 675 ticker_share copies measured |
| H6 | lookalike: 0 of 0 known flags show no sells seen in 48 h; ticker_share: 0 of 0 known flags show no sells seen in 48 h. | data/derived/copies.csv | no_sells_seen | lookalike: 0 of 1639 flags known; ticker_share: 0 of 675 flags known |
| H7 | lookalike precision 97.78% (88/90); ticker_share precision 58.89% (53/90); either-tier recall 100.00% (141/141). | data/derived/copies.csv, labels/pairs.csv | tier_precision_recall | 209 scored of 220 pairs; 3 unsure, 8 derivative, 0 blank; 40 absent predict negative |
| H8 | 2314 copies; creators: curve 344, fee_payer 396, unknown 1574; windows: complete 0, no_trades_seen 0, page_cap 45, open 756, unavailable 1513; names fully searched 6, page capped 35, other 0. | data/derived/copies.csv, data/derived/anchors.csv | coverage | 2314 copy rows; 41 anchor rows |
