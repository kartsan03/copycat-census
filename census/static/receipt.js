/* Checks one mint's feed receipt in the browser (census/receipt.py writes it): latest.json names the day's root,
   receipt.json must hash to it, the mint's shard must hash to the receipt's entry, and the row shown on the page
   must equal the row in the shard. The anchor is the Solana Memo that carries the root (data/feed/v1/commitments.jsonl).
   Also used by node --test. */
'use strict';
((scope) => {
  const COMPARED = ['anchor', 'tier', 'lists_coin_links', 'first_seen_at', 'creator', 'creation_signature'];
  const hex = buffer => [...new Uint8Array(buffer)].map(byte => byte.toString(16).padStart(2, '0')).join('');
  const sha256 = async bytes => hex(await globalThis.crypto.subtle.digest('SHA-256', bytes));
  const utf8 = text => new TextEncoder().encode(text);
  const shardOf = async mint => (await sha256(utf8(mint))).slice(0, 2);
  const same = (a, b) => JSON.stringify(a ?? null) === JSON.stringify(b ?? null);
  // The page index writes an unknown creator as 'unknown'; the feed writes null.
  const shownValue = (row, field) => (field === 'creator' && row[field] === 'unknown' ? null : row[field]);
  async function readBytes(fetcher, url) {
    const response = await fetcher(url, {credentials: 'omit', cache: 'no-cache'});
    if (!response.ok) throw new Error(`${url} unavailable (${response.status})`);
    return new Uint8Array(await response.arrayBuffer());
  }
  // A memo record for this root, confirmed by the chain's own log line when an RPC reader is given.
  const issuer = '95C75vzaDUPzhX6fuKeVcKA2feSqgaiWq8Jyv2DVTJP4';
  async function anchorOf(records, latest, rpc, memoFallback = null) {
    const root = latest.receipt.root;
    const record = records.find(item => typeof item.memo === 'string' && item.memo.includes(` root:${root} `));
    if (!record) return {state: 'pending'};
    const expected = `copycat-census feed/v1 ${latest.snapshot_date} sha256:${latest.sha256} root:${root} prev:${latest.previous?.sha256 || 'none'}`;
    const result = state => ({state, signature: record.signature, slot: record.slot, cluster: record.cluster});
    if (record.memo !== expected || record.cluster !== 'mainnet' || (record.signer && record.signer !== issuer)) return result('mismatch');
    if (!rpc && !memoFallback) return result('recorded');
    const line = `Program log: Memo (len ${utf8(expected).length}): "${expected}"`;
    if (rpc) {
      try {
        const tx = await rpc('getTransaction', [record.signature, {encoding: 'json', maxSupportedTransactionVersion: 0, commitment: 'finalized'}]);
        if (tx) {
          const first = tx.transaction?.message?.accountKeys?.[0];
          const signer = typeof first === 'string' ? first : first?.pubkey || null;
          const ok = tx.meta?.err === null && signer === issuer && tx.meta.logMessages?.includes(line);
          return result(ok ? 'anchored' : 'mismatch');
        }
      } catch (_) {}
    }
    if (memoFallback) {
      try {
        const data = await memoFallback(record.signature);
        if (data && typeof data === 'object') {
          const ok = data.err === null && data.signer === issuer && Array.isArray(data.memoLogs) && data.memoLogs.includes(line);
          return result(ok ? 'anchored_server' : 'mismatch');
        }
      } catch (_) {}
    }
    return result('recorded');
  }
  /* -> {state: 'valid' | 'altered' | 'absent' | 'unavailable', reasons, root, previous_root, snapshot_date, shard, row,
         anchor: {state: 'pending' | 'recorded' | 'anchored' | 'anchored_server' | 'mismatch' | 'unread'}}
     'pending' only when the memo log was read and no record carries this root; 'unread' when the log itself could
     not be fetched or parsed, so whether a memo carries the root is unknown.
     alter(row) lets the page show what an edited row looks like: the shard is re-hashed with that row changed. */
  async function verify(mint, {base = 'data/feed/v1/', fetcher = globalThis.fetch, shown = null, rpc = null, alter = null, memoFallback = null} = {}) {
    const result = {state: 'valid', reasons: [], mint};
    try {
      const latest = JSON.parse(new TextDecoder().decode(await readBytes(fetcher, base + 'latest.json')));
      // full_sha256 is the full feed's hash as latest.json names it; full.json itself is not downloaded or hashed here.
      Object.assign(result, {root: latest.receipt?.root || null, previous_root: latest.receipt?.previous_root || null,
        snapshot_date: latest.snapshot_date, as_of: latest.as_of, full_sha256: latest.sha256});
      if (!result.root) return {...result, state: 'unavailable', reasons: ['This feed has no receipt yet.']};
      const receiptBytes = await readBytes(fetcher, base + (latest.receipt.file || 'receipt.json'));
      const receipt = JSON.parse(new TextDecoder().decode(receiptBytes));
      if (await sha256(receiptBytes) !== result.root) result.reasons.push('receipt.json does not hash to the root in latest.json');
      if (receipt.snapshot_date !== latest.snapshot_date) result.reasons.push('receipt date differs from latest.json');
      if (receipt.previous_root !== latest.receipt.previous_root) result.reasons.push('previous root differs from latest.json');
      if (receipt.full_sha256 !== latest.sha256) result.reasons.push('the receipt names another full.json');
      Object.assign(result, {rules_sha256: receipt.rules_sha256, fields: receipt.fields});
      result.shard = await shardOf(mint);
      const entry = receipt.shards?.[result.shard];
      if (!entry) return {...result, state: result.reasons.length ? 'altered' : 'absent'};
      let bytes = await readBytes(fetcher, `${base}shards/${result.shard}.jsonl`);
      let lines = new TextDecoder().decode(bytes).split('\n').filter(Boolean);
      let index = lines.findIndex(line => JSON.parse(line).mint === mint);
      if (alter && index >= 0) {
        lines = lines.map((line, i) => (i === index ? JSON.stringify(alter(JSON.parse(line))) : line));
        bytes = utf8(lines.map(line => line + '\n').join(''));
      }
      result.shard_sha256 = await sha256(bytes);
      if (result.shard_sha256 !== entry.sha256) result.reasons.push(`shard ${result.shard} does not hash to its receipt entry`);
      if (index < 0) return {...result, state: result.reasons.length ? 'altered' : 'absent'};
      result.row = JSON.parse(lines[index]);
      if (shown) for (const field of COMPARED) {
        if (field in shown && !same(shownValue(shown, field), result.row[field])) result.reasons.push(`${field} on this page differs from the receipt row`);
      }
      if (result.reasons.length) result.state = 'altered';
      let records = null, failure = '';
      try {
        records = new TextDecoder().decode(await readBytes(fetcher, base + 'commitments.jsonl')).split('\n').filter(Boolean).map(JSON.parse);
      } catch (error) { failure = error.message; }
      result.anchor = result.state === 'altered' ? {state: 'unread', reason: 'Receipt integrity check failed'} : records ? await anchorOf(records, latest, rpc, memoFallback) : {state: 'unread', reason: failure || 'commitments.jsonl unavailable'};
      return result;
    } catch (error) { return {...result, state: 'unavailable', reasons: [error.message]}; }
  }
  const api = {COMPARED, sha256, shardOf, verify, anchorOf};
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
  else scope.CensusReceipt = api;
})(globalThis);
