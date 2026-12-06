"""Commit each day's feed hash to Solana in a Memo transaction, and read the commitments back.

The memo states which feed existed when: `copycat-census feed/v1 2026-12-07 sha256:<hex> prev:<hex>`, where sha256 is
the hash of that day's data/feed/v1/full.json (the `sha256` in latest.json) and prev is the day before's. The chain of
memos, each with its block time, shows that a day's rows were fixed on that day and not rewritten later.

Rerun the check with no key:  python3 -m census.commit verify
Send today's memo (needs a funded keypair file; the secret is read only by a Node subprocess and never printed):
    python3 -m census.commit send --keypair PATH --cluster devnet|mainnet
"""

import argparse
import base64
import json
import os
import shutil
import subprocess
import sys
import time
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

from .solana import b58decode, b58encode

MEMO_PROGRAM = 'MemoSq4gqABAXKb96qnH8TysNcWxMyWCqXgDLGmfcHr'
CLUSTERS = {'mainnet': 'https://api.mainnet-beta.solana.com', 'devnet': 'https://api.devnet.solana.com'}
FEED = Path('data/feed/v1')
LOG_NAME = 'commitments.jsonl'

# Node's built-in ed25519: the keypair file (Solana CLI format, 64 numbers: seed then public key) is read here only.
SIGN_JS = r'''
const fs = require('fs'), c = require('crypto');
let key, k;
try {  // any failure prints a fixed line: an error message must never carry bytes of the keypair file
  k = Uint8Array.from(JSON.parse(fs.readFileSync(process.argv[1], 'utf8')));
  key = c.createPrivateKey({key: Buffer.concat([Buffer.from('302e020100300506032b657004220420', 'hex'),
    Buffer.from(k.slice(0, 32))]), format: 'der', type: 'pkcs8'});
} catch (e) { process.stderr.write('keypair file unreadable'); process.exit(2); }
const pub = c.createPublicKey(key).export({format: 'der', type: 'spki'}).subarray(-32);
if (k.length !== 64 || !pub.equals(Buffer.from(k.slice(32)))) { process.stderr.write('keypair halves do not match'); process.exit(2); }
process.stdout.write(c.sign(null, Buffer.from(fs.readFileSync(0, 'utf8').trim(), 'hex'), key).toString('hex'));
'''
KEYGEN_JS = r'''
const fs = require('fs'), c = require('crypto');
const {privateKey, publicKey} = c.generateKeyPairSync('ed25519');
const seed = privateKey.export({format: 'der', type: 'pkcs8'}).subarray(-32);
const pub = publicKey.export({format: 'der', type: 'spki'}).subarray(-32);
fs.writeFileSync(process.argv[1], JSON.stringify([...seed, ...pub]), {mode: 0o600, flag: 'wx'});
'''


def shortvec(n):
    """Solana's compact-u16 length prefix."""
    out = bytearray()
    while True:
        byte, n = n & 0x7f, n >> 7
        out.append(byte | (0x80 if n else 0))
        if not n:
            return bytes(out)


def memo_for(latest):
    previous = (latest.get('previous') or {}).get('sha256') or 'none'
    # The receipt root (census/receipt.py) binds each row's shard, the rules hash and the previous day's root.
    root = (latest.get('receipt') or {}).get('root')
    return (f"copycat-census feed/v{latest['feed_version']} {latest['snapshot_date']} sha256:{latest['sha256']}"
            + (f" root:{root}" if root else '') + f" prev:{previous}")


def message(payer, blockhash, memo):
    """Legacy message: one signer (payer), the Memo program, one instruction that names the payer as its signer."""
    data = memo.encode('utf-8')
    keys = [b58decode(payer), b58decode(MEMO_PROGRAM)]
    if any(len(key) != 32 for key in keys) or len(b58decode(blockhash)) != 32:
        raise ValueError('Addresses and the blockhash must be 32 bytes.')
    return (bytes([1, 0, 1]) + shortvec(2) + b''.join(keys) + b58decode(blockhash)
            + shortvec(1) + bytes([1]) + shortvec(1) + bytes([0]) + shortvec(len(data)) + data)


