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
  const dash = '–';
  function valueText(value) { return value && value !== 'unknown' ? value.replaceAll('_', ' ') : dash; }
  function element(tag, text = '') { const node = document.createElement(tag); node.textContent = text; return node; }
  function entry(dl, title, value) {
    dl.append(element('dt', title));
    const dd = element('dd', valueText(value));
    if (dd.textContent === dash) dd.className = 'muted';
    dl.append(dd);
  }
  try { if (localStorage.getItem('census-theme') === 'light') root.dataset.theme = 'light'; } catch (_) { /* file preview */ }
  function toggleTheme() {
    root.dataset.theme = root.dataset.theme === 'light' ? 'dark' : 'light';
    try { localStorage.setItem('census-theme', root.dataset.theme); } catch (_) { /* private browsing */ }
  }
  document.querySelectorAll('[data-theme-toggle]').forEach(button => button.addEventListener('click', toggleTheme));
  document.addEventListener('keydown', event => {
    if (event.key.toLowerCase() === 't' && !event.ctrlKey && !event.metaKey && !event.altKey &&
        !event.target.closest('input,textarea,select,[contenteditable]')) toggleTheme();
  });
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
    const names = [...document.querySelectorAll('.strip-name')].filter(link => `${link.textContent} ${link.dataset.name || ''}`.toLowerCase().includes(query));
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
