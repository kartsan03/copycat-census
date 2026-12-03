# Copycat Census claims

Counts use anchor/mint pairs unless stated otherwise. Blank values are unknown and excluded.
Definitions and exact values are in `data/derived/summary.json`. Recheck: `python3 -m census.recheck`.

| Claim id | Statement | Source files | Function in census.derived | Count behind claim |
| --- | --- | --- | --- | --- |
| H1 | 1242 lookalikes of 27 coins CoinGecko lists with no Solana address; top: CASHCAT (203), XLM (173), XMR (123). | data/derived/copies.csv | other_chain_lookalikes | 2640 of 2770 listing statuses known |
| H2 | 70 repeat creator wallets. Top wallet BZWLSFPHXmMPCcEJJdRtGS6vaUf4omVLf9AKFHBEywwS: 8 anchors (EUL, EVAA, FIGHT, HBAR, HYPE, MEME, NEAR, RITUAL), 8 distinct mints, 8 with creation signatures. | data/derived/copies.csv | repeat_creators | 1252 eligible creators; 119 have unknown volume |
| H3 | 454 high-volume launcher wallets; 917 of 4236 copies (21.65%) list one in either role. | data/derived/copies.csv | high_volume_launchers | 2361 of 4236 volume statuses known |
| H4 | 0 of 0 measured names have more lookalikes per day after t0 than before, counting copies a search saw within 26 h of launch. | data/derived/anchors.csv | trend_bursts | 0 of 18 eligible names have at least 24 h watched before and 24 h observed after t0 |
| H5 | lookalike: USD put in by buyers who sold nothing USD 620,061.84, of which USD 283,885.51 by wallets whose first buy came in the launch second; 0 had no trades seen; ticker_share: USD put in by buyers who sold nothing USD 152,923.67, of which USD 62,516.62 by wallets whose first buy came in the launch second; 0 had no trades seen. | data/derived/copies.csv | usd_kept_lookalike | 411 of 2770 lookalike copies measured; launch-second split known for 411 of them; 393 of 1466 ticker_share copies measured; launch-second split known for 393 of them |
| H6 | lookalike: 7 of 404 known flags show no sells seen in 48 h; ticker_share: 0 of 428 known flags show no sells seen in 48 h. | data/derived/copies.csv | no_sells_seen | lookalike: 404 of 2770 flags known; ticker_share: 428 of 1466 flags known |
| H7 | lookalike precision 97.78% (88/90); ticker_share precision 59.55% (53/89); either-tier recall 100.00% (141/141). | data/derived/copies.csv, labels/pairs.csv | tier_precision_recall | 209 scored of 220 pairs; 3 unsure, 8 derivative, 0 blank; 41 absent predict negative |
| H8 | 4236 copies; creators: curve 1364, fee_payer 1092, unknown 1780; windows: complete 875, no_trades_seen 0, page_cap 71, open 1670, unavailable 1620; today's search returned 3244, seen earlier but not returned 992 of 2308 first seen on an earlier day, unknown 0; names fully searched 7, page capped 50, other 0. | data/derived/copies.csv, data/derived/anchors.csv | coverage | 4236 copy rows; 57 anchor rows |
| H9 | lookalike: 0 of 0 copies whose token info was read list the coin's own website, X account or Telegram (website 0, X 0, Telegram 0); ticker_share: 0 of 0 copies whose token info was read list the coin's own website, X account or Telegram (website 0, X 0, Telegram 0). | data/derived/copies.csv | coin_link_copies | lookalike: 0 of 2770 token info read; ticker_share: 0 of 1466 token info read |
