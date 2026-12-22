"""操作记录。"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None

ID, MS = sa.String(32), sa.BigInteger()


def upgrade() -> None:
    op.create_table("audit_entries", sa.Column("id", ID, primary_key=True), sa.Column("workspace_id", ID, sa.ForeignKey("workspaces.id", ondelete="CASCADE")),
                    sa.Column("user_id", ID, nullable=False), sa.Column("action", sa.String(40), nullable=False),
                    sa.Column("data", sa.JSON().with_variant(postgresql.JSONB(), "postgresql"), nullable=False), sa.Column("created_at", MS, nullable=False, index=True))
    op.create_index("ix_audit_ws", "audit_entries", ["workspace_id", "id"])


def downgrade() -> None:
    op.drop_table("audit_entries")
