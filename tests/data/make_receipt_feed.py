# Rebuild: PYTHONPATH=. python3 tests/data/make_receipt_feed.py tests/data/receipt_feed
"""A three-row feed folder with receipts (fixed rules hash) for tests/test_receipt.js."""
import hashlib
import json
import sys
from pathlib import Path

from census import receipt
from census.feed import encoded

ROWS = [{'mint': mint, 'anchor': 'XLM', 'token_name': name, 'tier': tier, 'lists_coin_links': links,
         'first_seen_at': '2026-12-06T00:40:00Z', 'creator': creator, 'creation_signature': None, 'corrected': None}
        for mint, name, tier, links, creator in [
            ('4rE5nBF2gH65JR2AMwXbjFSab3afMZhpg5CuPLZyRwwW', 'Stellar', 'lookalike', ['website', 'x'], 'C1'),
            ('2aTLqn7j4wtBfoErgkimNnNLo7CvziRN1zB5PKmeDbcv', 'Stellar étoile ★', 'ticker_share', [], None),
            ('9xktabcdefghijkmnopqrstuvwxyzABCDEFGHJKLMNP', 'XLM', 'lookalike', None, 'C2')]]


def build(out):
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    rows = sorted(ROWS, key=lambda row: row['mint'])
    full = encoded(rows)
    (out / 'full.json').write_bytes(full)
    digest = hashlib.sha256(full).hexdigest()
    root = receipt.write(out, rows, '2026-12-06', digest, 'ab' * 32, rules='0' * 64)
    (out / 'latest.json').write_bytes(encoded({'feed_version': '1', 'snapshot_date': '2026-12-06', 'sha256': digest,
                                               'as_of': '2026-12-06T00:40:00Z',
                                               'receipt': {'root': root, 'previous_root': 'ab' * 32, 'file': 'receipt.json'}}))
    memo = f'copycat-census feed/v1 2026-12-06 sha256:{digest} root:{root} prev:none'
    (out / 'commitments.jsonl').write_text(json.dumps({'memo': memo, 'signature': 'SIG', 'slot': 7, 'cluster': 'mainnet'}) + '\n')
    return root


if __name__ == '__main__':
    print(build(sys.argv[1]))
