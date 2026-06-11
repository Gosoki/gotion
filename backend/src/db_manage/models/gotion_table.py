# -*- coding: utf-8 -*-
"""gotion_tables 模型 - 管理所有用户自定义表的元数据（支持父子层级）"""

from datetime import datetime, timezone
from typing import Dict, Any, List
from ..base_model import BaseModel


class GotionTable(BaseModel):

    @classmethod
    def get_table_name(cls) -> str:
        return 'gotion_tables'

    @classmethod
    def get_fields(cls) -> Dict[str, Dict[str, Any]]:
        return {
            'id':          {'type': 'INTEGER', 'primary_key': True, 'autoincrement': True},
            'name':        {'type': 'TEXT',    'not_null': True},
            'icon':        {'type': 'TEXT',    'default': None},
            'description': {'type': 'TEXT',    'default': None},
            'parent_id':   {'type': 'INTEGER', 'default': None},  # 父表ID，None表示顶级表
            'sort_order':  {'type': 'INTEGER', 'default': 0},
            'created_at':  {'type': 'TEXT',    'default': None},
            'updated_at':  {'type': 'TEXT',    'default': None},
        }

    @classmethod
    def get_indexes(cls):
        return [
            {'name': 'idx_gotion_tables_sort',   'columns': ['sort_order']},
            {'name': 'idx_gotion_tables_parent', 'columns': ['parent_id']},
        ]

    def save(self) -> bool:
        now = datetime.now(timezone.utc).isoformat()
        if not self._data.get('created_at'):
            self._data['created_at'] = now
        self._data['updated_at'] = now
        return super().save()

    @classmethod
    def get_next_sort_order(cls, parent_id=None) -> int:
        db = cls().db
        if parent_id is None:
            result = db.execute_query(
                f"SELECT MAX(sort_order) FROM [{cls.get_table_name()}] WHERE parent_id IS NULL"
            )
        else:
            result = db.execute_query(
                f"SELECT MAX(sort_order) FROM [{cls.get_table_name()}] WHERE parent_id = ?",
                (parent_id,)
            )
        max_order = result[0][0] if result and result[0][0] is not None else -1
        return max_order + 1

    @classmethod
    def find_children(cls, parent_id: int) -> List['GotionTable']:
        """获取指定父表的所有子表"""
        return cls.find_all(
            where='[parent_id] = ?',
            params=(parent_id,),
            order_by='[sort_order] ASC, [id] ASC'
        )

    @classmethod
    def find_top_level(cls) -> List['GotionTable']:
        """获取所有顶级表（无父表）"""
        return cls.find_all(
            where='[parent_id] IS NULL',
            order_by='[sort_order] ASC, [id] ASC'
        )

    @classmethod
    def count_children(cls, parent_id: int) -> int:
        return cls.count('[parent_id] = ?', (parent_id,))
