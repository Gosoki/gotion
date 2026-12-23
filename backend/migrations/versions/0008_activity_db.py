"""动态记下所在的数据库，用来列出整张表的改动。"""
import sqlalchemy as sa
from alembic import op

revision = "0008"
down_revision = "0007"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("activities", sa.Column("db_id", sa.String(32)))
    op.execute("UPDATE activities SET db_id = (SELECT COALESCE(p.db_id, CASE WHEN p.kind = 'database' THEN p.id END) FROM pages p WHERE p.id = activities.page_id)")
    op.create_index("ix_activity_db", "activities", ["db_id", "created_at"])


def downgrade() -> None:
    op.drop_index("ix_activity_db", "activities")
    op.drop_column("activities", "db_id")
