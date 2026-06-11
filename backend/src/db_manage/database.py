# -*- coding: utf-8 -*-
"""数据库管理核心类"""

import sqlite3
import threading
from contextlib import contextmanager
from typing import List, Dict, Any, Optional

from src.app_paths import backend_root_str


class DatabaseManager:
    """数据库管理器 - 单例模式"""

    _instance = None
    _lock = threading.Lock()
    _tlocal = threading.local()  # 每线程的活动事务连接

    def __new__(cls):
        if cls._instance is None:
            with cls._lock:
                if cls._instance is None:
                    cls._instance = super().__new__(cls)
        return cls._instance

    def __init__(self):
        if not hasattr(self, 'initialized'):
            import os
            self.db_path = os.path.join(backend_root_str(), 'gotion.db')
            self.initialized = True
            self._setup_database()

    def _setup_database(self):
        with self.get_connection() as conn:
            # journal_mode 是持久化设置，写入 db 文件后对所有连接生效
            conn.execute('PRAGMA journal_mode=WAL')
            conn.commit()

    @staticmethod
    def _apply_pragmas(conn):
        # 这些 PRAGMA 只对当前连接生效，必须每个新连接都设置
        conn.execute('PRAGMA synchronous=NORMAL')
        conn.execute('PRAGMA temp_store=MEMORY')
        conn.execute('PRAGMA foreign_keys=ON')

    def _active_transaction_conn(self):
        return getattr(self._tlocal, 'conn', None)

    @contextmanager
    def get_connection(self):
        active = self._active_transaction_conn()
        if active is not None:
            # 处于事务中：复用事务连接，由 transaction() 统一提交/关闭
            yield active
            return
        conn = sqlite3.connect(self.db_path, check_same_thread=False, timeout=30.0)
        self._apply_pragmas(conn)
        try:
            yield conn
        finally:
            conn.close()

    @contextmanager
    def transaction(self):
        """事务上下文：块内所有 execute_* 在同一连接上执行，结束时统一提交，异常时回滚"""
        active = self._active_transaction_conn()
        if active is not None:
            # 嵌套事务：直接加入外层事务
            yield active
            return
        conn = sqlite3.connect(self.db_path, check_same_thread=False, timeout=30.0)
        conn.isolation_level = None  # 手动管理事务
        self._apply_pragmas(conn)
        conn.execute('BEGIN IMMEDIATE')
        self._tlocal.conn = conn
        try:
            yield conn
            conn.execute('COMMIT')
        except BaseException:
            try:
                conn.execute('ROLLBACK')
            except sqlite3.Error:
                pass
            raise
        finally:
            self._tlocal.conn = None
            conn.close()

    def execute_query(self, sql: str, params: tuple = ()) -> List[tuple]:
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(sql, params)
            return cursor.fetchall()

    def execute_update(self, sql: str, params: tuple = ()) -> int:
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(sql, params)
            if self._active_transaction_conn() is None:
                conn.commit()
            return cursor.rowcount

    def execute_insert(self, sql: str, params: tuple = ()) -> Optional[int]:
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(sql, params)
            if self._active_transaction_conn() is None:
                conn.commit()
            return cursor.lastrowid

    def execute_many(self, sql: str, params_list: List[tuple]) -> int:
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.executemany(sql, params_list)
            if self._active_transaction_conn() is None:
                conn.commit()
            return cursor.rowcount

    def table_exists(self, table_name: str) -> bool:
        sql = "SELECT name FROM sqlite_master WHERE type='table' AND name=?"
        result = self.execute_query(sql, (table_name,))
        return len(result) > 0

    def get_table_columns(self, table_name: str) -> List[Dict[str, Any]]:
        if not self.table_exists(table_name):
            return []
        result = self.execute_query(f"PRAGMA table_info([{table_name}])")
        return [
            {'cid': r[0], 'name': r[1], 'type': r[2],
             'notnull': bool(r[3]), 'default_value': r[4], 'pk': bool(r[5])}
            for r in result
        ]

    def create_table(self, table_name: str, columns: List[Dict[str, Any]],
                     indexes: List[Dict[str, Any]] = None) -> bool:
        try:
            column_defs = []
            primary_keys = [f'[{col["name"]}]' for col in columns if col.get('primary_key')]

            for col in columns:
                col_name = f'[{col["name"]}]'
                col_def = f"{col_name} {col['type']}"
                if col.get('primary_key') and len(primary_keys) == 1:
                    col_def += " PRIMARY KEY"
                    if col.get('autoincrement'):
                        col_def += " AUTOINCREMENT"
                if col.get('not_null') and not col.get('primary_key'):
                    col_def += " NOT NULL"
                if col.get('unique') and not col.get('primary_key'):
                    col_def += " UNIQUE"
                if col.get('default') is not None:
                    col_def += f" DEFAULT {col['default']}"
                column_defs.append(col_def)

            if len(primary_keys) > 1:
                column_defs.append(f"PRIMARY KEY ({', '.join(primary_keys)})")

            sql = f"CREATE TABLE IF NOT EXISTS [{table_name}] ({', '.join(column_defs)})"
            self.execute_update(sql)

            if indexes:
                for idx in indexes:
                    idx_name = idx.get('name', f"idx_{table_name}_{idx['columns'][0]}")
                    unique_kw = "UNIQUE " if idx.get('unique') else ""
                    idx_cols = ', '.join([f'[{c}]' for c in idx['columns']])
                    self.execute_update(
                        f"CREATE {unique_kw}INDEX IF NOT EXISTS [{idx_name}] ON [{table_name}] ({idx_cols})"
                    )
            return True
        except Exception as e:
            print(f"创建表 {table_name} 失败: {e}")
            return False

    def add_column(self, table_name: str, column_def: Dict[str, Any]) -> bool:
        try:
            col_sql = f"[{column_def['name']}] {column_def['type']}"
            if column_def.get('not_null'):
                col_sql += " NOT NULL"
            if column_def.get('default') is not None:
                col_sql += f" DEFAULT {column_def['default']}"
            self.execute_update(f"ALTER TABLE [{table_name}] ADD COLUMN {col_sql}")
            return True
        except Exception as e:
            print(f"添加列失败: {e}")
            return False

    def get_all_tables(self) -> List[str]:
        sql = "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name"
        return [r[0] for r in self.execute_query(sql)]

    def drop_table(self, table_name: str) -> bool:
        try:
            self.execute_update(f"DROP TABLE IF EXISTS [{table_name}]")
            return True
        except Exception as e:
            print(f"删除表失败: {e}")
            return False
