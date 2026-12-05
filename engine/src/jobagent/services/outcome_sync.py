"""Hourly check of the mailbox for replies to sent applications (tracking/outcomes.py).

Mail is read with the student's own read-only Google sign-in (mailbox.py), no model.
Each message is classified once; its id is kept in data/outcome-sync/state.json with the
last report, so the dashboard and the CLI can show what still needs the student's confirmation.
"""

from datetime import datetime, timedelta, timezone
import json
import logging
from pathlib import Path
import threading

from .. import mailbox
from ..db.repository import get_db_session
from ..tracking.outcomes import mail_query, sync

logger = logging.getLogger("jobagent.outcome_sync")
_lock = threading.Lock()
_SEEN_LIMIT = 5000


def _data_dir() -> Path:
    from ..config import get_settings
    return get_settings().data_dir / "outcome-sync"


def load_state(path: Path = None) -> dict:
    path = path or _data_dir() / "state.json"
    try:
        return json.loads(path.read_text())
    except (OSError, ValueError):
        return {}


def run_outcome_sync(days: int = 30, apply: bool = True, mail=None, state_path: Path = None) -> dict:
    """One pass; never two at once. Returns the report (recorded, review, unmatched)."""
    if not _lock.acquire(blocking=False):
        return {"skipped": "already running"}
    try:
        state_path = state_path or _data_dir() / "state.json"
        state = load_state(state_path)
        seen = set(state.get("seen", []))
        since = datetime.now(timezone.utc) - timedelta(days=days)
        messages = (mail or mailbox).recent(mail_query(since), 100, body_chars=20000, skip=seen)
        with get_db_session() as session:
            report = sync(session, messages, apply=apply, seen=seen)
        if apply:
            pending = {r["message_id"]: r for r in state.get("review", [])}
            pending.update({r["message_id"]: r for r in report["review"]})
            state.update(seen=[*seen, *report["handled"]][-_SEEN_LIMIT:],
                         review=list(pending.values())[-200:],
                         last_run_at=datetime.now(timezone.utc).isoformat(timespec="seconds"),
                         last_report={k: report[k] for k in ("recorded", "review", "unmatched")})
            state_path.parent.mkdir(parents=True, exist_ok=True)
            state_path.write_text(json.dumps(state, indent=1, ensure_ascii=False))
        logger.info("Outcome sync: %d recorded, %d for review, %d unmatched",
                    len(report["recorded"]), len(report["review"]), len(report["unmatched"]))
        return report
    except Exception:
        logger.exception("Outcome sync failed")
        raise
    finally:
        _lock.release()


def run_outcome_sync_task():
    try:
        run_outcome_sync()
    except mailbox.NotConnected:
        pass  # Gmail is optional; nothing to check until the student connects it in Setup
