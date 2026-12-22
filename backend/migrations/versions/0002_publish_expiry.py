"""发布可以设到期时间。"""
import sqlalchemy as sa
from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("publishes", sa.Column("expires_at", sa.BigInteger(), nullable=True))
    op.create_index("ix_publishes_expires_at", "publishes", ["expires_at"])


def downgrade() -> None:
    op.drop_index("ix_publishes_expires_at", "publishes")
    op.drop_column("publishes", "expires_at")
