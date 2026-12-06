# Money audit: "put in, not sold", rechecked on Solana

The largest buyer who sold nothing (CoinGecko trades) in each of the five QRL lookalikes whose 48-hour window was first measured in the 6 December run and holds more than $20,000 of money put in and not sold. Picked by size, not drawn at random.
For each pair I read the buyer's own token account for the copy over the same 48 hours on public Solana RPC,
with no key, and sort every transaction by what moved. Rerun: `python3 -m census.audit_money check` `--sample docs/audit/qrl_1206/pairs.csv`.

| Result | Pairs |
| --- | --- |
| No sale on chain in the window | 3 of 5 |
| Paid for the copy on chain (SOL or dollar stablecoins) | 5 |
| Bought and burned the copy in one transaction | 0 |
| Sent the copy out of the account (not a sale) | 3 |
| Received the copy without paying (CoinGecko shows a buy of about $0) | 0 |
| No copy moved in the wallet's own accounts (the trade row names the fee payer) | 0 |
| Not read: the wallet has over 1,000 later transactions | 0 |

| Stratum | Wallet | Copy | CoinGecko USD | On chain | SOL paid | Stablecoins paid | First buy |
| --- | --- | --- | --- | --- | --- | --- | --- |
| largest new (QRL) | `2Vh9…NWph` | [QRL](https://solscan.io/token/939jtYn2sEZxoXW5Dmg2Y3NTDJUD9PqQr6DbyWLJpump) | $337,579.95 | buy 1, sent 34 | 4,992.0014 | 0.00 | [tx](https://solscan.io/tx/5qq2BPdkLKNc9e1hY24Q4LNUNB9AHfQTcZ4ixPiLrqDyzxXPPr82YkVu6gNrUYfeYSxB7EHHwNzW5bKBqyC3haYc) |
| largest new (QRL) | `HWMa…7htk` | [QRL](https://solscan.io/token/C6YL8zED8Wf6vZyJ39sdpkPRerKQ56jBpwZdXrepump) | $26,085.46 | buy 38, sale 1 | 198.8147 | 0.00 | [tx](https://solscan.io/tx/5L8yYiMRjhBYi5kEYA2KDuUXcaKvRcXiNPfu9fhexEe6cWmwrBkgs4FPF3sCHCMKWQTtg8Cn7aajRSYzGJy9Wdd4) |
| largest new (QRL) | `3TXS…rCVu` | [QRL](https://solscan.io/token/MExdcmZzFgJ2RZyzd1j43vhmMpVmx3kdt93nZfKpump) | $69,192.28 | buy 1, sent 753 | 1,020.0044 | 0.00 | [tx](https://solscan.io/tx/4FfJqW83yFqnLUeUaNzwLzpq2r9XiYGBmTzbPkZAGjRrScX1bSoMVXi1P9brHQy8BiiEMaroYrWphu3rZkjc56Vf) |
| largest new (QRL) | `8wWF…MiBT` | [QRL](https://solscan.io/token/HCXUT4nEQ9FBCLhf6QNQu2qKirkGFvoYuw8WuQkpump) | $48,000.72 | buy 1, sent 676 | 764.6161 | 0.00 | [tx](https://solscan.io/tx/28ahDaBg7TmU1XtoFMZ1RAwKkLXQYBTFj4Q5BHzsC5GKRhfjLEt2VkWYR4mWW46Ua6TSxzy68ZZpnnzReJ4j9WGE) |
| largest new (QRL) | `5j9n…mqro` | [QRL](https://solscan.io/token/DGA1N9HyXF2EtQcAJhSvJBXS69LihF4kzTnQp3Spump) | $25,725.24 | buy 1, sale 1 | 190.0015 | 0.00 | [tx](https://solscan.io/tx/3v868dJ3UoVALuch4DvB6rdQ3PH9A56FwQyT5Ct9sRAV5KqLQwSBhZxhco9idkBZ5WtJVryjWhGWGYaqVp19cZ4g) |

Buy counts differ from CoinGecko's because a trade row is one swap leg and a transaction can hold several.
A trade row names the transaction's fee payer, so a buy by two signers is filed under one of them. A sale found
here on chain was not among CoinGecko's trade rows under this wallet, although the census read every page.
Nothing here says why anyone bought or moved a token.
