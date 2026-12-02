# Label rubric for `labels/pairs.csv`

Each row is one (anchor, mint) pair the census found by ticker search. One label per row, with the evidence in `note`.
Labels were written before looking at the census's own classification or tier.

## Labels
- **official**: the mint is the anchor coin's own token on Solana. Evidence, any one: CoinGecko lists this
  address under the coin's Solana platform; the project's own site or docs link this address; it is a known bridged
  or wrapped version of the coin (Wormhole/Portal, Allbridge, OmniBridge), named as such.
- **copy**: not official, uses the anchor's ticker, and its name refers to the anchor: the same name, the ticker
  as the name, or a recognisable play on the name ("WURLD LIBERTY" for World Liberty Financial).
- **namesake**: not official, same ticker, and the name does not refer to the anchor: a different project or meme
  that shares the letters (a cat called "Mon", a joke expansion of the letters), a token CoinGecko lists as a
  different coin, or a same-named token launched before the anchor itself existed.
- **derivative**: refers to the anchor but under a different ticker ("Baby Claudia", ticker BABYCLAUDIA). The census
  counts same-ticker tokens only, so derivatives are reported, never scored.
- **unsure**: the evidence does not settle it. Reported, never scored.

## Evidence order
1. CoinGecko coin list (is this address listed, and under which coin).
2. The token's name and ticker against the anchor's name and ticker.
3. Only where 1-2 leave it open (bridged or wrapped names, launch order for very new names): the CoinGecko or
   GeckoTerminal page for the address, the project's own docs, a Solana explorer. The URL goes in the note.
