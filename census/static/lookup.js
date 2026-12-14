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
  /* Why the census sets a matched token aside, read from the tracked name's own entry in the name list. mintcheck.js
     (the pre-registered rules, hash-pinned) calls several things "official"; only one of them is CoinGecko listing this
     exact address for the tracked coin. -> {exact_anchor_mint, evidence: 'anchor_mint' | 'anchor_coin_id' |
     'other_coin' | 'hand_label' | 'trending' | 'wrapper' | 'other' | null} */
  function evidenceOf(match, result, index) {
    const anchor = index && Array.isArray(index.names) ? index.names.find(name => name.symbol === match.anchor) : null;
    const exact = Boolean(anchor && (anchor.official_mints || []).includes(result.mint));
    if (match.classification !== 'official') return {exact_anchor_mint: exact, evidence: null};
    const id = result.coin_id;
    const evidence = exact ? 'anchor_mint' : id && anchor && (anchor.coin_ids || []).includes(id) ? 'anchor_coin_id'
      : id ? 'other_coin' : match.official_reason === 'hand label' ? 'hand_label'
        : match.official_reason === 'trending token (unlisted)' ? 'trending'
          : match.official_reason === 'bridge or wrapped name' ? 'wrapper' : 'other';
    return {exact_anchor_mint: exact, evidence};
  }
  /* -> {mint, ms, live: {status, result}, feed: receipt verify result} */
  async function lookup(mint, {shown = null, rpc = null, memoFallback = undefined} = {}) {
    const started = performance.now();
    const fallback = memoFallback !== undefined ? memoFallback : rpc ? async sig => {
      const response = await fetch(`${prefix}api/memo?sig=${encodeURIComponent(sig)}`, {credentials: 'omit'});
      return response.ok ? response.json() : null;
    } : null;
    const [live, index, feed] = await Promise.all([
      M.readInfo(mint), names().catch(() => null),
      R.verify(mint, {base: `${prefix}data/feed/v1/`, shown, rpc, memoFallback: fallback})]);
    const ms = Math.round(performance.now() - started);
    const result = live.status === 'listed' && index ? M.check(mint, live.attributes, index) : null;
    if (result) result.matches = result.matches.map(match => ({...match, ...evidenceOf(match, result, index)}));
    return {mint, ms, live: {status: index ? live.status : 'error', result}, feed};
  }
  /* What a set-aside ("official") match may say: the title, the registry's word on this address, the one-line reason
     and the lens note. "The real $X" and "Lists this address" only when the tracked coin's CoinGecko entry lists this
     exact address. */
  function setAside(match, result) {
    const name = `$${match.anchor}`, id = result && result.coin_id;
    const unlisted = ['Not this address', 'no'];
    switch (match.exact_anchor_mint === true ? 'anchor_mint' : match.evidence) {
      case 'anchor_mint': return {tone: 'official', title: `The real ${name}`, registry: ['Lists this address', 'yes'],
        text: `Listed coin: CoinGecko lists this address for ${name}.`, lens: 'Listed by CoinGecko as the coin’s own token'};
      case 'anchor_coin_id': return {tone: 'aside', title: `Linked to ${name}’s CoinGecko coin`, registry: ['Coin linked, address not listed', ''],
        text: `GeckoTerminal links this address to CoinGecko’s ${id}, but that coin’s entry does not list it, so it is not confirmed as ${name}; the census sets it aside rather than counting a copy.`,
        lens: `Linked to ${id}; CoinGecko does not list this address for ${name}`};
      case 'other_coin': return {tone: 'listed', title: 'Another listed coin', registry: [`Lists it as ${id}`, ''],
        text: `CoinGecko lists this address as another coin, ${id}, not as ${name}; the census does not count it as a copy.`,
        lens: `Listed by CoinGecko as ${id}, not ${name}`};
      case 'hand_label': return {tone: 'aside', title: `Hand-labelled, not a copy of ${name}`, registry: unlisted,
        text: `A hand label in the census marks this address as not a copy of ${name}; CoinGecko does not list it for that coin.`,
        lens: `Hand label: not a copy of ${name}; not listed by CoinGecko`};
      case 'trending': return {tone: 'aside', title: `Trending ${name}, not listed`, registry: unlisted,
        text: `This address trended on GeckoTerminal as ${name}, so the census keeps it as the name’s reference rather than a copy; CoinGecko does not list it.`,
        lens: `Trended as ${name}; CoinGecko does not list this address`};
      case 'wrapper': return {tone: 'aside', title: `Bridged or wrapped ${name}`, registry: unlisted,
        text: `Its name says bridged or wrapped, so the census sets it aside rather than counting a copy; CoinGecko does not list this address for ${name}.`,
        lens: `Bridged or wrapped name; CoinGecko does not list this address for ${name}`};
      default: return {tone: 'aside', title: `Set aside, not a copy of ${name}`, registry: id ? [`Lists it as ${id}`, ''] : unlisted,
        text: `The census sets this address aside (${match.official_reason || 'rule exception'}); CoinGecko does not confirm it as ${name}.`,
        lens: `Set aside; not confirmed as ${name}`};
    }
  }
  /* What the feed receipt alone may say. A feed row is evidence only from a valid receipt; absence only from a receipt
     that was read and lacks the mint. A receipt that could not be read, or one that does not verify, says neither. */
  const verifiedRow = feed => (feed && feed.state === 'valid' ? feed.row || null : null);
  const FEED_ONLY = {absent: 'it is not in the feed',
    altered: 'its feed receipt does not verify (row altered), so the feed row is disputed and not used',
    unavailable: 'the feed receipt could not be read, so whether it is in the feed is unknown'};
  const feedOnly = feed => FEED_ONLY[feed && feed.state] || FEED_ONLY.unavailable;
  // The one line a reader needs first, from the live read, then the verified feed row when GeckoTerminal has no answer.
  function verdict(answer) {
    const result = answer.live.result, row = verifiedRow(answer.feed);
    const match = result && result.matches[0];
    if (match && match.classification === 'official') {
      const read = setAside(match, result);
      return {tone: read.tone, text: read.text, lens: read.lens};
    }
    if (match && match.classification === 'copy') {
      const links = (match.lists_coin_links || []).map(kind => LINKS[kind] || kind);
      return {tone: 'copy', text: `Lookalike of $${match.anchor}: CoinGecko does not list this address for that coin` +
        (links.length ? `, yet it carries the coin’s own ${listText(links)}.` : '.')};
    }
    if (match) return {tone: 'near', text: `Near match to $${match.anchor}: the name is close, the ticker is not the same.`};
    if (row && !result && answer.feed.snapshot_date) {
      const links = (row.lists_coin_links || []).map(kind => LINKS[kind]).filter(Boolean);
      const day = answer.feed.snapshot_date;
      const detail = links.length ? `The ${day} snapshot showed the coin’s ${listText(links)} at this address.`
        : `This classification comes from the ${day} snapshot.`;
      const status = answer.live.status === 'not_listed' ? 'No live listing found.' : 'Live read unavailable.';
      return {tone: 'copy', text: `${status} ${detail}`};
    }
    if (row) return {tone: 'copy', text: `In the feed as a ${row.tier === 'ticker_share' ? 'ticker share' : 'lookalike'} of $${row.anchor}.`};
    if (result && result.coin_id) return {tone: 'listed', text: `CoinGecko lists this token as its own coin (${result.coin_id}); it does not copy a tracked name.`,
      lens: `Listed by CoinGecko as ${result.coin_id}; no tracked name matches`};
    if (result) return {tone: 'none', text: `No tracked name matches “${result.symbol}”. Absence from the census is not a safety check.`};
    if (answer.live.status === 'not_listed') return {tone: 'none', text: `GeckoTerminal has no token at this address yet, and ${feedOnly(answer.feed)}.`};
    if (answer.live.status === 'busy') return {tone: 'none', text: 'GeckoTerminal is rate-limiting this browser; try again in a minute.'};
    return {tone: 'none', text: `GeckoTerminal could not be read just now, and ${feedOnly(answer.feed)}.`};
  }
  const FEED_STATE = {valid: 'Receipt valid', altered: 'Row altered', absent: 'Not in the feed', unavailable: 'Receipt unavailable'};
  const ANCHOR_STATE = {pending: 'Anchor pending', recorded: 'Memo sent · this RPC no longer serves it · open it on Solscan',
    anchored: 'Anchored on Solana', anchored_server: 'Anchored on Solana · read by this site’s server', mismatch: 'Memo mismatch',
    unread: 'Memo log unread'};
  // The headline of the answer and the registry's word on this address, beside the sentence verdict() gives.
  function headline(answer) {
    const result = answer.live.result, row = verifiedRow(answer.feed), match = result && result.matches[0];
    const tierOf = tier => (tier === 'ticker_share' ? 'Ticker share' : 'Lookalike');
    if (match && match.classification === 'official') { const read = setAside(match, result); return {title: read.title, registry: read.registry}; }
    if (match && match.classification === 'copy') return {title: `${tierOf(match.tier || (row && row.tier))} of $${match.anchor}`, registry: ['Not this address', 'no']};
    if (match) return {title: `Near match to $${match.anchor}`, registry: ['Name close, ticker differs', '']};
    if (row) return {title: `${tierOf(row.tier)} of $${row.anchor}`, registry: ['Not this address', 'no']};
    if (result && result.coin_id) return {title: 'Its own listed coin', registry: [`Lists it as ${result.coin_id}`, 'yes']};
    if (result) return {title: 'No tracked name matches', registry: ['No tracked name', '']};
    return {title: 'No live answer yet', registry: [null, '']};
  }
  // One verdict card: what it is, the registry check, any link it borrows from the coin, the feed receipt and, on the
  // check page, its creator. The receipt's hashes sit under Technical evidence.
  function summary(answer, {full = false} = {}) {
    const panel = node('div', '', 'demo-result');
    const line = verdict(answer), head = headline(answer);
    if (panel.dataset) panel.dataset.tone = line.tone;
    // The title already names the tier and the coin; the sentence under it keeps only the reason.
    const reason = /^(Listed coin|Lookalike of|Near match to)[^:]*: /.test(line.text) ? line.text.replace(/^[^:]*: /, '') : line.text;
    panel.append(node('p', head.title, 'v-title'), node('p', reason.charAt(0).toUpperCase() + reason.slice(1), 'verdict-line'));
    const result = answer.live.result, feed = answer.feed, match = result && result.matches[0];
    const ledger = node('div', '', 'ledger');
    const row = (label, ...values) => {
      const item = node('div'), value = node('b');
      value.append(...values); item.append(node('span', label), value); ledger.append(item); return value;
    };
    if (result) row('Token ', `${result.name || result.symbol}`);
    const registry = row('CoinGecko registry ', head.registry[0] || '–');
    if (head.registry[1]) registry.className = head.registry[1];
    if (match && match.classification === 'copy') {
      const links = (match.lists_coin_links || []).map(kind => LINKS[kind] || kind);
      if (links.length) row('Borrowed links ', ...links.map(text => node('span', `coin’s ${text}`, 'flag')));
      else row('Coin’s own links ', 'none listed');
    }
    if (result && result.gt_score !== null && result.gt_score !== undefined)
      row('GT Score (live) ', `${Math.round(result.gt_score)}${result.good_gt_score ? '' : ` (${M.GOOD_GT_SCORE} or more passes)`}`);
    const states = node('div', '', 'states');
    states.append(chip(feed.state, FEED_STATE[feed.state] || feed.state));
    if (feed.anchor) states.append(chip(feed.anchor.state, ANCHOR_STATE[feed.anchor.state]));
    // Beside a live copy verdict, the feed's word on the mint: missing only on a verified absence.
    const FEED_NOTE = {absent: 'not in the daily list yet', unavailable: 'daily list unknown: receipt unavailable', altered: 'daily list disputed: receipt altered'};
    if (match && match.classification === 'copy' && FEED_NOTE[feed.state]) states.append(node('span', `${FEED_NOTE[feed.state]}, classified live`, 'meta'));
    row('Daily feed ', states);
    const known = verifiedRow(feed);
    if (full) {
      const creator = known && known.creator && known.creator !== 'unknown' ? known.creator : null;
      row('Creator ', creator ? link(short(creator), `${prefix}creators.html#${encodeURIComponent(creator)}`)
        : link('on Solscan', `https://solscan.io/token/${encodeURIComponent(answer.mint)}`));
    }
    panel.append(ledger);
    const next = node('p', '', 'meta next');
    if (!full) next.append(link('Open the full check', `${prefix}check.html?mint=${encodeURIComponent(answer.mint)}`));
    if (match || known) {
      if (!full) next.append(document.createTextNode(' · '));
      next.append(link(`All $${(match || known).anchor} lookalikes`, `${prefix}names/${slug((match || known).anchor)}.html`));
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
    else if (anchor && anchor.state === 'unread') dd.append(document.createTextNode(' · the memo log (commitments.jsonl) could not be read just now, so whether a memo carries this root is unknown'));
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
  window.CensusLookup = {lookup, evidenceOf, verifiedRow, verdict, headline, summary, receipt, wire, chip, short, FEED_STATE, ANCHOR_STATE, node, link};
  const hero = document.getElementById('hero-check');
  if (hero) wire(hero, document.getElementById('hero-mint'), document.getElementById('hero-result'));
})();
