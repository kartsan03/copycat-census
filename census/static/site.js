/* Local display behavior; the derived index loads only when a reader uses it. */
'use strict';
(() => {
  const root = document.documentElement;
  let indexRequest;
  async function loadCopies() {
    if (!indexRequest) {
      indexRequest = fetch(`${root.dataset.prefix || ''}data/copies.json`, {credentials: 'omit'})
        .then(response => { if (!response.ok) throw new Error('Index unavailable.'); return response.json(); })
        .then(rows => { if (!Array.isArray(rows)) throw new Error('Index unavailable.'); return rows; })
        .catch(() => { indexRequest = undefined; throw new Error('Index unavailable. Serve this site over HTTP and retry.'); });
    }
    return indexRequest;
  }
  window.CensusData = {loadCopies};
  // The footer seal is drawn by visuals.js; a page that does not load it for a chart fetches it here, once.
  if (document.querySelectorAll('[data-seal]').length && !document.querySelectorAll('script[src$="visuals.js"]').length && document.head) {
    const visuals = document.createElement('script');
    visuals.src = `${root.dataset.prefix || ''}assets/visuals.js`; visuals.defer = true; document.head.append(visuals);
  }
  // Motion: a block marked data-play animates once it scrolls into view; the hero frame shrinks as the page scrolls.
  const still = Boolean(window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches);
  const blocks = [...document.querySelectorAll('[data-play]')];
  const wait = ms => new Promise(resolve => setTimeout(resolve, ms));
  const ready = document.readyState === 'loading' && document.addEventListener
    ? new Promise(resolve => document.addEventListener('DOMContentLoaded', resolve, {once: true})) : Promise.resolve();
  const short = key => (key && key.length > 9 ? `${key.slice(0, 4)}…${key.slice(-4)}` : key || '');
  // Story window 3: the daily memos on Solana, each carrying the full feed's SHA-256 and naming the day before. Three
  // things are reported apart: the memo links (hashes printed on this page, re-checked here), the example row against
  // the day's receipt (read from this site), and Solana itself (not read here: each memo links to Solscan). What this
  // browser hashes is the receipt and the row's shard; the full feed's SHA-256 is compared as latest.json names it
  // (full.json is not downloaded) with the memo as printed on this page (no Solana RPC read). The memos commit the full
  // feed; a per-row receipt root is on chain only when a memo carries "root:". Only a valid receipt whose full-feed hash
  // the day's printed memo carries is green; a receipt that cannot be read is a warning, never "intact".
  // "Change one row" flips one field of that row in this browser only and hashes again; the proof breaks.
  function chainCard(box) {
    const blocks = [...box.querySelectorAll('.block')];
    const status = box.querySelector('[data-status]'), note = box.querySelector('[data-note]');
    const today = box.querySelector('[data-today]'), buttons = [...box.querySelectorAll('button')];
    const mint = box.dataset.mint, name = box.dataset.symbol ? `$${box.dataset.symbol}` : short(mint);
    const say = (state, text, detail, tail = []) => {
      box.dataset.state = state; status.textContent = text; if (detail) note.textContent = detail; note.append(...tail);
    };
    // Solana is confirmed outside this browser: today's memo on Solscan, or the census.commit verify command.
    const onChain = () => {
      const memoLink = today && today.querySelector ? today.querySelector('a[href]') : null;
      if (!memoLink) return [' Confirm it on chain: open today’s memo on Solscan, or run python3 -m census.commit verify.'];
      const a = document.createElement('a');
      a.href = memoLink.href; a.rel = 'noopener noreferrer'; a.textContent = 'today’s memo on Solscan';
      return [' Confirm it on chain: ', a, ', or run python3 -m census.commit verify.'];
    };
    const flip = row => ({...row, tier: row.tier === 'lookalike' ? 'ticker_share' : 'lookalike'});
    let busy = false;
    async function check(alter) {
      await ready;
      const R = window.CensusReceipt;
      say('checking', 'Re-checking in this browser');
      blocks.forEach(item => { item.dataset.state = 'checking'; });
      let linked = true;
      for (const [index, item] of blocks.entries()) {
        if (!still) await wait(240);
        const ok = index === 0 || item.dataset.prev === blocks[index - 1].dataset.sha;
        item.dataset.state = ok ? 'ok' : 'broken'; linked = linked && ok;
      }
      if (!linked) { say('broken', 'A memo does not name the day before', 'Each memo must carry the hash of the memo before it.'); return; }
      const links = blocks.length ? `Memo links intact · ${blocks.length} re-checked from this page` : '';
      const offChain = 'Solana is not read here: open a memo on Solscan to confirm it on chain.';
      if (!mint || !R) { say('warn', links ? `${links} · receipt not checked` : 'Receipt not checked', offChain); return; }
      const base = `${root.dataset.prefix || ''}data/feed/v1/`;
      const proof = await R.verify(mint, {base, alter});
      const memo = today && proof.full_sha256 === today.dataset.sha;
      // The memos on this page carry the full feed's SHA-256; a memo with "root:" also carries the receipt root.
      const rootLine = !proof.anchor || proof.anchor.state === 'pending'
        ? 'No memo carries this receipt’s root yet; the memos commit the full feed’s SHA-256.'
        : proof.anchor.state === 'unread' ? 'The memo log could not be read just now, so whether a memo also carries this receipt’s root is unknown.'
          : 'A memo record also carries this receipt’s root.';
      if (proof.state === 'valid' && memo) {
        // Literally what ran here: the shard and receipt hashes, and hash values compared as published. Not here:
        // full.json's bytes and Solana.
        say('ok', 'Receipt valid · matches the memo printed here',
          `In this browser, shard ${proof.shard} hashes to its entry in the day’s receipt and holds the ${name} row, receipt.json ` +
          'hashes to the root latest.json names, and the full feed’s SHA-256 that latest.json names equals today’s memo as printed on this page' +
          (blocks.length > 1 ? `; the ${blocks.length} printed memos each name the day before` : '') +
          `. Not done here: hashing full.json or reading Solana. ${rootLine}`, onChain());
      } else if (proof.state === 'valid') {
        if (today) {
          today.dataset.state = 'broken';
          say('broken', 'The feed served here is not the one in the memo',
            `Today’s memo, as printed on this page, names ${short(today.dataset.sha)}; latest.json names ${short(proof.full_sha256)} for the feed served here.`);
        } else {
          say('warn', 'Receipt valid · no memo for this feed yet',
            `The ${name} row hashes into shard ${proof.shard} of the day’s receipt, but no memo on this page commits this feed yet. ${rootLine}`);
        }
      } else if (proof.state === 'altered') {
        if (today) today.dataset.state = 'broken';
        say('broken', alter ? 'Proof broken · one row changed' : 'Proof broken',
          (alter ? `${name}’s tier flipped in this browser only: ` : '') + `${proof.reasons.join('; ')}. Re-verify reads the published files again.`);
      } else if (proof.state === 'absent') {
        say('warn', `Receipt read · ${name} not in this feed`, `${name} is not in the feed served here, so its row cannot be checked against the receipt.` + (links ? ` ${links}.` : ''));
      } else {
        say('warn', 'Receipt unavailable · not verified',
          `The feed receipt could not be read just now${proof.reasons && proof.reasons.length ? ` (${proof.reasons.join('; ')})` : ''}.` + (links ? ` ${links}; the receipt is not.` : '') + ' Re-verify to try again.');
      }
    }
    async function run(alter) {
      if (busy) return;
      busy = true; buttons.forEach(button => { button.disabled = true; });
      try { await check(alter); } catch (_) { say('warn', 'Receipt unavailable · not verified', 'The receipt could not be read just now. Re-verify to try again.'); }
      finally { busy = false; buttons.forEach(button => { button.disabled = false; }); }
    }
    box.querySelector('[data-tamper]')?.addEventListener('click', () => run(flip));
    box.querySelector('[data-reverify]')?.addEventListener('click', () => run(null));
    return () => (still ? run(null) : wait(700).then(() => run(null)));
  }
  const chains = [...document.querySelectorAll('[data-chain]')].map(box => [box, chainCard(box)]);
  // Story window 2: pointing at a row of the sheet shows what it counts in the formula bar.
  document.querySelectorAll('[data-sheet]').forEach(sheet => {
    const ref = sheet.querySelector('span[data-ref]'), formula = sheet.querySelector('[data-formula]');
    sheet.querySelectorAll('tr[data-ref]').forEach(row => {
      const show = () => {
        ref.textContent = row.dataset.ref; formula.textContent = row.dataset.f;
        sheet.querySelectorAll('td.sel').forEach(cell => cell.classList.remove('sel'));
        row.querySelector('td.v')?.classList.add('sel');
      };
      row.addEventListener('mouseenter', show); row.addEventListener('focusin', show);
    });
  });
  function play(block) {
    block.classList.add('play');
    for (const [box, start] of chains) if (block.contains(box)) start();
  }
  if (still || typeof IntersectionObserver === 'undefined') blocks.forEach(play);
  else {
    const seen = new IntersectionObserver(entries => entries.forEach(entry => {
      if (entry.isIntersecting) { seen.unobserve(entry.target); play(entry.target); }
    }), {threshold: 0.15});
    blocks.forEach(block => seen.observe(block));
  }
  document.querySelectorAll('[data-menu]').forEach(button => button.addEventListener('click', () => {
    const nav = button.closest('nav'), open = !nav.hasAttribute('data-open');
    nav.toggleAttribute('data-open', open); button.setAttribute('aria-expanded', String(open));
  }));
  const bar = document.querySelector && document.querySelector('nav.nav');
  let markNav = () => {};
  if (bar && window.addEventListener) {
    // Over the painting the nav is light; once the painting has passed under it, it turns to paper and ink.
    const art = document.querySelector('[data-hero],[data-band]');
    const mark = () => bar.toggleAttribute('data-scrolled', art && art.getBoundingClientRect
      ? art.getBoundingClientRect().bottom < bar.getBoundingClientRect().bottom : window.scrollY > 24);
    window.addEventListener('scroll', mark, {passive: true});
    mark(); markNav = mark;
  }
  const frame = document.querySelector && document.querySelector('[data-hero]');
  if (frame && !still) {
    let queued = false;
    const shrink = () => { queued = false; frame.style.setProperty('--p', Math.min(1, Math.max(0, window.scrollY / (window.innerHeight * 0.9))).toFixed(4)); markNav(); };
    window.addEventListener('scroll', () => { if (!queued) { queued = true; requestAnimationFrame(shrink); } }, {passive: true});
    shrink();
  }
  const dash = '–';
  function valueText(value) { return value && value !== 'unknown' ? value.replaceAll('_', ' ') : dash; }
  function element(tag, text = '') { const node = document.createElement(tag); node.textContent = text; return node; }
  function entry(dl, title, value) {
    dl.append(element('dt', title));
    const dd = element('dd', valueText(value));
    if (dd.textContent === dash) dd.className = 'muted';
    dl.append(dd);
  }
  document.querySelectorAll('[data-drawer]').forEach(row => {
    async function open(event) {
      if (event.target.closest('a,button,input')) return;
      if (event.type === 'keydown' && !['Enter', ' '].includes(event.key)) return;
      event.preventDefault();
      const dialog = document.getElementById(row.dataset.drawer);
      if (row.dataset.drawer === 'name-detail') {
        dialog.querySelector('h2').textContent = `$${row.dataset.anchor}`;
        const panel = element('div'); dialog.querySelector('[data-name-evidence]').replaceChildren(panel);
        const nameLink = row.querySelector('a').cloneNode(true); nameLink.textContent = 'Full name page · rules and creator evidence'; panel.append(nameLink);
        const rules = element('dl');
        entry(rules, 'Rule', 'Exact normalized ticker · listed official mints and bridge or wrapped names excluded · tier by token name');
        entry(rules, 'Confirmation', 'Automated classification · human review: –');
        panel.append(rules);
        const loading = element('p', 'Loading copy observations'); panel.append(loading);
        dialog.showModal();
        try {
          const rows = (await loadCopies()).filter(copy => copy.anchor === row.dataset.anchor);
          const wrap = element('div'); wrap.className = 'table-scroll';
          const table = element('table'), caption = element('caption', 'Derived copy observations · UTC · – not measured yet');
          const head = element('thead'), tr = element('tr');
          for (const title of ['Mint', 'Tier', 'Launched', 'Creator']) { const th = element('th', title); th.scope = 'col'; tr.append(th); }
          head.append(tr); table.append(caption, head);
          const body = element('tbody');
          for (const copy of rows) {
            const tr = element('tr'), mint = element('td'), link = element('a', copy.mint);
            link.className = 'code'; link.href = `https://solscan.io/token/${encodeURIComponent(copy.mint)}`; mint.append(link); tr.append(mint);
            for (const [index, value] of [copy.tier, copy.launch_time, copy.creator].entries()) {
              const td = element('td', valueText(value));
              if (td.textContent === dash) td.className = 'muted';
              else if (index === 2) td.className = 'code';
              tr.append(td);
            }
            body.append(tr);
          }
          table.append(body); wrap.append(table); loading.remove(); panel.append(wrap);
        } catch (error) { loading.textContent = error.message; }
        return;
      }
      const panel = element('div'), dl = element('dl');
      const headers = row.closest('table').querySelectorAll('thead th');
      Array.from(row.cells).forEach((cell, index) => {
        dl.append(element('dt', headers[index].textContent));
        const dd = element('dd'), copy = cell.cloneNode(true);
        for (const link of copy.querySelectorAll('a.code')) {
          const url = new URL(link.href, document.baseURI);
          link.textContent = decodeURIComponent(url.hash ? url.hash.slice(1) : url.pathname.split('/').pop());
        }
        dd.append(...Array.from(copy.childNodes)); dl.append(dd);
      });
      const rules = {lookalike: 'Exact normalized ticker · token name = anchor name or ticker', ticker_share: 'Exact normalized ticker · token name differs from anchor name and ticker'};
      entry(dl, 'Tier rule', rules[row.dataset.tier]);
      entry(dl, 'Creator evidence', row.dataset.method);
      entry(dl, 'Coverage', row.dataset.coverage);
      if (row.dataset.signature) {
        dl.append(element('dt', 'Creation transaction'));
        const dd = element('dd'), link = element('a', 'Solscan transaction');
        link.href = `https://solscan.io/tx/${encodeURIComponent(row.dataset.signature)}`; dd.append(link); dl.append(dd);
      } else entry(dl, 'Creation transaction', null);
      if (row.dataset.mint) {
        // One click from the copy to a live read: the check page reads the creator on Solana as the page opens.
        dl.append(element('dt', 'On-chain check'));
        const dd = element('dd'), link = element('a', 'Verify on Solana');
        link.href = `../check.html?mint=${encodeURIComponent(row.dataset.mint)}`; dd.append(link); dl.append(dd);
      }
      entry(dl, 'Confirmation', 'Automated classification · human review: –');
      panel.append(dl); dialog.querySelector('[data-copy-evidence]').replaceChildren(panel); dialog.showModal();
    }
    row.addEventListener('click', open); row.addEventListener('keydown', open);
    // names/<name>.html#mint-<address>, the home page's "Inspect one copy" link, opens that copy's evidence at once.
    if (row.dataset.drawer === 'copy-detail' && row.id && window.location?.hash === `#${row.id}`)
      open({type: 'click', target: {closest: () => null}, preventDefault() {}});
  });
  document.querySelectorAll('[data-close-drawer]').forEach(button => button.addEventListener('click', () => button.closest('dialog').close()));
  document.querySelectorAll('#names [data-sort]').forEach(button => button.addEventListener('click', () => {
    const header = button.closest('th'), column = Number(button.dataset.sort);
    const direction = header.getAttribute('aria-sort') === 'descending' || (column === 0 && header.getAttribute('aria-sort') === 'none') ? 'ascending' : 'descending';
    document.querySelectorAll('#names th[aria-sort]').forEach(th => th.setAttribute('aria-sort', 'none'));
    header.setAttribute('aria-sort', direction);
    const body = document.querySelector('#names tbody');
    const value = row => column === 0 ? row.cells[column].textContent : Number.parseFloat(row.cells[column].textContent.replace(/[$,]/g, ''));
    const rows = Array.from(body.rows).sort((a, b) => {
      const x = value(a), y = value(b);
      if (column !== 0 && (Number.isNaN(x) || Number.isNaN(y))) return Number.isNaN(x) - Number.isNaN(y);
      const order = column === 0 ? x.localeCompare(y) : x - y;
      return direction === 'ascending' ? order : -order;
    });
    body.append(...rows);
  }));
  document.querySelectorAll('.table-scroll[data-page-size]').forEach(box => {
    const step = Number(box.dataset.pageSize) || 25;
    const body = box.querySelector('tbody');
    if (!body) return;
    const rows = Array.from(body.rows);
    if (rows.length <= step) return;
    let shown = step;
    const revealHash = () => {
      const targetId = decodeURIComponent((window.location?.hash || '').slice(1));
      if (!targetId) return false;
      const idx = rows.findIndex(r => r.id === targetId);
      if (idx >= shown) shown = Math.min(rows.length, Math.ceil((idx + 1) / step) * step);
      return idx >= 0;
    };
    const bar = document.createElement('div');
    bar.className = 'table-pager';
    const count = document.createElement('span');
    count.className = 'table-pager-count';
    const button = document.createElement('button');
    button.type = 'button';
    button.className = 'show-more-btn';
    const sync = () => {
      rows.forEach((row, idx) => { row.hidden = idx >= shown; });
      const left = Math.max(0, rows.length - shown);
      count.textContent = `Showing ${shown.toLocaleString('en-US')} of ${rows.length.toLocaleString('en-US')}`;
      if (left > 0) {
        button.hidden = false;
        const next = Math.min(step, left);
        button.textContent = `Show more (+${next})`;
      } else {
        button.hidden = true;
      }
    };
    button.addEventListener('click', () => {
      shown = Math.min(rows.length, shown + step);
      sync();
    });
    window.addEventListener('hashchange', () => { if (revealHash()) sync(); });
    revealHash();
    sync();
    bar.append(count, button);
    box.after(bar);
  });
  document.querySelectorAll('[data-copy]').forEach(button => button.addEventListener('click', async () => {
    const text = button.dataset.copy || '';
    if (!text) return;
    let copied = false;
    try {
      if (navigator.clipboard?.writeText) {
        await navigator.clipboard.writeText(text);
        copied = true;
      }
    } catch {}
    if (!copied) {
      const ta = document.createElement('textarea');
      ta.value = text;
      ta.setAttribute('readonly', '');
      ta.style.position = 'fixed';
      ta.style.opacity = '0';
      document.body.append(ta);
      ta.select();
      try { copied = document.execCommand('copy'); } catch {}
      ta.remove();
    }
    const label = button.querySelector('span');
    // Said in a live status under the command bar, so a screen reader hears a failed copy as well as a good one.
    const bar = button.closest?.('.cmd-bar') || button;
    let status = button._copyStatus;
    if (!status) {
      status = document.createElement('p');
      status.className = 'meta copy-status'; status.setAttribute('role', 'status'); status.setAttribute('aria-live', 'polite');
      bar.after?.(status); button._copyStatus = status;
    }
    window.clearTimeout(button._copyTimer);
    if (copied) {
      button.dataset.copied = 'true'; delete button.dataset.copyFailed;
      if (label) label.textContent = 'Copied';
      status.textContent = '';
      button._copyTimer = window.setTimeout(() => {
        delete button.dataset.copied;
        if (label) label.textContent = 'Copy';
      }, 1800);
    } else {
      // Clipboard access denied (embedded previews, locked-down browsers): say so instead of staying silently on "Copy".
      delete button.dataset.copied; button.dataset.copyFailed = 'true';
      if (label) label.textContent = 'Copy';
      status.textContent = "Couldn't copy — select the command to copy it manually.";
      // Select the command for the reader, so one keyboard copy is all that is left.
      const code = bar.querySelector?.('.cmd');
      if (code && document.createRange && window.getSelection) {
        try { const range = document.createRange(); range.selectNodeContents(code); const pick = window.getSelection(); pick.removeAllRanges(); pick.addRange(range); } catch {}
      }
    }
  }));
  const search = document.getElementById('search');
  if (!search) return;
  const output = document.getElementById('search-results');
  search.addEventListener('input', async () => {
    output.replaceChildren();
    const query = search.value.trim().toLowerCase();
    if (!query) return;
    const panel = element('div'); output.append(panel);
    const status = element('p', 'Loading copy index'); panel.append(status);
    let index;
    try { index = await loadCopies(); }
    catch (error) { status.textContent = error.message; return; }
    const names = [...document.querySelectorAll('#names tbody a[data-anchor]')].filter(link => `${link.textContent} ${link.dataset.name || ''}`.toLowerCase().includes(query));
    const matchingAnchors = new Set(names.map(link => link.dataset.anchor));
    const rows = index.filter(row => matchingAnchors.has(row.anchor) || row.anchor.toLowerCase().includes(query) || row.mint.toLowerCase().includes(query));
    status.textContent = rows.length ? `${rows.length} matching copy observations` : names.length ? `${names.length} matching names · no copies in this snapshot` : 'No match in this snapshot. Absence from the index does not establish affiliation or safety.';
    for (const row of rows) {
      const p = element('p'), link = element('a', `${row.anchor} · ${row.mint} · ${valueText(row.tier)}`);
      const slug = row.anchor.toLowerCase().replace(/[^a-z0-9]/g, '') || 'unnamed';
      link.href = `names/${slug}.html#mint-${encodeURIComponent(row.mint)}`; link.className = 'code';
      p.append(link); panel.append(p);
    }
    for (const link of names) {
      if (!rows.some(row => `$${row.anchor}` === link.textContent)) { const p = element('p'); p.append(link.cloneNode(true)); panel.append(p); }
    }
  });
})();
