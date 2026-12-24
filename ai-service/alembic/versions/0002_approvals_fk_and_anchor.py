"""Add historical anchor (incident 201) and fk_approvals_incident_id (ON DELETE RESTRICT).

Revision ID: 0002_approvals_fk_and_anchor
Revises: a33fc248c6aa
Create Date: 2026-12-24 16:35:00.000000
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "0002_approvals_fk_and_anchor"
down_revision: Union[str, Sequence[str], None] = "a33fc248c6aa"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Reconcile orphan incident_id=201 (if present), sync sequence, add RESTRICT FK."""
    # 1. Anchor (idempotent): insert incident 201 only if orphan approvals reference it
    #    and incident 201 does not already exist.
    op.execute(
        sa.text(
            """
            INSERT INTO incidents (
                id, tenant, source, title, status, result_json, created_at, updated_at
            )
            SELECT
                201,
                'acme',
                'test_harness_baseline',
                '[Historical Test Suite] Automated OOM Remediation Baseline (Incident 201)',
                'closed',
                '{"reconciliation_type": "historical_test_harness_anchor", "reason": "Preserves referential integrity for legacy pre-foreign-key test approvals referencing incident_id=201", "original_context": "tests/test_pipeline.py"}',
                TIMESTAMPTZ '2026-11-13 11:59:44.301074+00:00',
                TIMESTAMPTZ '2026-11-24 18:49:42.229292+00:00'
            WHERE EXISTS (SELECT 1 FROM approvals WHERE incident_id = 201)
              AND NOT EXISTS (SELECT 1 FROM incidents WHERE id = 201)
            ON CONFLICT (id) DO NOTHING;
            """
        )
    )

    # 2. Sequence sync (never moves backwards): advance incidents serial sequence.
    op.execute(
        sa.text(
            """
            SELECT setval(
                pg_get_serial_sequence('incidents', 'id'),
                GREATEST(
                    COALESCE((SELECT MAX(id) FROM incidents), 1),
                    (SELECT last_value FROM incidents_id_seq)
                ),
                (
                    (SELECT MAX(id) IS NOT NULL FROM incidents)
                    OR (SELECT is_called FROM incidents_id_seq)
                )
            );
            """
        )
    )

    # 3. Foreign key: enforce approvals.incident_id -> incidents.id with ON DELETE RESTRICT.
    op.create_foreign_key(
        "fk_approvals_incident_id",
        "approvals",
        "incidents",
        ["incident_id"],
        ["id"],
        ondelete="RESTRICT",
    )


def downgrade() -> None:
    """Drop FK constraint only; preserve historical incident 201 and all approval rows."""
    op.drop_constraint("fk_approvals_incident_id", "approvals", type_="foreignkey")
