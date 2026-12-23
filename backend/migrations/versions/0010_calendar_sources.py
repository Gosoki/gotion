"""总日历里显示别处的日历（Google、节假日等 iCalendar 网址）。"""
import sqlalchemy as sa
from alembic import op

revision = "0010"
down_revision = "0009"
branch_labels = None
depends_on = None

ID, MS = sa.String(32), sa.BigInteger()


def upgrade() -> None:
    op.create_table("calendar_sources", sa.Column("id", ID, primary_key=True), sa.Column("user_id", ID, sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True),
                    sa.Column("name", sa.String(200), nullable=False), sa.Column("url", sa.String(2000), nullable=False), sa.Column("color", sa.String(16), nullable=False), sa.Column("created_at", MS, nullable=False))


def downgrade() -> None:
    op.drop_table("calendar_sources")
