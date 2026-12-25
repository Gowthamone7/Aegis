"""
Unit & Integration tests for lightweight DB maintenance (running on aegis_test_db).
"""
from __future__ import annotations

import hashlib
import uuid
from datetime import datetime, timedelta, timezone

from eka.auth import DEVELOPER
from eka.db import SessionLocal, UserInvite
from eka.maintenance import cleanup_expired_invites


def _token_hash() -> str:
    return hashlib.sha256(uuid.uuid4().bytes).hexdigest()


def test_cleanup_expired_invites_preserves_active_and_used():
    now = datetime.now(timezone.utc)
    created_ids: list[int] = []
    expired_unused_id = None
    active_unused_id = None
    expired_used_id = None

    try:
        with SessionLocal() as db:
            expired_unused = UserInvite(
                token_hash=_token_hash(),
                tenant="acme",
                role=DEVELOPER,
                expires_at=now - timedelta(hours=2),
                used_at=None,
            )
            active_unused = UserInvite(
                token_hash=_token_hash(),
                tenant="acme",
                role=DEVELOPER,
                expires_at=now + timedelta(hours=24),
                used_at=None,
            )
            expired_used = UserInvite(
                token_hash=_token_hash(),
                tenant="acme",
                role=DEVELOPER,
                expires_at=now - timedelta(hours=2),
                used_at=now - timedelta(hours=1),
            )
            db.add_all([expired_unused, active_unused, expired_used])
            db.commit()
            expired_unused_id = expired_unused.id
            active_unused_id = active_unused.id
            expired_used_id = expired_used.id
            created_ids = [expired_unused_id, active_unused_id, expired_used_id]

            deleted = cleanup_expired_invites(db)
            db.commit()

            assert deleted >= 1
            assert db.get(UserInvite, expired_unused_id) is None
            assert db.get(UserInvite, active_unused_id) is not None
            assert db.get(UserInvite, expired_used_id) is not None
    finally:
        with SessionLocal() as db:
            if created_ids:
                db.query(UserInvite).filter(UserInvite.id.in_(created_ids)).delete(
                    synchronize_session=False
                )
                db.commit()
