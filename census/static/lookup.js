/* One pasted mint, two reads in parallel: GeckoTerminal's token info, live and keyless, classified in this browser with
   the census rules (mintcheck.js), and the mint's row in the daily feed, proved against the day's receipt (receipt.js).
   Used by the home page's lookup bar and the check page. Nothing is sent anywhere but GeckoTerminal and this site. */
'use strict';
(() => {
  const M = window.CensusMintCheck, R = window.CensusReceipt;
  const root = document.documentElement;
  const prefix = root.dataset.prefix || '';
  const BASE58 = /^[1-9A-HJ-NP-Za-km-z]{32,44}$/;
  let namesRequest;
  function names() {
    if (!namesRequest) {
      namesRequest = fetch(`${prefix}data/check_names.json`, {credentials: 'omit'})
        .then(response => { if (!response.ok) throw new Error('Name list unavailable.'); return response.json(); })
        .catch(error => { namesRequest = undefined; throw error; });
    }
    return namesRequest;
  }
  const short = key => (key && key.length > 9 ? `${key.slice(0, 4)}…${key.slice(-4)}` : key || '');
  const slug = anchor => anchor.toLowerCase().replace(/[^a-z0-9]/g, '') || 'unnamed';
  const LINKS = {website: 'website', x: 'X account', telegram: 'Telegram'};
  const listText = items => (items.length < 2 ? items.join('') : `${items.slice(0, -1).join(', ')} and ${items[items.length - 1]}`);
  function node(tag, text = '', className = '') {
    const item = document.createElement(tag);
    if (text) item.textContent = text;
    if (className) item.className = className;
    return item;
  }
  function link(text, href, className = '') {
    const a = node('a', text, className); a.href = href; a.rel = 'noopener noreferrer'; return a;
  }
  function chip(state, text) {
    const span = node('span', '', `state ${state}`); span.append(node('i'), document.createTextNode(text)); return span;
  }
  /* -> {mint, ms, live: {status, result}, feed: receipt verify result} */
  async function lookup(mint, {shown = null, rpc = null} = {}) {
    const started = performance.now();
    const [live, index, feed] = await Promise.all([
      M.readInfo(mint), names().catch(() => null),
      R.verify(mint, {base: `${prefix}data/feed/v1/`, shown, rpc})]);
    const ms = Math.round(performance.now() - started);
    const result = live.status === 'listed' && index ? M.check(mint, live.attributes, index) : null;
    return {mint, ms, live: {status: index ? live.status : 'error', result}, feed};
  }
  // The one line a reader needs first, from the live read, then the feed row when GeckoTerminal has no answer.
  function verdict(answer) {
    const result = answer.live.result, row = answer.feed.row;
    const match = result && result.matches[0];
    if (match && match.classification === 'official') {
      return {tone: 'official', text: `Listed coin: CoinGecko lists this token for $${match.anchor} (${match.official_reason}).`};
    }
    if (match && match.classification === 'copy') {
      const links = (match.lists_coin_links || []).map(kind => LINKS[kind] || kind);
      return {tone: 'copy', text: `Lookalike of $${match.anchor}: CoinGecko does not list this address for that coin` +
        (links.length ? `, yet it carries the coin’s own ${listText(links)}.` : '.')};
    }
    if (match) return {tone: 'near', text: `Near match to $${match.anchor}: the name is close, the ticker is not the same.`};
    if (row) return {tone: 'copy', text: `In the feed as a ${row.tier === 'ticker_share' ? 'ticker share' : 'lookalike'} of $${row.anchor}.`};
    if (result && result.coin_id) return {tone: 'official', text: `CoinGecko lists this token as its own coin (${result.coin_id}); it does not copy a tracked name.`};
    if (result) return {tone: 'none', text: `No tracked name matches “${result.symbol}”. Absence from the census is not a safety check.`};
    if (answer.live.status === 'not_listed') return {tone: 'none', text: 'GeckoTerminal has no token at this address yet, and it is not in the feed.'};
    if (answer.live.status === 'busy') return {tone: 'none', text: 'GeckoTerminal is rate-limiting this browser; try again in a minute.'};
    return {tone: 'none', text: 'GeckoTerminal could not be read just now, and the mint is not in the feed.'};
  }
  const FEED_STATE = {valid: 'Receipt valid', altered: 'Row altered', absent: 'Not in the feed', unavailable: 'Receipt unavailable'};
  const ANCHOR_STATE = {pending: 'Anchor pending', recorded: 'Memo recorded', anchored: 'Anchored on Solana', mismatch: 'Memo mismatch'};
  // Compact panel for the home page; the check page adds the proof details below it.
  function summary(answer, {full = false} = {}) {
    const panel = node('div', '', 'demo-result');
    const line = verdict(answer);
    panel.append(node('p', line.text, 'verdict-line'));
    const result = answer.live.result, feed = answer.feed;
    const facts = node('p', '', 'meta');
    const parts = [];
    if (result) {
      parts.push(result.name || result.symbol);
      if (result.gt_score !== null) parts.push(`GT Score ${Math.round(result.gt_score)}${result.good_gt_score ? '' : ` (${M.GOOD_GT_SCORE} or more passes)`}`);
    }
    if (!feed.row && result && result.matches[0] && result.matches[0].classification === 'copy') parts.push('not in the daily list yet, classified live');
    facts.textContent = parts.join(' · ');
    panel.append(facts);
    const states = node('div', '', 'states');
    states.append(chip(feed.state, FEED_STATE[feed.state] || feed.state));
    if (feed.anchor) states.append(chip(feed.anchor.state, ANCHOR_STATE[feed.anchor.state]));
    panel.append(states);
    const next = node('p', '', 'meta');
    const match = result && result.matches[0];
    if (!full) next.append(link('Open the full check', `${prefix}check.html?mint=${encodeURIComponent(answer.mint)}`));
    if (match || feed.row) {
      if (!full) next.append(document.createTextNode(' · '));
      next.append(link(`All $${(match || feed.row).anchor} lookalikes`, `${prefix}names/${slug((match || feed.row).anchor)}.html`));
    }
    next.append(document.createTextNode(' · '), link('Solscan', `https://solscan.io/token/${encodeURIComponent(answer.mint)}`));
    panel.append(next);
    return panel;
  }
  // The proof behind the feed row: its state, the Solana anchor and a one-field change to try in sight; the hashes
  // (day root, shard, rules) and the read details one tap away.
  function receipt(answer) {
    const feed = answer.feed, box = node('div', '', 'receipt');
    box.append(node('h3', 'Feed receipt & tamper test'));
    const dl = node('dl'), hashes = node('dl');
    const add = (title, value, code = false, list = dl) => {
      list.append(node('dt', title));
      const dd = node('dd', value || '–', value ? (code ? 'code' : '') : 'muted'); list.append(dd); return dd;
    };
    add('Row', FEED_STATE[feed.state] || feed.state);
    if (feed.reasons && feed.reasons.length) add('Why', feed.reasons.join('; '));
    add('Feed', feed.snapshot_date ? `feed/v1 of ${feed.snapshot_date}` : null, false, hashes);
    if (feed.row) add('First seen', String(feed.row.first_seen_at || '').slice(0, 10) || null, false, hashes);
    if (Number.isFinite(answer.ms)) add('Live read', `${answer.ms} ms, GeckoTerminal, no key`, false, hashes);
    add('Day root', feed.root, true, hashes);
    add('Previous day root', feed.previous_root, true, hashes);
    add('Shard', feed.shard ? `${feed.shard}.jsonl · sha256 ${feed.shard_sha256 || '–'}` : null, true, hashes);
    add('Rules hash', feed.rules_sha256, true, hashes);
    const anchor = feed.anchor;
    const dd = add('Solana anchor', anchor ? ANCHOR_STATE[anchor.state] : null);
    if (anchor && anchor.signature) {
      const cluster = anchor.cluster && anchor.cluster !== 'mainnet-beta' ? `?cluster=${encodeURIComponent(anchor.cluster)}` : '';
      dd.append(document.createTextNode(' · '), link('memo transaction', `https://solscan.io/tx/${encodeURIComponent(anchor.signature)}${cluster}`));
    } else if (anchor && anchor.state === 'pending') dd.append(document.createTextNode(' · the day root is not written to Solana yet'));
    box.append(dl);
    const more = node('details', '', 'hashes');
    more.append(node('summary', 'Hashes and read details'), hashes);
    if (feed.row) {
      const button = node('button', 'Change one field and check again'), out = node('div', '', 'result');
      button.type = 'button';
      button.addEventListener('click', async () => {
        button.disabled = true;
        const changed = feed.row.tier === 'lookalike' ? 'ticker_share' : 'lookalike';
        try {
          const altered = await R.verify(answer.mint, {base: `${prefix}data/feed/v1/`, alter: row => ({...row, tier: changed})});
          out.replaceChildren(chip(altered.state, FEED_STATE[altered.state] || altered.state),
            node('p', `Tier set to ${changed.replace('_', ' ')} in this browser only: ${altered.reasons.join('; ') || 'no difference found'}.`, 'meta'));
        } finally { button.disabled = false; }
      });
      box.append(button, out);
    }
    box.append(more);
    return box;
  }
  function wire(form, input, output, {full = false, onAnswer = null} = {}) {
    async function run() {
      const mint = input.value.trim();
      output.replaceChildren();
      if (!BASE58.test(mint)) { output.append(node('p', 'Paste a Solana token mint: 32 to 44 letters and digits.', 'verdict-line')); return null; }
      const waiting = node('div', '', 'demo-result');
      waiting.append(node('p', `Reading ${short(mint)} from GeckoTerminal and the feed receipt`, 'meta'), node('div', '', 'shimmer'));
      output.append(waiting);
      const button = form.querySelector('button[type=submit]');
      if (button) button.disabled = true;
      try {
        const answer = await lookup(mint);
        output.replaceChildren(summary(answer, {full}));
        if (onAnswer) await onAnswer(answer, output);
        return answer;
      } catch (_) {
        output.replaceChildren(node('p', 'The check could not finish just now; try again in a minute.', 'verdict-line'));
        return null;
      } finally { if (button) button.disabled = false; }
    }
    form.addEventListener('submit', event => { event.preventDefault(); run(); });
    return run;
  }
  window.CensusLookup = {lookup, verdict, summary, receipt, wire, chip, short, FEED_STATE, ANCHOR_STATE, node, link};
  const hero = document.getElementById('hero-check');
  if (hero) wire(hero, document.getElementById('hero-mint'), document.getElementById('hero-result'));
})();
