"""把数据库日期订阅到外部日历。"""
import sqlalchemy as sa
from alembic import op

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None

ID, MS = sa.String(32), sa.BigInteger()


def upgrade() -> None:
    op.create_table("calendar_feeds", sa.Column("token", sa.String(64), primary_key=True),
                    sa.Column("user_id", ID, sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
                    sa.Column("database_id", ID, sa.ForeignKey("pages.id", ondelete="CASCADE"), nullable=False, index=True),
                    sa.Column("prop_id", ID, nullable=False), sa.Column("created_at", MS, nullable=False), sa.Column("last_used_at", MS),
                    sa.UniqueConstraint("user_id", "database_id", "prop_id", name="uq_calendar_feed"))


def downgrade() -> None:
    op.drop_table("calendar_feeds")
