'use strict';
(() => {
  const el = id => document.getElementById(id);
  const labels = ['official', 'copy', 'namesake', 'derivative', 'unsure'];
  const csv = value => '"' + String(value || '').replaceAll('"', '""') + '"';
  const exportCsv = (cases, answers) => 'case_id,label,note\r\n' + cases.map(row =>
    [row.case_id, answers[row.case_id]?.label, answers[row.case_id]?.note].map(csv).join(',')).join('\r\n') + '\r\n';
  function node(tag, value) { const result = document.createElement(tag); result.textContent = value; return result; }
  function link(parent, text, url) {
    const a = node('a', text); a.href = url; a.rel = 'noopener noreferrer'; parent.append(a);
  }
  async function start() {
    // The single-file copy for a reviewer carries its cases inline; the site copy fetches them.
    const inline = document.getElementById('audit-data');
    let cases;
    if (inline) cases = JSON.parse(inline.textContent);
    else {
      const response = await fetch('data/audit_cases.json', {credentials: 'omit'});
      if (!response.ok) throw new Error('Cases unavailable. Serve this page over HTTP and retry.');
      cases = await response.json();
    }
    if (!Array.isArray(cases) || !cases.length) throw new Error('No cases to review.');
    const storageKey = 'census-audit-v1:' + cases.map(row => row.case_id + ':' + row.mint).join(',');
    const answers = {};
    let position = 0;
    try {
      const saved = JSON.parse(localStorage.getItem(storageKey) || '{}');
      position = Number.isInteger(saved.position) ? Math.max(0, Math.min(cases.length - 1, saved.position)) : 0;
      for (const row of cases) {
        const answer = saved.answers?.[row.case_id];
        if (answer && (labels.includes(answer.label) || answer.label === '') && typeof answer.note === 'string') answers[row.case_id] = answer;
      }
    } catch (_) { el('audit-status').textContent = 'Saved answers could not be read. Download CSV before leaving.'; el('audit-status').className = 'problem'; }
    function save() {
      try { localStorage.setItem(storageKey, JSON.stringify({position, answers})); }
      catch (_) { el('audit-status').textContent = 'Browser storage unavailable. Download CSV before leaving.'; el('audit-status').className = 'problem'; }
    }
    function show() {
      const row = cases[position], answer = answers[row.case_id] || {};
      el('progress').textContent = `${position + 1} of ${cases.length} · ${Object.values(answers).filter(a => a.label).length} labelled`;
      el('case-title').textContent = '$' + row.symbol + ' · ' + row.coin_name;
      el('case-id').textContent = row.case_id;
      const facts = el('case-facts'); facts.replaceChildren();
      function fact(title, value) { facts.append(node('dt', title)); const dd = node('dd', value || 'Unknown'); facts.append(dd); return dd; }
      const coin = fact('Coin', row.coingecko_id ? '' : row.coin_name);
      if (row.coingecko_id) { coin.textContent = ''; link(coin, row.coin_name, 'https://www.coingecko.com/en/coins/' + encodeURIComponent(row.coingecko_id)); }
      fact('Token name', row.token_name);
      const mint = fact('Mint', row.mint); mint.className = 'code';
      mint.append(node('span', ' · ')); link(mint, 'Solscan', 'https://solscan.io/token/' + encodeURIComponent(row.mint));
      mint.append(node('span', ' · ')); link(mint, 'GeckoTerminal', 'https://www.geckoterminal.com/solana/tokens/' + encodeURIComponent(row.mint));
      fact('Launch date (UTC)', row.launch_date);
      const table = el('case-links'); table.replaceChildren();
      for (const [kind, title] of [['website', 'Website'], ['x', 'X'], ['telegram', 'Telegram']]) {
        const tr = node('tr', ''); tr.append(node('th', title));
        for (const side of ['token', 'coin']) {
          const td = node('td', row[side + '_' + kind] || 'Unknown'); td.className = 'name'; tr.append(td);
        }
        table.append(tr);
      }
      for (const button of document.querySelectorAll('[data-label]')) button.setAttribute('aria-pressed', String(button.dataset.label === answer.label));
      el('audit-note').value = answer.note || '';
      el('audit-prev').disabled = position === 0;
      el('audit-next').disabled = position === cases.length - 1;
    }
    for (const button of document.querySelectorAll('[data-label]')) button.addEventListener('click', () => {
      const id = cases[position].case_id;
      answers[id] = {...answers[id], label: button.dataset.label, note: el('audit-note').value}; save(); show();
    });
    el('audit-note').addEventListener('input', () => {
      const id = cases[position].case_id;
      answers[id] = {label: answers[id]?.label || '', note: el('audit-note').value}; save();
    });
    for (const [id, step] of [['audit-prev', -1], ['audit-next', 1]]) el(id).addEventListener('click', () => {
      position = Math.max(0, Math.min(cases.length - 1, position + step)); save(); show();
    });
    el('audit-download').addEventListener('click', () => {
      const blob = new Blob([exportCsv(cases, answers)], {type: 'text/csv;charset=utf-8'});
      const url = URL.createObjectURL(blob), a = node('a', ''); a.href = url; a.download = 'census-review.csv';
      a.click(); setTimeout(() => URL.revokeObjectURL(url), 10000);
    });
    show();
  }
  window.CensusAudit = {exportCsv};
  window.CensusAuditReady = start().catch(error => { el('case-title').textContent = error.message; el('case-title').className = 'problem'; });
})();
