# Copycat Census claims

Counts use anchor/mint pairs unless stated otherwise. Blank values are unknown and excluded.
Definitions and exact values are in `data/derived/summary.json`. Recheck: `python3 -m census.recheck`.

| Claim id | Statement | Source files | Function in census.derived | Count behind claim |
| --- | --- | --- | --- | --- |
| H1 | 964 lookalikes of 27 coins CoinGecko lists with no Solana address; top: XLM (162), HBAR (112), CASHCAT (100). | data/derived/copies.csv | other_chain_lookalikes | 2124 of 2124 listing statuses known |
| H2 | 51 repeat creator wallets. Top wallet BZWLSFPHXmMPCcEJJdRtGS6vaUf4omVLf9AKFHBEywwS: 8 anchors (EUL, EVAA, FIGHT, HBAR, HYPE, MEME, NEAR, RITUAL), 8 distinct mints, 8 with creation signatures. | data/derived/copies.csv | repeat_creators | 1094 eligible creators; 100 have unknown volume |
| H3 | 390 high-volume launcher wallets; 723 of 3244 copies (22.29%) list one in either role. | data/derived/copies.csv | high_volume_launchers | 1938 of 3244 volume statuses known |
| H4 | 0 of 0 measured names have more lookalikes per day after t0 than in the 7 days before. | data/derived/anchors.csv | trend_bursts | 0 of 18 eligible names have at least 24 h observed after t0 |
| H5 | lookalike: USD kept by buyers who did not sell USD 620,061.84, of which USD 283,885.51 by wallets whose first buy came in the launch second; 0 had no trades seen; ticker_share: USD kept by buyers who did not sell USD 152,923.67, of which USD 62,516.62 by wallets whose first buy came in the launch second; 0 had no trades seen. | data/derived/copies.csv | usd_kept_lookalike | 411 of 2124 lookalike copies measured; launch-second split known for 411 of them; 393 of 1120 ticker_share copies measured; launch-second split known for 393 of them |
| H6 | lookalike: 7 of 404 known flags show no sells seen in 48 h; ticker_share: 0 of 428 known flags show no sells seen in 48 h. | data/derived/copies.csv | no_sells_seen | lookalike: 404 of 2124 flags known; ticker_share: 428 of 1120 flags known |
| H7 | lookalike precision 98.04% (50/51); ticker_share precision 54.90% (28/51); either-tier recall 55.32% (78/141). | data/derived/copies.csv, labels/pairs.csv | tier_precision_recall | 209 scored of 220 pairs; 3 unsure, 8 derivative, 0 blank; 118 absent predict negative |
| H8 | 3244 copies; creators: curve 1153, fee_payer 866, unknown 1225; windows: complete 875, no_trades_seen 0, page_cap 71, open 1212, unavailable 1086; names fully searched 7, page capped 50, other 0. | data/derived/copies.csv, data/derived/anchors.csv | coverage | 3244 copy rows; 57 anchor rows |
