"""Per-mint receipts for the daily feed: every row sits in one of 256 shard files (by the first byte of
sha256(mint)), receipt.json lists each shard's sha256 with the feed's schema fields, the hash of the rules that
decide a row and the previous day's root, and the day's root is sha256(receipt.json). A browser checks one mint
from one shard and the receipt instead of the whole feed."""

import argparse
import hashlib
import json
from pathlib import Path

from .feed import encoded

ROOT = Path(__file__).resolve().parents[1]
# The files whose rules decide a feed row: matching, tiers and coin links, the feed itself, the browser check.
RULES_FILES = ('census/classify.py', 'census/derived.py', 'census/feed.py', 'census/static/mintcheck.js')


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def shard_of(mint):
    return sha256(mint.encode('utf-8'))[:2]


def shards(rows):
    """{shard id: JSON Lines bytes}, rows in mint order, each line the row's canonical encoding."""
    groups = {}
    for row in sorted(rows, key=lambda row: row['mint']):
        groups.setdefault(shard_of(row['mint']), []).append(encoded(row))
    return {key: b''.join(lines) for key, lines in sorted(groups.items())}


def rules_sha256(root=ROOT, files=RULES_FILES):
    return sha256(b''.join(f'{name} {sha256((Path(root) / name).read_bytes())}\n'.encode() for name in files))


def manifest(rows, snapshot_date, full_sha256, previous_root, rules):
    parts = shards(rows)
    return {'feed_version': '1', 'snapshot_date': snapshot_date, 'full_sha256': full_sha256,
            'rows': len(rows), 'fields': sorted({key for row in rows for key in row}),
            'rules_sha256': rules, 'rules_files': list(RULES_FILES), 'previous_root': previous_root,
            'shard_rule': 'first two hex digits of sha256(mint)',
            'shards': {key: {'sha256': sha256(data), 'rows': data.count(b'\n')} for key, data in parts.items()}}, parts


def write(out, rows, snapshot_date, full_sha256, previous_root, rules=None):
    """Writes receipt.json and shards/<id>.jsonl under out; returns the day's root."""
    out = Path(out)
    body, parts = manifest(rows, snapshot_date, full_sha256, previous_root, rules or rules_sha256())
    folder = out / 'shards'
    folder.mkdir(parents=True, exist_ok=True)
    for path in folder.glob('*.jsonl'):
        if path.stem not in parts:
            path.unlink()
    for key, data in parts.items():
        (folder / f'{key}.jsonl').write_bytes(data)
    data = encoded(body)
    (out / 'receipt.json').write_bytes(data)
    return sha256(data)


def check(feed_dir, mint):
    """The receipt state of one mint in a published feed folder: (state, detail). States: 'valid' (row found and
    every hash matches latest.json's root), 'altered' (a hash does not match), 'absent' (not in today's feed)."""
    feed_dir = Path(feed_dir)
    latest = json.loads((feed_dir / 'latest.json').read_text(encoding='utf-8'))
    root = (latest.get('receipt') or {}).get('root')
    receipt = (feed_dir / 'receipt.json').read_bytes()
    if not root or sha256(receipt) != root:
        return 'altered', 'receipt.json does not hash to the root in latest.json'
    body = json.loads(receipt)
    if body['full_sha256'] != latest['sha256']:
        return 'altered', 'receipt names another full.json'
    key = shard_of(mint)
    if key not in body['shards']:
        return 'absent', f'no shard {key} today'
    data = (feed_dir / 'shards' / f'{key}.jsonl').read_bytes()
    if sha256(data) != body['shards'][key]['sha256']:
        return 'altered', f'shard {key} does not match the receipt'
    for line in data.splitlines(keepends=True):
        row = json.loads(line)
        if row['mint'] == mint:
            return 'valid', row
    return 'absent', f'not in shard {key}'


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('mint')
    parser.add_argument('--feed', type=Path, default=Path('site/data/feed/v1'))
    args = parser.parse_args(argv)
    try:
        state, detail = check(args.feed, args.mint)
    except (OSError, ValueError, KeyError) as error:
        print(f'Unable to check: {error}')
        return 1
    print(state, json.dumps(detail, sort_keys=True) if isinstance(detail, dict) else detail)
    return 0 if state == 'valid' else 2


if __name__ == '__main__':
    raise SystemExit(main())
