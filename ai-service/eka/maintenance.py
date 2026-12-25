"""
Lightweight database maintenance helpers and CLI entrypoint for AEGIS.

Usage (inside Docker or local ai-service/):
    python -m eka.maintenance
"""
from __future__ import annotations

import logging
import sys
from datetime import datetime, timezone

from sqlalchemy.orm import Session

from .db import SessionLocal, UserInvite

log = logging.getLogger(__name__)


def cleanup_expired_invites(db: Session) -> int:
    """
    Delete expired, unused rows from user_invites.

    Used invites are intentionally retained for audit-trail integrity.
    Caller is responsible for committing the transaction.
    """
    now = datetime.now(timezone.utc)
    deleted = (
        db.query(UserInvite)
        .filter(UserInvite.expires_at < now, UserInvite.used_at.is_(None))
        .delete(synchronize_session=False)
    )
    return int(deleted or 0)


def main() -> int:
    with SessionLocal() as db:
        try:
            deleted = cleanup_expired_invites(db)
            db.commit()
        except Exception as exc:
            db.rollback()
            log.error("Failed to clean up expired invites: %s", type(exc).__name__)
            print(f"Error cleaning up expired invites: {exc}", file=sys.stderr)
            return 1

    print(f"Deleted {deleted} expired unused invite(s).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
