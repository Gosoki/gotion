from alembic import context

from app import models  # noqa: F401  注册全部表
from app.db import Base, engine

with engine.connect() as conn:
    context.configure(connection=conn, target_metadata=Base.metadata, render_as_batch=engine.dialect.name == "sqlite", compare_type=True,
                      include_object=lambda obj, name, type_, *_: not (type_ == "table" and name.startswith("page_fts")))
    with context.begin_transaction():
        context.run_migrations()
    conn.commit()
