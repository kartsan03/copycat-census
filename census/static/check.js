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
    const creator = paragraph(parent, 'Snapshot creator · ');
    if (row.creator !== 'unknown') link(creator, row.creator, `creators.html#${encodeURIComponent(row.creator)}`, true);
    else { const span = document.createElement('span'); span.textContent = '–'; span.className = 'muted'; creator.append(span); }
    value(parent, 'Launched via · ', row.launched_via, 'code');
    const tx = paragraph(parent, 'Creation transaction · ');
    if (row.creation_signature) link(tx, 'Solscan transaction', `https://solscan.io/tx/${encodeURIComponent(row.creation_signature)}`);
    else { const span = document.createElement('span'); span.textContent = '–'; span.className = 'muted'; tx.append(span); }
  }
  const rpc = () => S.rpcClient(el('rpc').value.trim());
  async function verify(row, button) {
    const output = document.createElement('div'); el('verify-result').replaceChildren(output); button.disabled = true;
    try {
      const read = rpc();
      value(output, 'Snapshot creator · ', row.creator, 'code');
      if (row.mint.endsWith('pump')) {
        try {
          const {address} = await S.bondingCurve(row.mint);
          const response = await read('getAccountInfo', [address, {encoding: 'base64', commitment: 'confirmed'}]);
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
          if (tx === null) paragraph(output, 'The public node does not keep transactions that old. Use the creation transaction link on Solscan.');
          else if (tx.meta && tx.meta.err) paragraph(output, 'Creation transaction returned a failed status.');
          else {
            const first = tx.transaction?.message?.accountKeys?.[0];
            paragraph(output, `Oldest available transaction fee payer · ${typeof first === 'string' ? first : first?.pubkey || 'unknown'}`, 'code');
          }
        } catch (error) { paragraph(output, `Extra transaction read unavailable · ${error.message}`); }
      } else paragraph(output, 'Creation transaction unknown in this snapshot.');
    } catch (error) { paragraph(output, error.message); }
    finally { button.disabled = false; }
  }
  el('mint-form').addEventListener('submit', async event => {
    event.preventDefault();
    const mint = el('mint').value.trim();
    const output = document.createElement('div'); el('mint-result').replaceChildren(output); el('verify-result').replaceChildren();
    let rows;
    try { rows = await window.CensusData.loadCopies(); }
    catch (error) { paragraph(output, error.message); return; }
    const matches = rows.filter(row => row.mint === mint);
    if (!matches.length) {
      try { S.publicKey(mint); }
      catch (error) { paragraph(output, error.message); return; }
      paragraph(output, 'No match in this snapshot. Absence from the index does not establish affiliation or safety.'); return;
    }
    paragraph(output, '– not measured yet', 'muted');
    for (const row of matches) copyDetails(output, row);
    const button = document.createElement('button'); button.type = 'button'; button.textContent = 'Verify creator';
    button.addEventListener('click', () => verify(matches[0], button)); output.append(button);
  });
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
      status.textContent = `${new Set(held.map(row => row.mint)).size} copy mints held`;
      if (!held.length) paragraph(output, 'No copies from this snapshot in current non-zero balances.');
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