def public_key(keypair):
    raw = json.loads(Path(keypair).read_text())
    if len(raw) != 64:
        raise ValueError('A keypair file holds 64 numbers.')
    return b58encode(bytes(raw[32:]))


def node():
    """Node from the caller's PATH; it gets PATH only, never the rest of the environment (the daily run holds a key there)."""
    path = os.environ.get('PATH', '')
    found = shutil.which('node', path=path)
    if not found:
        raise RuntimeError('Node.js is needed to sign and was not found on PATH.')
    return [found], {'PATH': path}


def sign(payload, keypair):
    command, env = node()
    done = subprocess.run(command + ['-e', SIGN_JS, str(keypair)], input=payload.hex(), capture_output=True, text=True,
                          timeout=30, env=env)
    if done.returncode:
        raise RuntimeError('Signing failed: ' + (done.stderr.strip().splitlines() or ['no message'])[-1][:80])
    signature = bytes.fromhex(done.stdout)
    if len(signature) != 64:
        raise RuntimeError('Signing returned no 64-byte signature.')
    return signature


def keygen(path):
    command, env = node()
    subprocess.run(command + ['-e', KEYGEN_JS, str(path)], check=True, timeout=30, env=env)
    return public_key(path)


def rpc(url, method, params, opener=urllib.request.urlopen, tries=3):
    body = json.dumps({'jsonrpc': '2.0', 'id': 1, 'method': method, 'params': params}).encode()
    for attempt in range(tries):
        try:
            request = urllib.request.Request(url, data=body, headers={'Content-Type': 'application/json'})
            with opener(request, timeout=30) as response:
                reply = json.loads(response.read())
            if 'error' in reply:
                raise RuntimeError(f"{method}: {reply['error'].get('message', reply['error'])}")
            return reply['result']
        except (OSError, ValueError) as error:
            if attempt == tries - 1:
                raise RuntimeError(f'{method}: {error}') from None
            time.sleep(2 * (attempt + 1))


def read_log(path):
    path = Path(path)
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()] if path.exists() else []


