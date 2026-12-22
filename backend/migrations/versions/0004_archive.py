"""页面可以归档：从侧边栏、搜索和表格里收起来，但不删除。"""
import sqlalchemy as sa
from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("pages", sa.Column("archived_at", sa.BigInteger(), nullable=True))


def downgrade() -> None:
    op.drop_column("pages", "archived_at")
