'use strict';

const PUBLIC_RPC = 'https://api.mainnet-beta.solana.com';

function rpcEndpoints(upstream) {
  if (upstream !== undefined) return [upstream];
  const primary = process.env.SOLANA_RPC_URL?.trim();
  const url = URL.canParse(primary) ? new URL(primary) : null;
  if (url) url.hash = '';
  return url?.protocol === 'https:' && url.href !== `${PUBLIC_RPC}/`
    ? [primary, PUBLIC_RPC] : [PUBLIC_RPC];
}

function redactPayload(payload, endpoints) {
  const json = JSON.stringify(payload);
  const secrets = endpoints.flatMap(endpoint => {
    if (!URL.canParse(endpoint)) return [];
    const url = new URL(endpoint);
    return [endpoint, url.href, url.host, url.hostname, url.username, url.password,
      ...url.pathname.split('/'), ...url.searchParams.values()];
  }).filter(secret => secret.length >= 4 && json.includes(JSON.stringify(secret).slice(1, -1)));
  if (!secrets.length) return payload;
  // Only rewrite JSON strings, including keys, so a credential cannot change the JSON syntax.
  return JSON.parse(json.replace(/"(?:[^"\\]|\\.)*"/g, quoted => {
    let value = JSON.parse(quoted);
    for (const secret of secrets) value = value.replaceAll(secret, '[redacted]');
    return JSON.stringify(value);
  }));
}

async function postRpc(body, {timeoutMs, fetchImpl = globalThis.fetch, upstream}) {
  const endpoints = rpcEndpoints(upstream);
  const request = JSON.stringify(body);
  for (const [index, endpoint] of endpoints.entries()) {
    const hasFallback = index < endpoints.length - 1;
    try {
      const response = await fetchImpl(endpoint, {
        method: 'POST', headers: {'Content-Type': 'application/json'}, redirect: 'error',
        signal: AbortSignal.timeout(hasFallback ? Math.min(timeoutMs, 6000) : timeoutMs), body: request,
      });
      if (!response.ok) continue;
      const payload = await response.json();
      if (payload?.error || (hasFallback && body.method === 'getTransaction' && payload?.result === null)) continue;
      return redactPayload(payload, endpoints);
    } catch { /* The next endpoint gets the same request. */ }
  }
  throw new Error('Solana RPC unavailable');
}

module.exports = {postRpc};