def send(keypair, cluster, feed=FEED, call=rpc, wait=60):
    """Send today's memo once per feed hash and cluster; append it to commitments.jsonl."""
    feed = Path(feed)
    latest = json.loads((feed / 'latest.json').read_text())
    log = feed / LOG_NAME
    for record in read_log(log):
        if record['cluster'] == cluster and record['sha256'] == latest['sha256']:
            return record, False
    url, payer, memo = CLUSTERS[cluster], public_key(keypair), memo_for(latest)
    blockhash = call(url, 'getLatestBlockhash', [{'commitment': 'confirmed'}])['value']['blockhash']
    payload = message(payer, blockhash, memo)
    wire = shortvec(1) + sign(payload, keypair) + payload
    signature = call(url, 'sendTransaction', [base64.b64encode(wire).decode(), {'encoding': 'base64',
                                                                                'preflightCommitment': 'confirmed'}])
    status = None
    for _ in range(max(1, wait // 2)):
        status = (call(url, 'getSignatureStatuses', [[signature]])['value'] or [None])[0]
        if status and status.get('confirmationStatus') in ('confirmed', 'finalized'):
            break
        time.sleep(2)
    if not status or status.get('err') is not None:
        raise RuntimeError(f'Memo {signature} not confirmed: {status}')
    record = {'snapshot_date': latest['snapshot_date'], 'sha256': latest['sha256'],
              'previous': (latest.get('previous') or {}).get('sha256'), 'cluster': cluster, 'signer': payer,
              'signature': signature, 'slot': status.get('slot'), 'memo': memo,
              'sent_at': datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')}
    with log.open('a') as handle:
        handle.write(json.dumps(record, sort_keys=True) + '\n')
    return record, True


def git_hashes(feed):
    """SHA-256 of every committed version of full.json, from git history (empty outside a git checkout)."""
    import hashlib
    path = str(Path(feed) / 'full.json')
    try:
        commits = subprocess.run(['git', 'log', '--format=%H', '--', path], capture_output=True, text=True,
                                 check=True, timeout=60).stdout.split()
        return {hashlib.sha256(subprocess.run(['git', 'show', f'{commit}:{path}'], capture_output=True, check=True,
                                              timeout=60).stdout).hexdigest() for commit in commits}
    except (OSError, subprocess.SubprocessError):
        return set()


def verify(feed=FEED, call=rpc, cluster=None, history=None):
    """Reread every memo from Solana; check it against its record, the hash chain, git history and today's feed.

    Returns (rows, problems, notes): a problem is a mismatch; a note is a gap (a day with no memo)."""
    import hashlib
    feed = Path(feed)
    latest = json.loads((feed / 'latest.json').read_text())
    records = [r for r in read_log(feed / LOG_NAME) if cluster in (None, r['cluster'])]
    history = git_hashes(feed) if history is None else history
    problems, notes, rows = [], [], []
    if hashlib.sha256((feed / 'full.json').read_bytes()).hexdigest() != latest['sha256']:
        problems.append('full.json does not hash to latest.json sha256')
    by_cluster = {}
    for record in records:
        by_cluster.setdefault(record['cluster'], []).append(record)
        tx = call(CLUSTERS[record['cluster']], 'getTransaction',
                  [record['signature'], {'encoding': 'json', 'maxSupportedTransactionVersion': 0, 'commitment': 'confirmed'}])
        logs = ((tx or {}).get('meta') or {}).get('logMessages') or []
        keys = (tx or {}).get('transaction', {}).get('message', {}).get('accountKeys') or []
        expected = (f"copycat-census feed/v1 {record['snapshot_date']} sha256:{record['sha256']} "
                    f"prev:{record['previous'] or 'none'}")
        logged = f'Program log: Memo (len {len(expected.encode())}): "{expected}"'
        ok = bool(tx) and tx['meta'].get('err') is None and logged in logs and keys[:1] == [record['signer']]
        ok = ok and record['memo'] == expected
        when = (datetime.fromtimestamp(tx['blockTime'], timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
                if tx and tx.get('blockTime') else None)
        in_git = 'in git' if record['sha256'] in history else ('not in git' if history else 'no git')
        rows.append((record['cluster'], record['snapshot_date'], record['sha256'][:12], when, in_git,
                     'ok' if ok else 'MISMATCH'))
        if not ok:
            problems.append(f"{record['cluster']} {record['snapshot_date']}: memo on chain does not match the record")
        if history and record['sha256'] not in history:
            problems.append(f"{record['cluster']} {record['snapshot_date']}: no committed full.json has this hash")
    for name, chain in by_cluster.items():
        for before, after in zip(chain, chain[1:]):
            if after['previous'] != before['sha256']:
                notes.append(f"{name}: no memo between {before['snapshot_date']} and {after['snapshot_date']}")
        if chain[-1]['snapshot_date'] == latest['snapshot_date'] and chain[-1]['sha256'] != latest['sha256']:
            problems.append(f'{name} {latest["snapshot_date"]}: newest memo hash is not latest.json sha256')
    return rows, problems, notes


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    sub = parser.add_subparsers(dest='command', required=True)
    for name in ('send', 'verify', 'keygen', 'airdrop'):
        command = sub.add_parser(name)
        command.add_argument('--feed', default=str(FEED))
        command.add_argument('--cluster', choices=sorted(CLUSTERS), default=None if name == 'verify' else 'devnet')
        if name != 'verify':
            command.add_argument('--keypair', required=True)
    args = parser.parse_args(argv)
    if args.command == 'keygen':
        print('public key', keygen(args.keypair))
    elif args.command == 'airdrop':
        if args.cluster != 'devnet':
            parser.error('airdrop is for devnet only')
        print(rpc(CLUSTERS['devnet'], 'requestAirdrop', [public_key(args.keypair), 100_000_000]))
    elif args.command == 'send':
        record, sent = send(args.keypair, args.cluster, args.feed)
        print(('sent' if sent else 'already committed'), record['cluster'], record['snapshot_date'], record['signature'])
    else:
        rows, problems, notes = verify(args.feed, cluster=args.cluster)
        for row in rows:
            print(' '.join(str(value) for value in row))
        for note in notes:
            print('note:', note)
        verdict = 'FAIL: ' + '; '.join(problems) if problems else ('PASS' if rows else 'no memos recorded yet')
        print(f'{len(rows)} memos read; {verdict}')
        return 1 if problems else 0
    return 0


if __name__ == '__main__':
    sys.exit(main())
