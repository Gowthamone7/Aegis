"""
Unit tests for Hash-Chained Audit Trail Integrity
"""
from eka.db import SessionLocal, append_audit, verify_audit_chain, init_db, AuditLog


def test_audit_hash_chain_append_and_verify():
    init_db()
    with SessionLocal() as db:
        # Append 3 audit events to chain
        e1 = append_audit(db, "acme", "dev@acme", "TEST_ACTION_1", "Detail 1")
        e2 = append_audit(db, "acme", "dev@acme", "TEST_ACTION_2", "Detail 2")
        e3 = append_audit(db, "globex", "mgr@globex", "TEST_ACTION_3", "Detail 3")

        try:
            valid, broken = verify_audit_chain(db)
            assert valid is True
            assert len(broken) == 0
        finally:
            # Clean up only test records so base chain remains intact
            db.delete(e3)
            db.delete(e2)
            db.delete(e1)
            db.commit()


def test_audit_hash_chain_detects_tampering():
    init_db()
    with SessionLocal() as db:
        e1 = append_audit(db, "acme", "actor", "ACTION_A", "Authentic")
        e2 = append_audit(db, "acme", "actor", "ACTION_B", "Authentic")

        try:
            # Tamper with the newly added test record
            e2.detail = "TAMPERED_BY_ATTACKER"
            db.commit()

            valid, broken = verify_audit_chain(db)
            assert valid is False
            assert len(broken) > 0
        finally:
            # Clean up only test records so base chain returns to pristine state
            db.delete(e2)
            db.delete(e1)
            db.commit()
