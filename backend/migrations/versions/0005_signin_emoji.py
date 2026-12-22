"""通行密钥与单点登录、自定义表情、单个讨论静音。"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


ID, MS = sa.String(32), sa.BigInteger()
JSON = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")


def _fk(name: str, target: str, **kw) -> sa.Column:
    return sa.Column(name, ID, sa.ForeignKey(target, ondelete="CASCADE"), nullable=False, **kw)


def upgrade() -> None:
    op.create_table("passkeys", sa.Column("id", sa.String(64), primary_key=True), _fk("user_id", "users.id", index=True), sa.Column("credential", sa.LargeBinary(), nullable=False),
                    sa.Column("public_key", sa.LargeBinary(), nullable=False), sa.Column("sign_count", sa.BigInteger(), nullable=False), sa.Column("name", sa.String(100), nullable=False),
                    sa.Column("created_at", MS, nullable=False), sa.Column("last_used_at", MS))
    op.create_table("identities", sa.Column("id", sa.String(64), primary_key=True), _fk("user_id", "users.id", index=True), sa.Column("issuer", sa.String(300), nullable=False),
                    sa.Column("email", sa.String(320)), sa.Column("created_at", MS, nullable=False))
    op.create_table("auth_flows", sa.Column("id", sa.String(64), primary_key=True), sa.Column("data", JSON, nullable=False), sa.Column("expires_at", MS, nullable=False))
    op.create_table("custom_emojis", sa.Column("id", ID, primary_key=True), _fk("workspace_id", "workspaces.id", index=True), sa.Column("name", sa.String(50), nullable=False),
                    sa.Column("url", sa.String(500), nullable=False), sa.Column("created_by", ID, nullable=False), sa.Column("created_at", MS, nullable=False), sa.Column("removed_at", MS))
    op.create_table("discussion_mutes", _fk("user_id", "users.id", primary_key=True), _fk("discussion_id", "discussions.id", primary_key=True))
    with op.batch_alter_table("reactions") as t:
        t.alter_column("emoji", type_=sa.String(500), existing_type=sa.String(32), existing_nullable=False)


def downgrade() -> None:
    for t in ("discussion_mutes", "custom_emojis", "auth_flows", "identities", "passkeys"):
        op.drop_table(t)
