"""初始结构。写成显式 DDL：以后改模型时另加迁移，这里不再变。"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None

JSON = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")
POSITION = sa.String(255).with_variant(sa.String(255, collation="C"), "postgresql")  # 排序键按字节序比较
SERIAL = sa.BigInteger().with_variant(sa.Integer(), "sqlite")

# 全文索引由各数据库自带的引擎承担，见 app/fts.py
FTS = {
    "sqlite": [
        "CREATE VIRTUAL TABLE page_fts USING fts5(page_id UNINDEXED, title, body, tokenize='unicode61')",
        "CREATE TABLE page_fts_map (rowid INTEGER PRIMARY KEY, page_id TEXT NOT NULL UNIQUE)",
    ],
    "postgresql": [
        "CREATE TABLE page_fts (page_id varchar(32) PRIMARY KEY REFERENCES pages(id) ON DELETE CASCADE, tsv tsvector NOT NULL)",
        "CREATE INDEX ix_page_fts ON page_fts USING gin(tsv)",
    ],
}


def upgrade() -> None:
    op.create_table('outbox',
        sa.Column('id', SERIAL, autoincrement=True, nullable=False),
        sa.Column('payload', sa.LargeBinary(), nullable=False),
        sa.Column('created_at', sa.BigInteger(), nullable=False),
        sa.PrimaryKeyConstraint('id')
    )
    op.create_index('ix_outbox_created_at', 'outbox', ['created_at'], unique=False)
    op.create_table('settings',
        sa.Column('key', sa.String(64), nullable=False),
        sa.Column('value', JSON, nullable=False),
        sa.PrimaryKeyConstraint('key')
    )
    op.create_table('throttles',
        sa.Column('key', sa.String(200), nullable=False),
        sa.Column('count', sa.Integer(), nullable=False),
        sa.Column('reset_at', sa.BigInteger(), nullable=False),
        sa.PrimaryKeyConstraint('key')
    )
    op.create_table('users',
        sa.Column('id', sa.String(32), nullable=False),
        sa.Column('email', sa.String(320), nullable=False),
        sa.Column('name', sa.String(100), nullable=False),
        sa.Column('avatar', sa.String(500), nullable=True),
        sa.Column('password_hash', sa.String(300), nullable=False),
        sa.Column('totp_secret', sa.String(64), nullable=True),
        sa.Column('totp_last_step', sa.BigInteger(), nullable=True),
        sa.Column('settings', JSON, nullable=False),
        sa.Column('is_admin', sa.Boolean(), nullable=False),
        sa.Column('created_at', sa.BigInteger(), nullable=False),
        sa.Column('disabled_at', sa.BigInteger(), nullable=True),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('email')
    )
    op.create_table('workspaces',
        sa.Column('id', sa.String(32), nullable=False),
        sa.Column('name', sa.String(100), nullable=False),
        sa.Column('icon', sa.String(500), nullable=True),
        sa.Column('settings', JSON, nullable=False),
        sa.Column('created_by', sa.String(32), nullable=False),
        sa.Column('created_at', sa.BigInteger(), nullable=False),
        sa.PrimaryKeyConstraint('id')
    )
    op.create_table('api_tokens',
        sa.Column('id', sa.String(32), nullable=False),
        sa.Column('workspace_id', sa.String(32), nullable=False),
        sa.Column('user_id', sa.String(32), nullable=False),
        sa.Column('name', sa.String(100), nullable=False),
        sa.Column('prefix', sa.String(16), nullable=False),
        sa.Column('token_hash', sa.String(64), nullable=False),
        sa.Column('readonly', sa.Boolean(), nullable=False),
        sa.Column('created_at', sa.BigInteger(), nullable=False),
        sa.Column('last_used_at', sa.BigInteger(), nullable=True),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['workspace_id'], ['workspaces.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('token_hash')
    )
    op.create_index('ix_api_tokens_user_id', 'api_tokens', ['user_id'], unique=False)
    op.create_table('files',
        sa.Column('id', sa.String(32), nullable=False),
        sa.Column('workspace_id', sa.String(32), nullable=False),
        sa.Column('page_id', sa.String(32), nullable=True),
        sa.Column('name', sa.String(300), nullable=False),
        sa.Column('mime', sa.String(150), nullable=False),
        sa.Column('size', sa.BigInteger(), nullable=False),
        sa.Column('sha256', sa.String(64), nullable=False),
        sa.Column('created_by', sa.String(32), nullable=True),
        sa.Column('created_at', sa.BigInteger(), nullable=False),
        sa.ForeignKeyConstraint(['workspace_id'], ['workspaces.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id')
    )
    op.create_index('ix_files_sha256', 'files', ['sha256'], unique=False)
    op.create_table('groups',
        sa.Column('id', sa.String(32), nullable=False),
        sa.Column('workspace_id', sa.String(32), nullable=False),
        sa.Column('name', sa.String(100), nullable=False),
        sa.Column('icon', sa.String(500), nullable=True),
        sa.ForeignKeyConstraint(['workspace_id'], ['workspaces.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id')
    )
    op.create_index('ix_groups_workspace_id', 'groups', ['workspace_id'], unique=False)
    op.create_table('invites',
        sa.Column('id', sa.String(32), nullable=False),
        sa.Column('workspace_id', sa.String(32), nullable=False),
        sa.Column('token', sa.String(64), nullable=False),
        sa.Column('email', sa.String(320), nullable=True),
        sa.Column('role', sa.String(16), nullable=False),
        sa.Column('page_id', sa.String(32), nullable=True),
        sa.Column('page_role', sa.String(16), nullable=True),
        sa.Column('created_by', sa.String(32), nullable=False),
        sa.Column('created_at', sa.BigInteger(), nullable=False),
        sa.Column('expires_at', sa.BigInteger(), nullable=False),
        sa.Column('max_uses', sa.Integer(), nullable=False),
        sa.Column('uses', sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(['workspace_id'], ['workspaces.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('token')
    )
    op.create_index('ix_invites_workspace_id', 'invites', ['workspace_id'], unique=False)
    op.create_table('members',
        sa.Column('workspace_id', sa.String(32), nullable=False),
        sa.Column('user_id', sa.String(32), nullable=False),
        sa.Column('role', sa.String(16), nullable=False),
        sa.Column('created_at', sa.BigInteger(), nullable=False),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['workspace_id'], ['workspaces.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('workspace_id', 'user_id')
    )
    op.create_index('ix_members_user_id', 'members', ['user_id'], unique=False)
    op.create_table('notifications',
        sa.Column('id', sa.String(32), nullable=False),
        sa.Column('user_id', sa.String(32), nullable=False),
        sa.Column('workspace_id', sa.String(32), nullable=False),
        sa.Column('type', sa.String(32), nullable=False),
        sa.Column('page_id', sa.String(32), nullable=True),
        sa.Column('actor_id', sa.String(32), nullable=True),
        sa.Column('data', JSON, nullable=False),
        sa.Column('created_at', sa.BigInteger(), nullable=False),
        sa.Column('read_at', sa.BigInteger(), nullable=True),
        sa.Column('archived_at', sa.BigInteger(), nullable=True),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['workspace_id'], ['workspaces.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id')
    )
    op.create_index('ix_notif_user', 'notifications', ['user_id', 'workspace_id', 'archived_at', 'created_at'], unique=False)
    op.create_table('pages',
        sa.Column('id', sa.String(32), nullable=False),
        sa.Column('workspace_id', sa.String(32), nullable=False),
        sa.Column('parent_id', sa.String(32), nullable=True),
        sa.Column('db_id', sa.String(32), nullable=True),
        sa.Column('kind', sa.String(16), nullable=False),
        sa.Column('title', sa.Text(), nullable=False),
        sa.Column('icon', sa.String(500), nullable=True),
        sa.Column('cover', sa.String(500), nullable=True),
        sa.Column('props', JSON, nullable=False),
        sa.Column('settings', JSON, nullable=False),
        sa.Column('position', POSITION, nullable=False),
        sa.Column('teamspace_id', sa.String(32), nullable=True),
        sa.Column('owner_id', sa.String(32), nullable=True),
        sa.Column('inherit', sa.Boolean(), nullable=False),
        sa.Column('is_template', sa.Boolean(), nullable=False),
        sa.Column('num', sa.Integer(), nullable=True),
        sa.Column('created_by', sa.String(32), nullable=False),
        sa.Column('created_at', sa.BigInteger(), nullable=False),
        sa.Column('updated_by', sa.String(32), nullable=False),
        sa.Column('updated_at', sa.BigInteger(), nullable=False),
        sa.Column('trashed_at', sa.BigInteger(), nullable=True),
        sa.Column('trashed_by', sa.String(32), nullable=True),
        sa.ForeignKeyConstraint(['workspace_id'], ['workspaces.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id')
    )
    op.create_index('ix_pages_db', 'pages', ['db_id', 'position'], unique=False)
    op.create_index('ix_pages_parent', 'pages', ['parent_id'], unique=False)
    op.create_index('ix_pages_ws_kind', 'pages', ['workspace_id', 'db_id', 'trashed_at'], unique=False)
    op.create_index('ix_pages_ws_updated', 'pages', ['workspace_id', 'updated_at'], unique=False)
    op.create_table('password_resets',
        sa.Column('id', sa.String(64), nullable=False),
        sa.Column('user_id', sa.String(32), nullable=False),
        sa.Column('expires_at', sa.BigInteger(), nullable=False),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id')
    )
    op.create_table('sessions',
        sa.Column('id', sa.String(64), nullable=False),
        sa.Column('user_id', sa.String(32), nullable=False),
        sa.Column('created_at', sa.BigInteger(), nullable=False),
        sa.Column('last_seen_at', sa.BigInteger(), nullable=False),
        sa.Column('expires_at', sa.BigInteger(), nullable=False),
        sa.Column('user_agent', sa.String(400), nullable=True),
        sa.Column('ip', sa.String(64), nullable=True),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id')
    )
    op.create_index('ix_sessions_user_id', 'sessions', ['user_id'], unique=False)
    op.create_table('teamspaces',
        sa.Column('id', sa.String(32), nullable=False),
        sa.Column('workspace_id', sa.String(32), nullable=False),
        sa.Column('name', sa.String(100), nullable=False),
        sa.Column('icon', sa.String(500), nullable=True),
        sa.Column('description', sa.Text(), nullable=True),
        sa.Column('access', sa.String(16), nullable=False),
        sa.Column('default_role', sa.String(16), nullable=False),
        sa.Column('auto_join', sa.Boolean(), nullable=False),
        sa.Column('position', POSITION, nullable=False),
        sa.Column('created_by', sa.String(32), nullable=False),
        sa.Column('created_at', sa.BigInteger(), nullable=False),
        sa.ForeignKeyConstraint(['workspace_id'], ['workspaces.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id')
    )
    op.create_index('ix_teamspaces_workspace_id', 'teamspaces', ['workspace_id'], unique=False)
    op.create_table('activities',
        sa.Column('id', sa.String(32), nullable=False),
        sa.Column('workspace_id', sa.String(32), nullable=False),
        sa.Column('page_id', sa.String(32), nullable=False),
        sa.Column('user_id', sa.String(32), nullable=True),
        sa.Column('type', sa.String(32), nullable=False),
        sa.Column('data', JSON, nullable=False),
        sa.Column('created_at', sa.BigInteger(), nullable=False),
        sa.ForeignKeyConstraint(['page_id'], ['pages.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['workspace_id'], ['workspaces.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id')
    )
    op.create_index('ix_activity_page', 'activities', ['page_id', 'created_at'], unique=False)
    op.create_table('automations',
        sa.Column('id', sa.String(32), nullable=False),
        sa.Column('database_id', sa.String(32), nullable=False),
        sa.Column('name', sa.String(200), nullable=False),
        sa.Column('trigger', JSON, nullable=False),
        sa.Column('actions', JSON, nullable=False),
        sa.Column('enabled', sa.Boolean(), nullable=False),
        sa.Column('created_by', sa.String(32), nullable=False),
        sa.Column('created_at', sa.BigInteger(), nullable=False),
        sa.Column('last_run_at', sa.BigInteger(), nullable=True),
        sa.Column('last_error', sa.Text(), nullable=True),
        sa.ForeignKeyConstraint(['database_id'], ['pages.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id')
    )
    op.create_index('ix_automations_database_id', 'automations', ['database_id'], unique=False)
    op.create_table('db_properties',
        sa.Column('database_id', sa.String(32), nullable=False),
        sa.Column('id', sa.String(32), nullable=False),
        sa.Column('name', sa.String(200), nullable=False),
        sa.Column('type', sa.String(32), nullable=False),
        sa.Column('config', JSON, nullable=False),
        sa.Column('description', sa.Text(), nullable=True),
        sa.Column('position', POSITION, nullable=False),
        sa.Column('deleted_at', sa.BigInteger(), nullable=True),
        sa.ForeignKeyConstraint(['database_id'], ['pages.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('database_id', 'id')
    )
    op.create_table('db_views',
        sa.Column('id', sa.String(32), nullable=False),
        sa.Column('database_id', sa.String(32), nullable=False),
        sa.Column('host_id', sa.String(32), nullable=True),
        sa.Column('name', sa.String(200), nullable=False),
        sa.Column('type', sa.String(32), nullable=False),
        sa.Column('config', JSON, nullable=False),
        sa.Column('position', POSITION, nullable=False),
        sa.Column('created_by', sa.String(32), nullable=False),
        sa.ForeignKeyConstraint(['database_id'], ['pages.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id')
    )
    op.create_index('ix_db_views_database_id', 'db_views', ['database_id'], unique=False)
    op.create_index('ix_db_views_host_id', 'db_views', ['host_id'], unique=False)
    op.create_table('discussions',
        sa.Column('id', sa.String(32), nullable=False),
        sa.Column('page_id', sa.String(32), nullable=False),
        sa.Column('anchor', JSON, nullable=True),
        sa.Column('quote', sa.Text(), nullable=True),
        sa.Column('created_by', sa.String(32), nullable=False),
        sa.Column('created_at', sa.BigInteger(), nullable=False),
        sa.Column('resolved_at', sa.BigInteger(), nullable=True),
        sa.Column('resolved_by', sa.String(32), nullable=True),
        sa.ForeignKeyConstraint(['page_id'], ['pages.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id')
    )
    op.create_index('ix_discussions_page_id', 'discussions', ['page_id'], unique=False)
    op.create_table('docs',
        sa.Column('id', sa.String(32), nullable=False),
        sa.Column('page_id', sa.String(32), nullable=False),
        sa.Column('state', sa.LargeBinary(), nullable=True),
        sa.Column('updated_at', sa.BigInteger(), nullable=False),
        sa.Column('derived_seq', sa.BigInteger(), nullable=False),
        sa.ForeignKeyConstraint(['page_id'], ['pages.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id')
    )
    op.create_index('ix_docs_page_id', 'docs', ['page_id'], unique=False)
    op.create_table('favorites',
        sa.Column('user_id', sa.String(32), nullable=False),
        sa.Column('page_id', sa.String(32), nullable=False),
        sa.Column('position', POSITION, nullable=False),
        sa.ForeignKeyConstraint(['page_id'], ['pages.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('user_id', 'page_id')
    )
    op.create_table('group_members',
        sa.Column('group_id', sa.String(32), nullable=False),
        sa.Column('user_id', sa.String(32), nullable=False),
        sa.ForeignKeyConstraint(['group_id'], ['groups.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('group_id', 'user_id')
    )
    op.create_index('ix_group_members_user_id', 'group_members', ['user_id'], unique=False)
    op.create_table('page_links',
        sa.Column('source_id', sa.String(32), nullable=False),
        sa.Column('target_id', sa.String(32), nullable=False),
        sa.Column('kind', sa.String(8), nullable=False),
        sa.ForeignKeyConstraint(['source_id'], ['pages.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('source_id', 'target_id', 'kind')
    )
    op.create_index('ix_page_links_target_id', 'page_links', ['target_id'], unique=False)
    op.create_table('page_permissions',
        sa.Column('page_id', sa.String(32), nullable=False),
        sa.Column('principal', sa.String(64), nullable=False),
        sa.Column('role', sa.String(16), nullable=False),
        sa.Column('created_by', sa.String(32), nullable=False),
        sa.Column('created_at', sa.BigInteger(), nullable=False),
        sa.ForeignKeyConstraint(['page_id'], ['pages.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('page_id', 'principal')
    )
    op.create_index('ix_perm_principal', 'page_permissions', ['principal'], unique=False)
    op.create_table('page_texts',
        sa.Column('page_id', sa.String(32), nullable=False),
        sa.Column('text', sa.Text(), nullable=False),
        sa.ForeignKeyConstraint(['page_id'], ['pages.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('page_id')
    )
    op.create_table('page_versions',
        sa.Column('id', sa.String(32), nullable=False),
        sa.Column('page_id', sa.String(32), nullable=False),
        sa.Column('title', sa.Text(), nullable=False),
        sa.Column('icon', sa.String(500), nullable=True),
        sa.Column('props', JSON, nullable=False),
        sa.Column('state', sa.LargeBinary(), nullable=False),
        sa.Column('created_by', sa.String(32), nullable=False),
        sa.Column('created_at', sa.BigInteger(), nullable=False),
        sa.ForeignKeyConstraint(['page_id'], ['pages.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id')
    )
    op.create_index('ix_versions_page', 'page_versions', ['page_id', 'created_at'], unique=False)
    op.create_table('publishes',
        sa.Column('page_id', sa.String(32), nullable=False),
        sa.Column('slug', sa.String(100), nullable=False),
        sa.Column('indexable', sa.Boolean(), nullable=False),
        sa.Column('allow_duplicate', sa.Boolean(), nullable=False),
        sa.Column('created_by', sa.String(32), nullable=False),
        sa.Column('created_at', sa.BigInteger(), nullable=False),
        sa.ForeignKeyConstraint(['page_id'], ['pages.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('page_id'),
        sa.UniqueConstraint('slug')
    )
    op.create_table('reminders',
        sa.Column('id', sa.String(100), nullable=False),
        sa.Column('page_id', sa.String(32), nullable=False),
        sa.Column('user_id', sa.String(32), nullable=False),
        sa.Column('source', sa.String(80), nullable=False),
        sa.Column('remind_at', sa.BigInteger(), nullable=False),
        sa.Column('sent_at', sa.BigInteger(), nullable=True),
        sa.ForeignKeyConstraint(['page_id'], ['pages.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id')
    )
    op.create_index('ix_reminders_page_id', 'reminders', ['page_id'], unique=False)
    op.create_index('ix_reminders_remind_at', 'reminders', ['remind_at'], unique=False)
    op.create_table('subscriptions',
        sa.Column('user_id', sa.String(32), nullable=False),
        sa.Column('page_id', sa.String(32), nullable=False),
        sa.Column('level', sa.String(16), nullable=False),
        sa.ForeignKeyConstraint(['page_id'], ['pages.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('user_id', 'page_id')
    )
    op.create_table('teamspace_members',
        sa.Column('teamspace_id', sa.String(32), nullable=False),
        sa.Column('user_id', sa.String(32), nullable=False),
        sa.Column('role', sa.String(16), nullable=False),
        sa.ForeignKeyConstraint(['teamspace_id'], ['teamspaces.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('teamspace_id', 'user_id')
    )
    op.create_index('ix_teamspace_members_user_id', 'teamspace_members', ['user_id'], unique=False)
    op.create_table('visits',
        sa.Column('user_id', sa.String(32), nullable=False),
        sa.Column('page_id', sa.String(32), nullable=False),
        sa.Column('visited_at', sa.BigInteger(), nullable=False),
        sa.Column('count', sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(['page_id'], ['pages.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('user_id', 'page_id')
    )
    op.create_table('comments',
        sa.Column('id', sa.String(32), nullable=False),
        sa.Column('discussion_id', sa.String(32), nullable=False),
        sa.Column('author_id', sa.String(32), nullable=False),
        sa.Column('body', JSON, nullable=False),
        sa.Column('created_at', sa.BigInteger(), nullable=False),
        sa.Column('edited_at', sa.BigInteger(), nullable=True),
        sa.ForeignKeyConstraint(['discussion_id'], ['discussions.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id')
    )
    op.create_index('ix_comments_discussion_id', 'comments', ['discussion_id'], unique=False)
    op.create_table('doc_updates',
        sa.Column('id', SERIAL, autoincrement=True, nullable=False),
        sa.Column('doc_id', sa.String(32), nullable=False),
        sa.Column('data', sa.LargeBinary(), nullable=False),
        sa.Column('user_id', sa.String(32), nullable=True),
        sa.Column('created_at', sa.BigInteger(), nullable=False),
        sa.ForeignKeyConstraint(['doc_id'], ['docs.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
        sqlite_autoincrement=True
    )
    op.create_index('ix_doc_updates_doc_id', 'doc_updates', ['doc_id'], unique=False)
    op.create_table('reactions',
        sa.Column('comment_id', sa.String(32), nullable=False),
        sa.Column('user_id', sa.String(32), nullable=False),
        sa.Column('emoji', sa.String(32), nullable=False),
        sa.ForeignKeyConstraint(['comment_id'], ['comments.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('comment_id', 'user_id', 'emoji')
    )
    for sql in FTS[op.get_bind().dialect.name]:
        op.execute(sql)


def downgrade() -> None:
    op.execute("DROP TABLE page_fts")
    if op.get_bind().dialect.name == "sqlite":
        op.execute("DROP TABLE page_fts_map")
    op.drop_table('reactions')
    op.drop_index('ix_doc_updates_doc_id', table_name='doc_updates')
    op.drop_table('doc_updates')
    op.drop_index('ix_comments_discussion_id', table_name='comments')
    op.drop_table('comments')
    op.drop_table('visits')
    op.drop_index('ix_teamspace_members_user_id', table_name='teamspace_members')
    op.drop_table('teamspace_members')
    op.drop_table('subscriptions')
    op.drop_index('ix_reminders_remind_at', table_name='reminders')
    op.drop_index('ix_reminders_page_id', table_name='reminders')
    op.drop_table('reminders')
    op.drop_table('publishes')
    op.drop_index('ix_versions_page', table_name='page_versions')
    op.drop_table('page_versions')
    op.drop_table('page_texts')
    op.drop_index('ix_perm_principal', table_name='page_permissions')
    op.drop_table('page_permissions')
    op.drop_index('ix_page_links_target_id', table_name='page_links')
    op.drop_table('page_links')
    op.drop_index('ix_group_members_user_id', table_name='group_members')
    op.drop_table('group_members')
    op.drop_table('favorites')
    op.drop_index('ix_docs_page_id', table_name='docs')
    op.drop_table('docs')
    op.drop_index('ix_discussions_page_id', table_name='discussions')
    op.drop_table('discussions')
    op.drop_index('ix_db_views_host_id', table_name='db_views')
    op.drop_index('ix_db_views_database_id', table_name='db_views')
    op.drop_table('db_views')
    op.drop_table('db_properties')
    op.drop_index('ix_automations_database_id', table_name='automations')
    op.drop_table('automations')
    op.drop_index('ix_activity_page', table_name='activities')
    op.drop_table('activities')
    op.drop_index('ix_teamspaces_workspace_id', table_name='teamspaces')
    op.drop_table('teamspaces')
    op.drop_index('ix_sessions_user_id', table_name='sessions')
    op.drop_table('sessions')
    op.drop_table('password_resets')
    op.drop_index('ix_pages_ws_updated', table_name='pages')
    op.drop_index('ix_pages_ws_kind', table_name='pages')
    op.drop_index('ix_pages_parent', table_name='pages')
    op.drop_index('ix_pages_db', table_name='pages')
    op.drop_table('pages')
    op.drop_index('ix_notif_user', table_name='notifications')
    op.drop_table('notifications')
    op.drop_index('ix_members_user_id', table_name='members')
    op.drop_table('members')
    op.drop_index('ix_invites_workspace_id', table_name='invites')
    op.drop_table('invites')
    op.drop_index('ix_groups_workspace_id', table_name='groups')
    op.drop_table('groups')
    op.drop_index('ix_files_sha256', table_name='files')
    op.drop_table('files')
    op.drop_index('ix_api_tokens_user_id', table_name='api_tokens')
    op.drop_table('api_tokens')
    op.drop_table('workspaces')
    op.drop_table('users')
    op.drop_table('throttles')
    op.drop_table('settings')
    op.drop_index('ix_outbox_created_at', table_name='outbox')
    op.drop_table('outbox')
