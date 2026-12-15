'use strict';
(() => {
  const S = window.CensusSolana;
  const el = id => document.getElementById(id);
  function paragraph(parent, text, className = '') {
    const p = document.createElement('p'); p.textContent = text; p.className = className; parent.append(p); return p;
  }
  function link(parent, text, href, code = false) {
    const a = document.createElement('a'); a.textContent = text; a.href = href; a.rel = 'noopener noreferrer';
    if (code) a.className = 'code';
    parent.append(a); return a;
  }
  function value(parent, label, content, className = '') {
    const p = paragraph(parent, label);
    const span = document.createElement('span');
    span.textContent = !content || content === 'unknown' ? '–' : content;
    span.className = span.textContent === '–' ? 'muted' : className; p.append(span); return p;
  }
  function copyDetails(parent, row) {
    const slug = row.anchor.toLowerCase().replace(/[^a-z0-9]/g, '') || 'unnamed';
    const p = paragraph(parent, '');
    link(p, `${row.anchor} · ${row.tier.replaceAll('_', ' ')}`, `names/${slug}.html#mint-${encodeURIComponent(row.mint)}`);
    link(paragraph(parent, 'Mint · '), row.mint, `https://solscan.io/token/${encodeURIComponent(row.mint)}`, true);
    value(parent, 'Launch · ', row.launch_time);
    if ('first_seen_at' in row) value(parent, 'First seen · ', row.first_seen_at);
    if ('lists_coin_links' in row) value(parent, "Lists the coin's own links · ", row.lists_coin_links === null ? null :
      row.lists_coin_links.length ? row.lists_coin_links.join(', ') : 'none');
    const creator = paragraph(parent, 'Snapshot creator · ');
    if (row.creator !== 'unknown') link(creator, row.creator, `creators.html#${encodeURIComponent(row.creator)}`, true);
    else { const span = document.createElement('span'); span.textContent = '–'; span.className = 'muted'; creator.append(span); }
    value(parent, 'Launched via · ', row.launched_via, 'code');
    value(parent, 'Traded in the 24 h before the snapshot · ', row.traded_24h === true ? 'yes' : row.traded_24h === false ? 'no' : null);
    const tx = paragraph(parent, 'Creation transaction · ');
    if (row.creation_signature) link(tx, 'Solscan transaction', `https://solscan.io/tx/${encodeURIComponent(row.creation_signature)}`);
    else { const span = document.createElement('span'); span.textContent = '–'; span.className = 'muted'; tx.append(span); }
  }
  // The Advanced RPC field: blank reads the default public node; an invalid custom URL is said beside the field and
  // the check goes on without Solana reads (null), so the registry read and the receipt hash check still finish.
  function rpc() {
    const status = el('rpc-status');
    try {
      const read = S.rpcClient(el('rpc').value.trim() || S.DEFAULT_RPC);
      if (status) status.textContent = '';
      return read;
    } catch (error) {
      if (status) status.textContent = `${error.message} Solana reads are off until it is fixed; leave the field blank for the default node.`;
      return null;
    }
  }
  // The signal lens (visuals.js) follows the check: idle, scanning, then lookalike, ticker_share, near, clean or set_aside.
  function lens(state, note) { window.CensusLensState = {state, note}; if (window.CensusLens) window.CensusLens.set(state, note); }
  function lensFor(answer) {
    const line = window.CensusLookup.verdict(answer), tone = line.tone, match = answer.live.result && answer.live.result.matches[0];
    // A feed row counts only from a valid receipt; an altered or unread one is not evidence of a tier.
    const row = answer.feed && answer.feed.state === 'valid' ? answer.feed.row : null;
    const anchor = (match || row || {}).anchor, name = anchor ? `$${anchor}` : '';
    if (tone === 'copy') return (match && match.tier || row && row.tier) === 'ticker_share'
      ? ['ticker_share', `Same ticker as ${name}, another name`] : ['lookalike', `Matches ${name} at an address CoinGecko does not list`];
    if (tone === 'near') return ['near', `Close to ${name}, not the same ticker`];
    // Only the tracked coin's own listed address is "the coin's own token"; another listed coin is clean but named as
    // such; a trending, wrapped, hand-labelled or coin-linked address is set aside, not confirmed.
    if (tone === 'official') return ['clean', line.lens || 'Listed by CoinGecko as the coin’s own token'];
    if (tone === 'listed') return ['clean', line.lens || 'Listed by CoinGecko as its own coin'];
    if (tone === 'aside') return ['set_aside', line.lens || `Set aside; not confirmed as ${name}`];
    return answer.live.result ? ['clean', 'No tracked name matches'] : ['idle', 'No live answer; try again in a minute'];
  }
  // Share card for one wallet: drawn in this browser from the public copy index; nothing is uploaded.
  const xml = text => String(text).replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
  const shortKey = key => key.length > 9 ? `${key.slice(0, 4)}…${key.slice(-4)}` : key;
  function walletSummary(held) {
    const mints = new Map(held.map(row => [row.mint, row]));
    const names = [...new Set(held.map(row => row.anchor))].sort();
    const rows = [...mints.values()];
    return {copies: mints.size, names, quiet: rows.filter(row => row.traded_24h === false).length,
      known: rows.filter(row => row.traded_24h === true || row.traded_24h === false).length};
  }
  function shareSvg({wallet, held, asOf, font = '', logos = {}}) {
    const sum = walletSummary(held);
    let list = '', shown = 0;
    for (const name of sum.names) { const next = list ? `${list} · ${name}` : name; if (next.length > 40) break; list = next; shown += 1; }
    if (shown < sum.names.length) list += ` +${sum.names.length - shown}`;
    const text = (x, y, size, fill, value, anchor = 'start', extra = '') =>
      `<text x="${x}" y="${y}" fill="${fill}" font-size="${size}" text-anchor="${anchor}"${extra}>${xml(value)}</text>`;
    const lines = [['https://www.coingecko.com/en/api', logos.cg, 'Data provided by CoinGecko'],
      ['https://www.geckoterminal.com', logos.gt, 'On-chain data provided by GeckoTerminal']];
    const attribution = '<path d="M40 546H1160" stroke="white" stroke-opacity=".2"/>' + lines.map(([url, logo, label], i) =>
      `<a href="${url}">${logo ? `<image x="40" y="${560 + i * 44}" width="142" height="28" href="${logo}"/>` : ''}` +
      text(206, 585 + i * 44, 24, '#b2b2b2', label) + '</a>').join('');
    const face = font ? `@font-face{font-family:Space;src:url(${font})}` : '';
    return `<svg xmlns="http://www.w3.org/2000/svg" width="1200" height="675" viewBox="0 0 1200 675">` +
      `<style>${face}text{font-family:Space,sans-serif;font-weight:400;font-variant-numeric:tabular-nums}</style>` +
      '<rect width="1200" height="675" fill="#000000"/>' +
      text(40, 46, 24, '#b2b2b2', 'Copycat Census · wallet check') + text(1160, 46, 24, '#b2b2b2', `As of ${asOf || '–'}`, 'end') +
      '<path d="M40 68H1160" stroke="white" stroke-opacity=".2"/>' +
      text(40, 196, 120, sum.copies ? '#f2ff66' : '#ffffff', sum.copies.toLocaleString('en-US'), 'start', ' font-weight="500" letter-spacing="-2.4"') +
      text(40, 246, 30, '#b2b2b2', `copies of ${sum.names.length} names in wallet ${shortKey(wallet)}`) +
      (list ? text(40, 336, 44, '#ffffff', list) : '') +
      (sum.known ? text(40, 400, 30, '#ffffff', `${sum.quiet} of ${sum.known} had no trade in the 24 h before the snapshot`) : '') +
      attribution + '</svg>';
  }
  async function dataUrl(path, type) {
    const response = await fetch(path, {credentials: 'omit'});
    if (!response.ok) throw new Error('Asset unavailable.');
    const bytes = new Uint8Array(await response.arrayBuffer());
    let binary = ''; for (let i = 0; i < bytes.length; i += 32768) binary += String.fromCharCode(...bytes.subarray(i, i + 32768));
    return `data:${type};base64,${btoa(binary)}`;
  }
  async function sharePng(wallet, held, button) {
    button.disabled = true;
    try {
      const [font, cg, gt] = await Promise.all([dataUrl('assets/fonts/Geist%5Bwght%5D.ttf', 'font/ttf'),
        dataUrl('assets/logos/CG-Lockup.svg', 'image/svg+xml'), dataUrl('assets/logos/GT-Lockup-1.svg', 'image/svg+xml')]);
      const svg = shareSvg({wallet, held, asOf: el('wallet-section')?.dataset.asOf, font, logos: {cg, gt}});
      const image = new Image();
      image.src = 'data:image/svg+xml;base64,' + btoa(unescape(encodeURIComponent(svg)));
      await image.decode();
      const canvas = document.createElement('canvas'); canvas.width = 1200; canvas.height = 675;
      canvas.getContext('2d').drawImage(image, 0, 0);
      const blob = await new Promise(resolve => canvas.toBlob(resolve, 'image/png'));
      const a = document.createElement('a'); a.href = URL.createObjectURL(blob); a.download = `copycat-wallet-${shortKey(wallet).replace('…', '-')}.png`;
      a.click(); setTimeout(() => URL.revokeObjectURL(a.href), 10000);
    } catch (_) { paragraph(el('wallet-result'), 'Share card unavailable in this browser.'); }
    finally { button.disabled = false; }
  }
  window.CensusShare = {shareSvg, walletSummary};
  // current() is false once a newer mint lookup has started: a stale read stops before it writes creator evidence.
  async function verify(row, button, current = () => true) {
    const output = document.createElement('div'); el('verify-result').replaceChildren(output); button.disabled = true;
    try {
      const read = rpc();
      value(output, 'Snapshot creator · ', row.creator, 'code');
      if (!read) { paragraph(output, 'Solana RPC unavailable: the RPC URL under Advanced is not valid.'); return; }
      if (row.mint.endsWith('pump')) {
        try {
          const {address} = await S.bondingCurve(row.mint);
          const response = await read('getAccountInfo', [address, {encoding: 'base64', commitment: 'confirmed'}]);
          if (!current()) return;
          const creator = S.curveCreator(response && response.value);
          link(paragraph(output, 'Bonding curve · '), address, `https://solscan.io/account/${address}`, true);
          if (creator) {
            paragraph(output, `Current curve creator · ${creator}`, 'code');
            paragraph(output, row.creator === 'unknown' ? 'Snapshot creator unknown; comparison unavailable.' : creator === row.creator ? 'Match · current curve and snapshot creator' : 'Differs · current curve and snapshot creator');
          } else paragraph(output, 'Curve creator unavailable: account absent, unsupported, or creator field empty.');
        } catch (error) { paragraph(output, `Curve read unavailable · ${error.message}`); }
      } else paragraph(output, 'Curve verification applies to mints ending in pump.');
      // This is supplementary; archival failure must not discard a successful curve read.
      if (row.creation_signature) {
        try {
          const tx = await read('getTransaction', [row.creation_signature, {encoding: 'jsonParsed', maxSupportedTransactionVersion: 1, commitment: 'confirmed'}]);
          if (!current()) return;
          if (tx === null) paragraph(output, 'The public node does not keep transactions that old. Use the creation transaction link on Solscan.');
          else if (tx.meta && tx.meta.err) paragraph(output, 'Creation transaction returned a failed status.');
          else {
            const first = tx.transaction?.message?.accountKeys?.[0], payer = typeof first === 'string' ? first : first?.pubkey || 'unknown';
            paragraph(output, `Creation transaction fee payer · ${payer}`, 'code');
            if (!row.mint.endsWith('pump') && row.creator !== 'unknown' && payer !== 'unknown')
              paragraph(output, payer === row.creator ? 'Match · creation transaction fee payer and snapshot creator' : 'Differs · creation transaction fee payer and snapshot creator');
          }
        } catch (error) { paragraph(output, `Extra transaction read unavailable · ${error.message}`); }
      } else paragraph(output, 'Creation transaction unknown in this snapshot.');
    } catch (error) { paragraph(output, error.message); }
    finally { button.disabled = false; }
  }
  // Live GeckoTerminal read and feed receipt (lookup.js), shown above the snapshot row; skipped where lookup.js is absent.
  // Nothing is written once a newer lookup has started (current() false); a failed read never leaves the shimmer.
  async function live(mint, shown, current) {
    const L = window.CensusLookup, output = el('live-result');
    if (!L || !output) return null;
    output.replaceChildren(L.node('div', '', 'shimmer'));
    let answer;
    try { answer = await L.lookup(mint, {shown, rpc: rpc()}); }
    catch (_) {
      if (current()) output.replaceChildren(L.node('p', 'The live check could not finish just now; try again in a minute.', 'verdict-line'));
      return null;
    }
    if (!current()) return null;
    // One plain answer first; the receipt, hashes and tamper test sit under Technical evidence.
    const slot = el('receipt-result');
    if (slot) { output.replaceChildren(L.summary(answer, {full: true})); slot.replaceChildren(L.receipt(answer)); return answer; }
    const proof = L.node('details', '', 'advanced');
    proof.append(L.node('summary', 'Proof · feed receipt, hashes and tamper test'), L.receipt(answer));
    output.replaceChildren(L.summary(answer, {full: true}), proof);
    return answer;
  }
  // Each submitted mint takes the next number; a slower, older lookup finds a newer number and writes nothing.
  let lookupSeq = 0;
  async function lookup(autoVerify) {
    const seq = ++lookupSeq, current = () => seq === lookupSeq;
    const mint = el('mint').value.trim();
    const output = document.createElement('div'); el('mint-result').replaceChildren(output); el('verify-result').replaceChildren();
    if (el('live-result')) el('live-result').replaceChildren();
    if (el('receipt-result')) el('receipt-result').replaceChildren();
    // A failed check is said on the verdict card itself, not only in the folded evidence.
    const say = text => { if (el('live-result')) paragraph(el('live-result'), text, 'verdict-line'); };
    lens('scanning', 'Reading GeckoTerminal and the feed receipt');
    // The snapshot index only adds the row details and the creator check: if it cannot be read, the live read and the
    // feed receipt still run, and the page says the index details are missing rather than that the mint is absent.
    let rows = null;
    try {
      const samples = JSON.parse(el('mint-form').dataset.samples || '{}');
      rows = Array.isArray(samples[mint]) ? samples[mint] : await window.CensusData.loadCopies();
    }
    catch (error) {
      if (!current()) return;
      paragraph(output, `${error.message} Snapshot index details are unavailable; the live read and the feed receipt still run.`);
    }
    if (!current()) return;
    const matches = rows ? rows.filter(row => row.mint === mint) : [];
    if (!matches.length) {
      try { S.publicKey(mint); }
      catch (error) { paragraph(output, error.message); say(`That is not a Solana address: ${error.message}`); lens('idle', 'Not a Solana address'); return; }
      if (rows) paragraph(output, 'Not in this snapshot’s index; the live read above classifies it with the same rules. Absence from the index does not establish affiliation or safety.');
      const answer = await live(mint, null, current);
      if (current()) lens(...(answer ? lensFor(answer) : ['idle', rows ? 'Not in this snapshot’s index' : 'Index unavailable']));
      return;
    }
    const reading = live(mint, matches[0], current);
    const raw = document.createElement('details'), title = document.createElement('summary');
    raw.className = 'advanced';
    title.textContent = 'Snapshot row'; raw.append(title); output.append(raw);
    for (const row of matches) copyDetails(raw, row);
    const button = document.createElement('button'); button.type = 'button'; button.textContent = 'Verify creator';
    button.addEventListener('click', () => verify(matches[0], button)); output.append(button);
    // Slow creator history must not keep the main verdict in its scanning state.
    const creator = autoVerify && verify(matches[0], button, current);
    const answer = await reading;
    if (current()) lens(...(answer ? lensFor(answer) : ['idle', 'Check unavailable. Try again.']));
    await creator;
  }
  el('mint-form').addEventListener('submit', event => { event.preventDefault(); return lookup(false); });
  // One-click examples under the form: real mints from this snapshot.
  const examples = el('examples');
  if (examples) examples.addEventListener('click', event => {
    const pill = event.target.closest && event.target.closest('[data-example]');
    if (!pill) return;
    for (const other of examples.querySelectorAll('[data-example]')) other.setAttribute('aria-pressed', String(other === pill));
    el('mint').value = pill.dataset.example;
    return lookup(false);
  });
  // check.html?mint=<address>, linked from each copy on a name page: look it up and read Solana at once.
  const query = window.location?.search, asked = query ? new URLSearchParams(query).get('mint') : null;
  if (asked) { el('mint').value = asked; window.CensusCheckReady = lookup(true); }
  // Rent held by this wallet's EMPTY copy accounts: the Action builds and simulates the close; a Blink client signs it.
  const ACTION = 'api/actions/clean-copy';
  function blinkHref(location = window.location) {
    if (location?.protocol !== 'https:') return null;  // dial.to must reach a public HTTPS origin
    return `https://dial.to/?action=${encodeURIComponent(`solana-action:${location.origin}/${ACTION}`)}`;
  }
  async function reclaim(owner, output, button) {
    button.disabled = true;
    const note = paragraph(output, 'Looking for empty copy accounts · building and simulating the close on mainnet');
    try {
      const response = await fetch(ACTION, {method: 'POST', headers: {'Content-Type': 'application/json'}, cache: 'no-store',
        credentials: 'omit', referrerPolicy: 'no-referrer', body: JSON.stringify({account: owner}), signal: AbortSignal.timeout(30000)});
      const body = await response.json().catch(() => ({}));
      note.textContent = typeof body.message === 'string' ? body.message : 'Rent check unavailable on this server. Try the deployed site.';
      const href = response.ok && body.transaction ? blinkHref() : null;
      if (href) {
        const a = link(output, 'Sign in your wallet · Blink on dial.to ↗', href); a.className = 'btn plain'; a.target = '_blank';
        paragraph(output, 'The Blink rebuilds the same transaction for the wallet you connect there. Your wallet shows it before signing.', 'meta');
      }
    } catch (_) { note.textContent = 'Rent check unavailable. Try again.'; }
    finally { button.disabled = false; }
  }
  window.CensusReclaim = {blinkHref, reclaim};
  let scanning = false;
  async function scan() {
    if (scanning) return;
    scanning = true;
    const output = el('wallet-result'); output.replaceChildren();
    const owner = el('wallet').value.trim(), rpcUrl = el('rpc').value.trim(); value(output, 'Wallet · ', owner, 'code');
    const controls = [el('scan'), ...document.querySelectorAll('[data-connect]')];
    controls.forEach(button => { button.disabled = true; });
    const status = paragraph(output, 'Reading current token balances · both token programs');
    try {
      const rows = await window.CensusData.loadCopies();
      const accounts = await S.walletAccounts(owner, rpcUrl);
      const mints = new Set(accounts.map(account => account.mint));
      const held = rows.filter(row => mints.has(row.mint));
      const sum = walletSummary(held);
      status.textContent = `${sum.copies} copy mints held` + (sum.known ? ` · ${sum.quiet} with no trade in the 24 h before the snapshot` : '');
      if (!held.length) paragraph(output, 'No copies from this snapshot in current non-zero balances.');
      else {
        const share = document.createElement('button'); share.type = 'button'; share.textContent = 'Share card · PNG';
        share.addEventListener('click', () => sharePng(owner, held, share)); output.append(share);
      }
      const rent = document.createElement('button'); rent.type = 'button'; rent.textContent = 'Find rent to reclaim';
      rent.addEventListener('click', () => reclaim(owner, output, rent)); output.append(rent);
      for (const row of held) copyDetails(output, row);
    } catch (error) { status.textContent = error.message; }
    finally { scanning = false; controls.forEach(button => { button.disabled = false; }); }
  }
  el('wallet-form').addEventListener('submit', event => { event.preventDefault(); return scan(); });
  document.querySelectorAll('[data-connect]').forEach(button => button.addEventListener('click', async () => {
    const kind = button.dataset.connect;
    const provider = kind === 'phantom' ? window.phantom?.solana || (window.solana?.isPhantom ? window.solana : null) : window.solflare;
    if (!provider || typeof provider.connect !== 'function') {
      paragraph(el('wallet-result'), `${kind === 'phantom' ? 'Phantom' : 'Solflare'} unavailable. Paste a public address instead.`); return;
    }
    button.disabled = true;
    try {
      const response = await provider.connect();
      const key = response?.publicKey || provider.publicKey;
      if (!key) throw new Error('Public key unavailable.');
      el('wallet').value = key.toString();
      await scan();
    } catch (_) { paragraph(el('wallet-result'), 'Wallet connection unavailable or declined. Paste a public address instead.'); }
    finally { button.disabled = false; }
  }));
})();
