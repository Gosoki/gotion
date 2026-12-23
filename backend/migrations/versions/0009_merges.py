"""合并重复条目时改了什么，供撤销用。"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0009"
down_revision = "0008"
branch_labels = None
depends_on = None

ID, MS = sa.String(32), sa.BigInteger()


def upgrade() -> None:
    op.create_table("page_merges", sa.Column("id", ID, primary_key=True), sa.Column("page_id", ID, sa.ForeignKey("pages.id", ondelete="CASCADE"), nullable=False, index=True),
                    sa.Column("into_id", ID, sa.ForeignKey("pages.id", ondelete="CASCADE"), nullable=False, index=True), sa.Column("user_id", ID, nullable=False), sa.Column("created_at", MS, nullable=False),
                    sa.Column("data", sa.JSON().with_variant(postgresql.JSONB(), "postgresql"), nullable=False))


def downgrade() -> None:
    op.drop_table("page_merges")
