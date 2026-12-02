"""Private derived results that survive the daily HTTP cache."""

import json
import os
import tempfile
from pathlib import Path


class Store:
    def __init__(self, path='data/store'):
        self.path = Path(path)

    def read(self, name):
        try:
            value = json.loads((self.path / name).read_text(encoding='utf-8'))
            return value if isinstance(value, dict) else {}
        except (OSError, ValueError):
            return {}

    def write(self, name, value):
        path = self.path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = None
        try:
            with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', dir=path.parent,
                                             prefix=path.name + '.', delete=False) as stream:
                temporary = stream.name
                json.dump(value, stream, indent=2, ensure_ascii=True, allow_nan=False)
                stream.write('\n')
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary, path)
        finally:
            if temporary and os.path.exists(temporary):
                os.unlink(temporary)
