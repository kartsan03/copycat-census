# Money audit: "put in, not sold", rechecked on Solana

A fixed sample of 30 buyer-copy pairs (seed 1205) from the 111,047 that the census counts as
putting money into a lookalike and selling nothing in its first 48 hours (CoinGecko trades). For each pair I read
the buyer's own token account for the copy over the same 48 hours on public Solana RPC, with no key, and sort every
transaction by what moved. Rerun: `python3 -m census.audit_money check`.

| Result | Pairs |
| --- | --- |
| No sale on chain in the window | 27 of 28 |
| Paid for the copy on chain (SOL or dollar stablecoins) | 21 |
| Bought and burned the copy in one transaction | 4 |
| Sent the copy out of the account (not a sale) | 7 |
| Received the copy without paying (CoinGecko shows a buy of about $0) | 5 |
| No copy moved in the wallet's own accounts (the trade row names the fee payer) | 2 |
| Not read: the wallet has over 1,000 later transactions | 2 |

| Stratum | Wallet | Copy | CoinGecko USD | On chain | SOL paid | Stablecoins paid | First buy |
| --- | --- | --- | --- | --- | --- | --- | --- |
| largest | `9nPH…4mzs` | [Warren](https://solscan.io/token/kEDxUFqsj8sfk7NYBG3iQQPycupjLyRvw8jRzGzpump) | $355,665.84 | buy 1, sent 668 | 5,048.3246 | 0.00 | [tx](https://solscan.io/tx/3ukEJ7sKtBZ876FgvnUQr8Ex1eTwoWnsnnERmArXKCLojagcPkJA9hELy9X2dGuEo4R2rgGeVrttjeXrffaUCnEw) |
| largest | `EkFz…d7xL` | [QTC](https://solscan.io/token/cK96PsrzZKpuD41bczo5Qxn4mdqiCwJGq6CjwBEpump) | $91,547.81 | buy 1, sent 669 | 914.5964 | 0.00 | [tx](https://solscan.io/tx/5qXBBp9QvNz8V9FFV2q3EYj7rhx4B71zsTdn2MW3VMoWCAuU7RUzKSi7jBJQVbVJFnpvvM1p8RNNXDAvkrFrmEbC) |
| largest | `JaUB…rbbR` | [CATE](https://solscan.io/token/fvbmfgcmSEc9qh5stN9UZYSc8j1cPZmorH2NunEpump) | $60,310.91 | buy 1, sent 655 | 862.6415 | 0.00 | [tx](https://solscan.io/tx/3kFiHPeAQi2jhUuEoDtTQuuXGpD7JA6V6aqQspbKuQfpb96CyLceFCbWsvMG8bUkz934KbHY98CCeMqMX557BsCG) |
| largest | `2CjK…HqNZ` | [HBAR](https://solscan.io/token/5BEztEbJgDxriQ2L3o4NTR1uc5Mcasv39MoM7gqjpt96) | $60,303.88 | buy 3 | 700.0000 | 0.00 | [tx](https://solscan.io/tx/5swtqYTHrxesiksHpP7xJvTZx9TR4b7TABptipAZF4Y4wH2Mj7ugyigMX1TYcQ9XgqJS7wciKHvaWwDKEzYzckSd) |
| largest | `3ADU…xz5p` | [HBAR](https://solscan.io/token/Ec2jCXT2Q2WsgJgCDdmsMnkJ4Q6jXHXpBtjEZcwLN2fu) | $50,027.52 | buy 8 | 0.0001 | 50,025.00 | [tx](https://solscan.io/tx/3LDMdPX6nZJCEQuhs4vYafEFN7L9YPbpRqkQh7Qmwrrhu1yeoLdrH4Km5VF7DTRzGRxQoK4HZpRgYgEyhmcwCVAR) |
| largest | `3ADU…xz5p` | [XMR](https://solscan.io/token/HWU6fi71u6ykTKa6KjXWtzaL8QMKuURne93CA5KTnazE) | $19,993.66 | buy 5 | 0.0001 | 20,010.00 | [tx](https://solscan.io/tx/4xJospxvzWnc1AaLpXJzxLaVpsynsEdTkaPeBjaLQc77Er3R9ctBq58YE2t1ydV2zMq3FjJvdAmtBo5vY88hA8Lw) |
| largest | `8cJH…i6iA` | [HBAR](https://solscan.io/token/THZVbznfZidaUd589Tm3GQBRvJ5sGBip5jPYjx6o4je) | $17,951.86 | buy 1 | 200.0015 | 0.00 | [tx](https://solscan.io/tx/g8KZMYu9Fe5GAv31tbPHgm3sevtCcaryXpPo3rgDHvLS1EJwrwADcKbH7jdxhA6fcVjjbZ23NGA9bRswnwHYwVz) |
| largest | `UifA…UDkP` | [XMR](https://solscan.io/token/C38B3WFjXov1uEfnY3BcxWBnpRKV9cyxyTLN5GwpSeZK) | $11,328.01 | buy 5 | 0.0001 | 11,332.11 | [tx](https://solscan.io/tx/2NZ7Qw6vrdA98mS2KbcokJ2tAexLGwN8EyFAn2uU6bxjQBBkMWKi1GuWEQXf9CPw2S9Set12JWZop8tkswV3LqEy) |
| largest | `7G2D…WMEc` | [HBAR](https://solscan.io/token/8A43CWGxRdt6oSvzdBESJHchwzuU1g7gtbHGxt9Cjxy5) | $11,309.29 | buy 3 | 150.0015 | 0.00 | [tx](https://solscan.io/tx/3M7riHVdihC7AaVPYcZzdB27xWkijmmRvpavpYGoPUFEzEDT1AzP541pz8WQ46mLidC3sYZmEx9poo8itP4N67rP) |
| largest | `GtVe…uSGJ` | [HBAR](https://solscan.io/token/7cpPCNcg1G6BKGDqVM4SfssoL2ube3WzEomm8RDopump) | $9,995.67 | buy 4 | 0.0001 | 10,000.02 | [tx](https://solscan.io/tx/27gjDeb7CChHT1Cv2FakKfQTRJg7jkenJiHNdxpEp5xgbo869xq7QKE2Vd1ghQ24L9k8xcXJgbLj7Pc2iCkQL7Cg) |
| launch second | `coco…tkg4` | [FIONA](https://solscan.io/token/FoKwSkmey6x5gK3Xw5HSidQwYkEVJBnH8VFds428C5jw) | $0.00 | not read: the wallet has over 1,000 later transactions | 0.0000 | 0.00 | – |
| launch second | `27HF…M3MX` | [Jellykit](https://solscan.io/token/FP8XdNV8TCvarcxfx2SqCM6NwKryD1uiFih45Qh6b9r2) | $0.00 | burned 1, received 1 | 0.0000 | 0.00 | – |
| launch second | `4eUz…yH1V` | [RIVER](https://solscan.io/token/HPGM7psxgxdevyBAq8eDetsueApjUhSX4rkg7LTqpump) | $77.01 | buy 1, sale 1 | 0.7441 | 0.00 | [tx](https://solscan.io/tx/db9xmcVV1YXr53rp28kH2bsqmSfPX4fujE51ifMeBdb6xEutSzYQzwRYXGSsGZNw7EBtB8tV5Hvea4usoP1E18m) |
| launch second | `Fn9n…8ELr` | [CATE](https://solscan.io/token/DqRcZaHU2RwDL66NyVL7sjQJiYjNy899weZ7Z7BDefNr) | $0.01 | received 2 | 0.0000 | 0.00 | – |
| launch second | `FAZn…C3uT` | [Jellykit](https://solscan.io/token/2spAnLJeU4sbjH2sBubinh4iT9WhV1LmsffzgpfActda) | $0.00 | burned 1, buy 1 | 0.0061 | 0.00 | [tx](https://solscan.io/tx/bNqhcknwWn6TzHgqtecokV62AzYMkJ2TdFiTuQQDKH9H25kAB8AuY4b4TvkUudrXSgcGLsq67t3NLgftEskQ5dB) |
| launch second | `BdNo…UGrW` | [Jellykit](https://solscan.io/token/HGsgFFvrFR3r7mjhcpvuE8Ge94JRsBz7UwpBtZjyCwMZ) | $0.38 | wallet's own history | 0.0000 | 0.00 | – |
| launch second | `27HF…M3MX` | [mihao](https://solscan.io/token/HmtrSw6c4QmCNJDb9HCuXg6ZByPaPtQ3gsJ66SESSaeP) | $0.00 | received 1 | 0.0000 | 0.00 | – |
| launch second | `Fn9n…8ELr` | [CATE](https://solscan.io/token/6Zn39aV2So4TtmJswQegvtFZNNCD7DwDJy7Q3PDyYive) | $0.00 | received 1 | 0.0000 | 0.00 | – |
| launch second | `Fn9n…8ELr` | [JOB](https://solscan.io/token/4FkBem6JF8AytFqxfXc6oj9iwAQDfxPLwo2P1fUb2BXv) | $0.01 | received 2 | 0.0000 | 0.00 | – |
| launch second | `Cpwh…fShk` | [TERMINUS](https://solscan.io/token/4DXENkZkBjd5h3oZMvwatagS6PdgNsWERuoauhnr1hD4) | $0.56 | wallet's own history | 0.0000 | 0.00 | – |
| later, $100 or more | `4ULU…Ec68` | [CLAUDIA](https://solscan.io/token/3VbmhAbgRYskVGYb95RCNL8oeJDvpYznjUWJYT3hASCy) | $110.78 | buy 1, sent 1 | 1.5387 | 0.00 | [tx](https://solscan.io/tx/55s6nmGsUT9WeeymmNjdKUtzbuBzXJ34VNKgdCpwrBSgJaFKzGw241nwJaWD7EnosP3bQ2DfQThoHCwFYfVNnRSZ) |
| later, $100 or more | `HoeB…Tr1V` | [CATE](https://solscan.io/token/65BAb7gBF9yatKTHg6WmoCFpN9t7XVwuNopYtNBnbTSj) | $268.44 | bought and burned in one transaction 15 | 3.7550 | 0.00 | [tx](https://solscan.io/tx/3irVuG6HmncjHfNfTY2eewyvxS24eHf2HRmhxNRngWJFqPazbdTmifmRNkwr7dfUYciXgX8E1VzSUmPZ3eyLSN4G) |
| later, $100 or more | `CH7G…REQk` | [BUFFETT](https://solscan.io/token/FDqob7owXZsq5afZGmdvCRs8XGE1bnCahro9gG3spump) | $215.07 | buy 1, sent 2 | 3.0347 | 0.00 | [tx](https://solscan.io/tx/4CxYhnRMXJseH2BSStvSNQVJDANXSMaHqHzfzFfkdMUomxc3bx3GLfVMSTFg1LU8UePQS6q1Nq4bCDGogW4arHR1) |
| later, $100 or more | `3bkN…uSMM` | [CATE](https://solscan.io/token/3kWrNs9kujrEoUat9EZJjP6zaRN9SsuVjPKS6Mw7WuyT) | $359.69 | bought and burned in one transaction 15 | 4.9690 | 0.00 | [tx](https://solscan.io/tx/2UkEfX2otNGbiGu9D1gnoZ1nq476wM9YbjfuSsqyMmWVQM89B7okA2ohpUQyCeYWh2frMidK54u5Kw2srh4bdbPe) |
| later, $100 or more | `EPDx…Xsmd` | [RITUAL](https://solscan.io/token/BnTCDynAg2Abham1zcepfoxhD1y8E4oiFZvdFStNpump) | $172.03 | buy 1, sent 1 | 2.4464 | 0.00 | [tx](https://solscan.io/tx/2P2UuLN9NiY26LR4xA137UGYJac4F1UB2fvrdkWSSFs2FECHx2LGX69DBDMwtmvo38R95A3dUKtFuafSxBzzN36n) |
| later, $100 or more | `DwwG…M1cv` | [Warren](https://solscan.io/token/CMFzocVYnr2aK8L48Fspr5fCPcbzP7Fx8UNVaVPenKos) | $347.53 | bought and burned in one transaction 15 | 4.8620 | 0.00 | [tx](https://solscan.io/tx/3uTGr4beYHPE3HG632wkkaszxHX28tzaGpibQ39KhUPWbGteZmXkVesaF8D6XfMEeg8WuHL2WCqiRKT66DQbtuHb) |
| later, $100 or more | `5rkS…ssdh` | [FIONA](https://solscan.io/token/5kpHB8xoruKHJRigE6FHTG2gZcrPSWWn8u4N7uS9pump) | $186.31 | not read: the wallet has over 1,000 later transactions | 0.0000 | 0.00 | – |
| later, $100 or more | `C2by…YXqv` | [CATE](https://solscan.io/token/8TCNTUg3QgsHYQUgkiMMTEwFA7tuk1kea9GVzz21RnyD) | $104.40 | buy 1 | 1.4281 | 0.00 | [tx](https://solscan.io/tx/CWaC3gVQY1rCWWj8Jxk8hLpBXau3VvTSTyJzHcPoJBBVVuNduz1ftaU7XptoNJGtHiVhYKuvny436W7YkYFY8ji) |
| later, $100 or more | `Cb3g…rL4j` | [GRAM](https://solscan.io/token/4ooDXnJZbGUoQJdVU5XoYiQMTbqk7tZiwDd8RYDLgP58) | $256.40 | bought and burned in one transaction 15 | 3.5490 | 0.00 | [tx](https://solscan.io/tx/5D8xFuJi17CK8QTeiuSQbjps93gbYet8nKvVtg8uNB1BJiHiLhEBZtaMWWRXmEStQnRJ21SqRSj491Pq1aVL8Cx3) |
| later, $100 or more | `C6Ni…qUJi` | [CLAUDIA](https://solscan.io/token/3VbmhAbgRYskVGYb95RCNL8oeJDvpYznjUWJYT3hASCy) | $115.98 | buy 1, sent 1 | 1.6350 | 0.00 | [tx](https://solscan.io/tx/foHRmsUZTTofMDvzUazfsKuuK8uw8VhydNj8E9trZfTSKPFLkotexntW6JTbf9YF1FZTwMipGDqbNFkVaTNuXXP) |

Buy counts differ from CoinGecko's because a trade row is one swap leg and a transaction can hold several.
Nothing here says why anyone bought or moved a token.
