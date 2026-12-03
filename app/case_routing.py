"""Conservative persistent routing for ordinary DM follow-ups."""
import re
import sqlite3
import time
from datetime import datetime, timezone


def utc_time(value):
    try:
        return datetime.fromtimestamp(float(value), timezone.utc).strftime('%Y-%m-%d %H:%M:%S UTC')
    except (TypeError, ValueError, OverflowError, OSError):
        return 'Unknown'


def dm_followup_case(database, channel_id, author_id, text, now=None):
    text = text.strip()
    # Explicit requests always start a new case. Ambiguous messages do too.
    if re.search(r'\b(?:new question|different issue|how do|how can|configure|install|set up|setup)\b', text, re.I):
        return None
    followup = re.search(
        r'^(?:(?:the )?(?:upgrade|update) was\b|(?:it|that|this|yes|no|same|still|all|every|thanks|thank\s+you)\b)'
        r'|\b(?:version|android)\s*(?:version)?\s*[:=v]?\s*\d', text, re.I)
    if not followup:
        return None
    with sqlite3.connect(database, timeout=5) as conn:
        conn.row_factory = sqlite3.Row
        row = conn.execute(
            'SELECT * FROM support_cases WHERE channel_id=? AND opener_id=? '
            'ORDER BY updated_at DESC, case_id DESC LIMIT 1',
            (channel_id, author_id)).fetchone()
    if not row or row['status'] not in ('open', 'investigating'):
        return None
    age = (time.time() if now is None else now) - row['updated_at']
    return dict(row) if 0 <= age <= 1800 else None
