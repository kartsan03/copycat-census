/* One pasted Solana mint, classified in the browser the way census/classify.py classifies a pool's base token:
   GeckoTerminal's public token info (no key) against the tracked names in data/check_names.json. Also used by
   node --test; tests/data/mintcheck_cases.json pins it to the Python rules. */
'use strict';
((scope) => {
  const GT = 'https://api.geckoterminal.com/api/v2/networks/solana/tokens/';
  const GOOD_GT_SCORE = 75;
  const SHARED_HOSTS = new Set(('medium.com github.com x.com twitter.com t.me telegram.me linktr.ee youtube.com youtu.be ' +
    'discord.gg discord.com reddit.com facebook.com instagram.com tiktok.com pump.fun dexscreener.com coingecko.com ' +
    'geckoterminal.com google.com notion.site gitbook.io substack.com linkedin.com warpcast.com bitcointalk.org').split(' '));
  const X_HOSTS = new Set(['x.com', 'twitter.com', 'mobile.twitter.com']);
  const TELEGRAM_HOSTS = new Set(['t.me', 'telegram.me']);
  // Python's \b counts any Unicode letter or digit as a word character; JavaScript's counts only ASCII.
  const BRIDGE_NAME = /(?<![\p{L}\p{N}_])(?:allbridge|wormhole|portal|bridged|wrapped|omnibridge)(?![\p{L}\p{N}_])/iu;
  const text = value => (value === null || value === undefined ? '' : String(value));
  const normalize = symbol => text(symbol).toLowerCase().replace(/[^a-z0-9]/g, '');
  function normalizeName(name) {
    const words = text(name).toLowerCase().match(/[a-z0-9]+/g) || [];
    if (words.length > 1 && ['token', 'coin', 'official'].includes(words[words.length - 1])) words.pop();
    return words.join('');
  }
  const copyTier = (anchor, name) =>
    [normalizeName(anchor.name), normalize(anchor.symbol)].includes(normalizeName(name)) ? 'lookalike' : 'ticker_share';
  function urlHost(value) {
    const raw = text(value).trim().toLowerCase();
    if (!raw) return '';
    let host = '';
    try { host = new URL(raw.includes('://') ? raw : 'http://' + raw).hostname; } catch (_) { return ''; }
    return host.startsWith('www.') ? host.slice(4) : host;
  }
  const sharedHost = host => [...SHARED_HOSTS].some(shared => host === shared || host.endsWith('.' + shared));
  function handle(value, hosts) {
    let raw = text(value).trim();
    if (!raw) return '';
    const first = raw.toLowerCase().split('/')[0];
    if (raw.includes('://') || hosts.has(first.startsWith('www.') ? first.slice(4) : first)) {
      if (!hosts.has(urlHost(raw))) return '';
      try { raw = new URL(raw.includes('://') ? raw : 'http://' + raw).pathname.replace(/^\/+|\/+$/g, ''); }
      catch (_) { return ''; }
    }
    return raw.replace(/^@+/, '').split('/')[0].split('?')[0].trim().toLowerCase();
  }
  // The coin's own links that the token info lists, by kind; {} when none; null when the coin's links are unknown.
  function coinLinkValues(info, links) {
    if (!info || !links) return null;
    const found = {};
    const homes = new Set(links.homes);
    const hosts = [...new Set((info.websites || []).map(urlHost))].filter(host => homes.has(host)).sort();
    if (hosts.length) found.website = hosts[0];
    for (const [kind, field, hostSet] of [['x', 'twitter_handle', X_HOSTS], ['telegram', 'telegram_handle', TELEGRAM_HOSTS]]) {
      const own = handle(info[field], hostSet);
      if (links[kind].includes(own)) found[kind] = own;
    }
    return found;
  }
  // classify_token for one tracked name; null when the symbol does not match it.
  function classify(anchor, token, handLabels) {
    const anchorId = normalize(anchor.symbol), symbol = normalize(token.symbol);
    const match = symbol === anchorId ? 'exact' : symbol.includes(anchorId) ? 'near' : null;
    if (!match) return null;
    const label = handLabels.some(([name, mint]) => mint === token.mint && (name === anchorId || name === '*'));
    // Listed: CoinGecko lists the token as a coin of its own (GeckoTerminal's coingecko_coin_id) or for this name.
    const listed = Boolean(token.coin_id) || anchor.official_mints.includes(token.mint);
    const ownIdentity = Boolean(token.coin_id && anchor.coin_ids.includes(token.coin_id));
    const bridge = BRIDGE_NAME.test(text(token.name));
    const trended = anchor.trending_mints.includes(token.mint);
    const classification = label || listed || ownIdentity || trended || (bridge && match === 'exact') ? 'official'
      : match === 'exact' ? 'copy' : 'near';
    const reason = label ? 'hand label' : listed ? 'CoinGecko listing' : ownIdentity ? 'anchor CoinGecko identity'
      : trended ? 'trending token (unlisted)' : classification === 'official' ? 'bridge or wrapped name' : null;
    const found = coinLinkValues(token.info, anchor.links);
    return {anchor: anchor.symbol, match, classification, official_reason: reason,
      tier: classification === 'copy' ? copyTier(anchor, token.name) : null,
      lists_coin_links: found === null ? null : Object.keys(found).sort(), coin_link_values: found};
  }
  // GeckoTerminal /info attributes -> the token fields the census reads (fetch.parse_token_info).
  function tokenFrom(mint, attributes) {
    if (!attributes || attributes.address !== mint) return null;
    const score = attributes.gt_score;
    const gtScore = typeof score === 'number' && Number.isFinite(score) ? score : null;
    return {mint, symbol: text(attributes.symbol), name: attributes.name ?? attributes.symbol ?? '',
      coin_id: attributes.coingecko_coin_id || null, gt_score: gtScore,
      good_gt_score: gtScore === null ? null : gtScore >= GOOD_GT_SCORE,
      info: {websites: (Array.isArray(attributes.websites) ? attributes.websites : []).filter(url => typeof url === 'string' && url),
        twitter_handle: attributes.twitter_handle || null, telegram_handle: attributes.telegram_handle || null}};
  }
  // Every tracked name the token matches, exact matches first, then by symbol.
  function check(mint, attributes, index) {
    const token = tokenFrom(mint, attributes);
    if (!token) return null;
    const matches = index.names.map(anchor => classify(anchor, token, index.hand_labels || [])).filter(Boolean)
      .sort((a, b) => (a.match === b.match ? 0 : a.match === 'exact' ? -1 : 1) || (a.anchor < b.anchor ? -1 : a.anchor > b.anchor ? 1 : 0));
    const {info, ...shown} = token;
    return {...shown, websites: info.websites, twitter_handle: info.twitter_handle, telegram_handle: info.telegram_handle, matches};
  }
  // One keyless read; {status: 'listed', attributes} | {status: 'not_listed'} | {status: 'busy'} | {status: 'error'}.
  async function readInfo(mint, fetcher = globalThis.fetch) {
    let response;
    try { response = await fetcher(GT + encodeURIComponent(mint) + '/info', {headers: {Accept: 'application/json'}, credentials: 'omit'}); }
    catch (_) { return {status: 'error'}; }
    if (response.status === 404) return {status: 'not_listed'};
    if (response.status === 429) return {status: 'busy'};
    if (!response.ok) return {status: 'error'};
    try {
      const body = await response.json();
      const attributes = body && body.data && body.data.attributes;
      return attributes && attributes.address === mint ? {status: 'listed', attributes} : {status: 'error'};
    } catch (_) { return {status: 'error'}; }
  }
  const api = {GT, GOOD_GT_SCORE, normalize, normalizeName, copyTier, urlHost, sharedHost, handle, coinLinkValues,
    classify, tokenFrom, check, readInfo};
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
  else scope.CensusMintCheck = api;
})(globalThis);
