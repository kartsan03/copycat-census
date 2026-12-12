"""Offline regression for the day that had a memo but no full.json at the normal Git path."""
import hashlib
import json
import unittest
from pathlib import Path

from census import commit, receipt


class FeedArchiveTests(unittest.TestCase):
    def test_december_9_has_both_committed_digests_and_256_shards(self):
        day = '2026-12-09'
        root = Path(__file__).resolve().parents[1]
        records = commit.read_log(root / commit.FEED / commit.LOG_NAME)
        pin = next(r for r in records if r['snapshot_date'] == day)
        folder = root / 'docs/audit/feed' / day
        full = (folder / 'full.json').read_bytes()
        manifest = (folder / 'receipt.json').read_bytes()
        self.assertEqual(hashlib.sha256(full).hexdigest(), pin['sha256'])
        self.assertEqual(hashlib.sha256(manifest).hexdigest(), pin['root'])
        data = json.loads(manifest)
        self.assertEqual(data['snapshot_date'], day)
        self.assertEqual(data['full_sha256'], pin['sha256'])
        shards = receipt.shards(json.loads(full))
        self.assertEqual(set(shards), set(data['shards']))
        self.assertEqual(len(shards), 256)
        for key, block in shards.items():
            self.assertEqual(hashlib.sha256(block).hexdigest(), data['shards'][key]['sha256'])
