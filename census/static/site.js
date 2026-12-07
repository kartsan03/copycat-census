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
  // Story window 3 replays the check on its own mint: the feed row hashed against the receipt, then one field changed.
  async function replay(block) {
    const demo = block.querySelector && block.querySelector('[data-demo-mint]');
    const R = window.CensusReceipt;
    if (!demo || !R) return;
    const mint = demo.dataset.demoMint, typed = demo.querySelector('[data-type]'), result = block.querySelector('[data-demo-result]');
    if (!still) for (let end = 1; end <= mint.length; end += 2) { typed.textContent = mint.slice(0, end); await wait(16); }
    typed.textContent = mint;
    const base = `${root.dataset.prefix || ''}data/feed/v1/`;
    const real = await R.verify(mint, {base});
    if (!real.row) return;
    const changed = real.row.tier === 'lookalike' ? 'ticker_share' : 'lookalike';
    const altered = await R.verify(mint, {base, alter: row => ({...row, tier: changed})});
    const chip = (state, text) => { const span = element('span'); span.className = `state ${state} reveal`; span.append(element('i'), text); return span; };
    const states = element('div'), after = element('div');
    states.className = after.className = 'states';
    states.append(chip(real.state, real.state === 'valid' ? 'Receipt valid' : 'Receipt check failed'),
      chip(real.anchor ? real.anchor.state : 'pending', {pending: 'Anchor pending', recorded: 'Memo recorded', anchored: 'Anchored on Solana', mismatch: 'Memo mismatch'}[real.anchor ? real.anchor.state : 'pending']));
    after.append(chip(altered.state, altered.state === 'altered' ? 'Row altered' : altered.state));
    const line = element('p', `${real.row.tier === 'ticker_share' ? 'Ticker share' : 'Lookalike'} of $${real.row.anchor}`); line.className = 'verdict-line reveal';
    const how = element('p', 'Its row in the daily feed hashes to the day\'s receipt.'); how.className = 'meta reveal';
    const ask = element('p', `Set its tier to ${changed.replace('_', ' ')} in this browser and hash again:`); ask.className = 'meta reveal';
    result.replaceChildren(line, how, states, ask, after);
  }
  function play(block) { block.classList.add('play'); replay(block).catch(() => {}); }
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
  if (bar && window.addEventListener) {
    const mark = () => bar.toggleAttribute('data-scrolled', window.scrollY > 24);
    window.addEventListener('scroll', mark, {passive: true});
    mark();
  }
  const frame = document.querySelector && document.querySelector('[data-hero]');
  if (frame && !still) {
    let queued = false;
    const shrink = () => { queued = false; frame.style.setProperty('--p', Math.min(1, Math.max(0, window.scrollY / (window.innerHeight * 0.9))).toFixed(4)); };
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
