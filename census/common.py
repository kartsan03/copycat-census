"""Small shared helpers; all dates are timezone-aware UTC."""

import json
from datetime import datetime, timezone
from pathlib import Path

UTC = timezone.utc


def utcnow():
    return datetime.now(UTC)


def parse_time(value):
    if not value:
        return None
    try:
        result = datetime.fromisoformat(str(value).replace('Z', '+00:00'))
        if result.tzinfo is None:
            return None
        return result.astimezone(UTC)
    except (ValueError, TypeError):
        return None


def iso(value):
    return value.astimezone(UTC).isoformat(timespec='seconds').replace('+00:00', 'Z')


def write_json(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2, ensure_ascii=True, allow_nan=False) + '\n', encoding='utf-8')
