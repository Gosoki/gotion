"""页面加版本号；PostgreSQL 的搜索索引改为即时更新。"""
import sqlalchemy as sa
from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("pages", sa.Column("rev", sa.Integer(), nullable=False, server_default="1"))
    if op.get_bind().dialect.name == "postgresql":
        # 默认会先攒着，满了由某个倒霉的写入一次整理完，那一次能卡好几秒
        op.execute("ALTER INDEX ix_page_fts SET (fastupdate = off)")


def downgrade() -> None:
    if op.get_bind().dialect.name == "postgresql":
        op.execute("ALTER INDEX ix_page_fts RESET (fastupdate)")
    op.drop_column("pages", "rev")
