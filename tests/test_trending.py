import io
import json
import os
import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest.mock import patch

from census.fetch import Client
from census.trending import record
from fixtures import NOW
from test_fetch import Clock, Opener


class TrendingTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name)
        self.clock = Clock()

    def client(self, opener):
        return Client(self.path / 'cache', 10, opener=opener, now=self.clock.now,
                      sleep=self.clock.sleep, monotonic=self.clock.monotonic, retries=0)

    def test_each_run_refetches_and_writes_both_sources(self):
        opener = Opener([{'coins': [1]}, {'data': [1]}, {'coins': [2]}, {'data': [2]}])
        with patch.dict(os.environ, {'COINGECKO_API_KEY': 'test-key'}):
            self.assertEqual(record(self.client(opener), self.path / 'out'), [])
            self.clock.date = NOW.replace(minute=(NOW.minute + 1) % 60)
            self.assertEqual(record(self.client(opener), self.path / 'out'), [])
        # Same-day cache must not serve the second hour's trending list.
        self.assertEqual(len(opener.requests), 4)
        files = sorted((self.path / 'out' / NOW.date().isoformat()).glob('*.json'))
        self.assertEqual(len(files), 4)
        saved = json.loads(files[-1].read_text())
        self.assertIn('recorded_at', saved)
        self.assertNotIn('test-key', files[-1].read_text())

    def test_failure_is_reported_not_raised(self):
        opener = Opener([urllib.error.HTTPError('https://invalid/', 401, 'no', {}, io.BytesIO()), {'data': []}])
        with patch.dict(os.environ, {'COINGECKO_API_KEY': 'test-key'}):
            self.assertEqual(record(self.client(opener), self.path / 'out'), ['search_trending'])


if __name__ == '__main__':
    unittest.main()
