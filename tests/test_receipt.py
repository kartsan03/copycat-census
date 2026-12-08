import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent / 'data'))
import make_receipt_feed  # noqa: E402


class ReceiptFixtureTests(unittest.TestCase):
    def test_committed_fixture_is_what_census_receipt_writes(self):
        """tests/test_receipt.js checks the browser against this folder; it must be Python's own output."""
        committed = Path(__file__).parent / 'data/receipt_feed'
        Path('/tmp/ptS').mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(dir='/tmp/ptS') as directory:
            make_receipt_feed.build(directory)
            built = {p.relative_to(directory): p.read_bytes() for p in Path(directory).rglob('*') if p.is_file()}
        self.assertEqual(built, {p.relative_to(committed): p.read_bytes() for p in committed.rglob('*') if p.is_file()})
