'use strict';

const feed = require('../_feed_index.json');
const B58 = '123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz';
const HEADERS = {
  'Access-Control-Allow-Origin': '*',
  'Access-Control-Allow-Methods': 'GET,POST,PUT,OPTIONS',
  'Access-Control-Allow-Headers': 'Content-Type, Authorization, Content-Encoding, Accept-Encoding',
  'X-Action-Version': '2.4',
  'X-Blockchain-Ids': 'solana:5eykt4UsFv8P8NJdTREpY1vzqKqZKvdpKuc147dw2N9d',
  'Content-Type': 'application/json; charset=utf-8'
};

function validAddress(address) {
  if (typeof address !== 'string' || address.length < 32 || address.length > 44) return false;
  let value = 0n;
  for (const char of address) {
    const digit = B58.indexOf(char);
    if (digit < 0) return false;
    value = value * 58n + BigInt(digit);
  }
  let bytes = address.match(/^1*/)[0].length;
  while (value) { bytes++; value >>= 8n; }
  return bytes === 32;
}

module.exports = async (req, res) => {
  for (const [name, value] of Object.entries(HEADERS)) res.setHeader(name, value);
  function send(status, body) { res.statusCode = status; res.end(JSON.stringify(body)); }
  if (req.method === 'OPTIONS') return send(200, {});
  if (!['GET', 'POST'].includes(req.method)) return send(405, {message: 'Use GET or POST.'});
  const host = req.headers?.host || 'localhost';
  const icon = `https://${host}/assets/blink.svg`;
  const title = 'Copycat Census';
  if (req.method === 'GET') return send(200, {
    type: 'action', icon, title, description: `Checks a Solana mint against the ${feed.snapshot_date} census of lookalike tokens. Data: CoinGecko API, GeckoTerminal.`, label: 'Check',
    links: {actions: [{type: 'post', label: 'Check mint', href: '/api/actions/is-copy?mint={mint}',
      parameters: [{name: 'mint', label: 'Token mint address', required: true}]}]}
  });
  const query = req.query || Object.fromEntries(new URL(req.url, 'http://localhost').searchParams);
  const mint = query.mint;
  if (!validAddress(mint)) return send(400, {message: 'Mint must be a base58 address decoding to 32 bytes.'});
  const row = feed.mints[mint];
  let description = `Not in this census (${feed.snapshot_date}). Absence is not a clearance.`;
  if (row) {
    const [anchor, tier, links, launch, seen, creator, , name] = row;
    const identity = tier === 'lookalike' ? `Lookalike of $${anchor} (${name || anchor})` : tier === 'ticker_share' ?
      `Same ticker as $${anchor}, different name` : `In this census for $${anchor}; tier unknown`;
    const listed = links === null ? "Coin's own links: unknown" : links.length ?
      "Lists the coin's own " + links.map(kind => ({website: 'website', x: 'X', telegram: 'Telegram'}[kind])).join(', ') :
      "Lists none of the coin's own website, X or Telegram";
    const slug = anchor.toLowerCase().replace(/[^a-z0-9]/g, '') || 'unnamed';
    const short = creator ? creator.slice(0, 6) + '…' + creator.slice(-4) : 'unknown';
    description = `${identity}. ${listed}. Launch: ${launch?.slice(0, 10) || 'unknown'}. First seen: ${seen?.slice(0, 10) || 'unknown'}. ` +
      `Creator: ${short}. Feed: ${feed.snapshot_date}. Observed candidates. https://${host}/names/${slug}.html#mint-${mint}`;
  }
  description += ' Data: CoinGecko API, GeckoTerminal.';
  // Keep the read-only inline result shape here until client support is checked on the deployed preview.
  return send(200, {type: 'post', links: {next: {type: 'inline', action: {type: 'completed', icon, title, description, label: 'Checked'}}}});
};
