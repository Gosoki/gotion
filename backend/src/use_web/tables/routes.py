# -*- coding: utf-8 -*-
"""全部 REST 端点"""

import json
import re
from typing import Optional

from fastapi import APIRouter, HTTPException, Query, UploadFile, File, Form

from src.db_manage.database import DatabaseManager
from src.db_manage.models.gotion_table import GotionTable
from src.db_manage.models.gotion_column import GotionColumn
from src.db_manage.models.gotion_row import GotionRow
from .schemas import (
    TableCreate, TableUpdate, TableReorderRequest,
    ColumnCreate, ColumnUpdate, ColumnReorderRequest,
    RowCreate, RowUpdate,
)

router = APIRouter()


def _slug(text: str) -> str:
    """将文字转为安全的 key（保留字母/数字/中文/日文，去除空格）"""
    return re.sub(r'[^\w\u3000-\u9fff\u4e00-\u9fff\u3040-\u30ff]', '_', text).strip('_') or 'col'


def _col_to_dict(col: GotionColumn) -> dict:
    d = col.to_dict()
    d['is_title'] = bool(d.get('is_title'))
    if d.get('config'):
        try:
            d['config'] = json.loads(d['config'])
        except Exception:
            d['config'] = {}
    else:
        d['config'] = {}
    return d


def _table_to_dict_with_children(t: GotionTable) -> dict:
    """将表转换为字典，包含子表列表"""
    d = t.to_dict()
    children = GotionTable.find_children(t.id)
    d['children'] = [_table_basic(c) for c in children]
    return d


def _table_basic(t: GotionTable) -> dict:
    """基础表信息"""
    return {
        'id': t.id,
        'name': t.name,
        'icon': t.icon,
        'description': t.description,
        'parent_id': t.parent_id,
        'sort_order': t.sort_order,
        'created_at': t.created_at,
        'updated_at': t.updated_at,
    }


def _assert_no_cycle(table_id: int, new_parent_id: int):
    """沿祖先链向上检查，禁止把表移到自己或自己的后代下面（防止成环导致递归删除死循环、表从侧栏消失）"""
    current = new_parent_id
    seen = set()
    while current is not None:
        if current == table_id or current in seen:
            raise HTTPException(400, '不能将表移动到自己或其子表之下')
        seen.add(current)
        parent = GotionTable.find_by_id(id=current)
        current = parent.parent_id if parent else None


# ═══════════════════════════════════════════════════════════
#   TABLES
# ═══════════════════════════════════════════════════════════

@router.get('/tables')
def list_tables():
    """获取所有顶级表（含子表列表）"""
    top_tables = GotionTable.find_top_level()
    return [_table_to_dict_with_children(t) for t in top_tables]


@router.post('/tables', status_code=201)
def create_table(body: TableCreate):
    # 验证父表存在（如果指定了）
    if body.parent_id is not None:
        parent = GotionTable.find_by_id(id=body.parent_id)
        if not parent:
            raise HTTPException(404, '父表不存在')

    with DatabaseManager().transaction():
        t = GotionTable(
            name=body.name,
            icon=body.icon,
            description=body.description,
            parent_id=body.parent_id,
            sort_order=GotionTable.get_next_sort_order(body.parent_id),
        )
        if not t.save():
            raise HTTPException(500, '创建表失败')

        # 自动创建第一个"名称"列
        col = GotionColumn(
            table_id=t.id,
            name='名称',
            key='name',
            type='text',
            sort_order=0,
            width=240,
        )
        if not col.save():
            raise HTTPException(500, '创建默认列失败')
    return _table_to_dict_with_children(t)


@router.get('/tables/{table_id}')
def get_table(table_id: int):
    t = GotionTable.find_by_id(id=table_id)
    if not t:
        raise HTTPException(404, '表不存在')
    d = _table_to_dict_with_children(t)
    d['columns'] = [_col_to_dict(c) for c in GotionColumn.find_by_table(table_id)]
    return d


@router.put('/tables/{table_id}')
def update_table(table_id: int, body: TableUpdate):
    t = GotionTable.find_by_id(id=table_id)
    if not t:
        raise HTTPException(404, '表不存在')
    fields = body.model_fields_set  # 区分"未提供"与"显式传 null"
    if 'name' in fields and body.name is not None:
        t._data['name'] = body.name
    if 'icon' in fields:
        t._data['icon'] = body.icon or None
    if 'description' in fields:
        t._data['description'] = body.description or None
    if 'parent_id' in fields and body.parent_id != t._data.get('parent_id'):
        if body.parent_id is not None:
            if not GotionTable.find_by_id(id=body.parent_id):
                raise HTTPException(404, '父表不存在')
            _assert_no_cycle(table_id, body.parent_id)
        # parent_id 为 None 表示移回顶级
        t._data['parent_id'] = body.parent_id
        t._data['sort_order'] = GotionTable.get_next_sort_order(body.parent_id)
    if not t.save():
        raise HTTPException(500, '更新失败')
    return _table_to_dict_with_children(t)


@router.delete('/tables/{table_id}', status_code=204)
def delete_table(table_id: int):
    t = GotionTable.find_by_id(id=table_id)
    if not t:
        raise HTTPException(404, '表不存在')
    # 整棵子树在一个事务里删除，失败全部回滚
    with DatabaseManager().transaction():
        _delete_table_recursive(table_id, set())


def _delete_table_recursive(table_id: int, visited: set):
    """递归删除表及其所有子表；visited 防御历史数据中已存在的环"""
    if table_id in visited:
        return
    visited.add(table_id)
    for child in GotionTable.find_children(table_id):
        _delete_table_recursive(child.id, visited)
    # 删除当前表的列和行
    GotionColumn.delete_all('[table_id] = ?', (table_id,))
    GotionRow.delete_all('[table_id] = ?', (table_id,))
    t = GotionTable.find_by_id(id=table_id)
    if t and not t.delete():
        raise HTTPException(500, f'删除表 {table_id} 失败')


@router.patch('/tables/reorder')
def reorder_tables(body: TableReorderRequest):
    with DatabaseManager().transaction():
        for item in body.items:
            t = GotionTable.find_by_id(id=item.id)
            if t and t._data.get('sort_order') != item.sort_order:
                t._data['sort_order'] = item.sort_order
                if not t.save():
                    raise HTTPException(500, '排序保存失败')
    return {'ok': True}


# ═══════════════════════════════════════════════════════════
#   COLUMNS
# ═══════════════════════════════════════════════════════════

@router.get('/tables/{table_id}/columns')
def list_columns(table_id: int):
    return [_col_to_dict(c) for c in GotionColumn.find_by_table(table_id)]


@router.post('/tables/{table_id}/columns', status_code=201)
def create_column(table_id: int, body: ColumnCreate):
    if not GotionTable.find_by_id(id=table_id):
        raise HTTPException(404, '表不存在')

    key = _slug(body.name)
    existing_keys = {c.key for c in GotionColumn.find_by_table(table_id)}
    base_key, i = key, 1
    while key in existing_keys:
        key = f'{base_key}_{i}'
        i += 1

    config_str = json.dumps(body.config, ensure_ascii=False) if body.config else None
    col = GotionColumn(
        table_id=table_id,
        name=body.name,
        key=key,
        type=body.type,
        config=config_str,
        sort_order=GotionColumn.get_next_sort_order(table_id),
        width=body.width,
    )
    if not col.save():
        raise HTTPException(500, '创建列失败')
    return _col_to_dict(col)


@router.put('/tables/{table_id}/columns/{col_id}')
def update_column(table_id: int, col_id: int, body: ColumnUpdate):
    col = GotionColumn.find_by_id(id=col_id)
    if not col or col.table_id != table_id:
        raise HTTPException(404, '列不存在')

    if body.name is not None:
        col._data['name'] = body.name
    if body.type is not None:
        col._data['type'] = body.type
    if body.config is not None:
        col._data['config'] = json.dumps(body.config, ensure_ascii=False)

    if body.width is not None:
        col._data['width'] = body.width
    if body.sort_order is not None:
        col._data['sort_order'] = body.sort_order

    if not col.save():
        raise HTTPException(500, '更新列失败')
    return _col_to_dict(col)


@router.delete('/tables/{table_id}/columns/{col_id}', status_code=204)
def delete_column(table_id: int, col_id: int):
    col = GotionColumn.find_by_id(id=col_id)
    if not col or col.table_id != table_id:
        raise HTTPException(404, '列不存在')
    if not col.delete():
        raise HTTPException(500, '删除列失败')


@router.patch('/tables/{table_id}/columns/reorder')
def reorder_columns(table_id: int, body: ColumnReorderRequest):
    with DatabaseManager().transaction():
        for item in body.items:
            col = GotionColumn.find_by_id(id=item.id)
            if col and col.table_id == table_id and col._data.get('sort_order') != item.sort_order:
                col._data['sort_order'] = item.sort_order
                if not col.save():
                    raise HTTPException(500, '排序保存失败')
    return {'ok': True}


# ═══════════════════════════════════════════════════════════
#   ROWS
# ═══════════════════════════════════════════════════════════

@router.get('/tables/{table_id}/rows')
def list_rows(
    table_id: int,
    filter_col: Optional[str] = Query(None),
    filter_val: Optional[str] = Query(None),
):
    if filter_col and filter_val is not None:
        rows = GotionRow.find_by_table_filtered(table_id, filter_col, filter_val)
    else:
        rows = GotionRow.find_by_table(table_id)
    return [r.to_dict() for r in rows]


@router.post('/tables/{table_id}/rows', status_code=201)
def create_row(table_id: int, body: RowCreate):
    if not GotionTable.find_by_id(id=table_id):
        raise HTTPException(404, '表不存在')
    row = GotionRow(
        table_id=table_id,
        data=body.data,
        sort_order=GotionRow.get_next_sort_order(table_id),
    )
    if not row.save():
        raise HTTPException(500, '创建行失败')
    return row.to_dict()


@router.put('/tables/{table_id}/rows/{row_id}')
def update_row(table_id: int, row_id: int, body: RowUpdate):
    row = GotionRow.find_by_id(id=row_id)
    if not row or row.table_id != table_id:
        raise HTTPException(404, '行不存在')
    row._data['data'] = body.data
    if not row.save():
        raise HTTPException(500, '更新行失败')
    return row.to_dict()


@router.delete('/tables/{table_id}/rows/{row_id}', status_code=204)
def delete_row(table_id: int, row_id: int):
    row = GotionRow.find_by_id(id=row_id)
    if not row or row.table_id != table_id:
        raise HTTPException(404, '行不存在')
    if not row.delete():
        raise HTTPException(500, '删除行失败')


@router.post('/tables/{table_id}/import')
async def import_from_file(table_id: int, file: UploadFile = File(...), has_header: bool = Form(True)):
    """从 CSV 或 Excel 导入数据到指定表"""
    import csv
    import io
    from typing import List, Dict, Any
    
    table = GotionTable.find_by_id(id=table_id)
    if not table:
        raise HTTPException(404, '表不存在')
    
    if not file:
        raise HTTPException(400, '没有提供文件')
    
    # 读取文件内容
    file_content = await file.read()
    filename = file.filename or ''
    
    # 判断文件类型
    is_excel = filename.lower().endswith(('.xlsx', '.xls'))
    
    headers: List[str] = []
    rows_data: List[List[Any]] = []
    
    try:
        if is_excel:
            # Excel 文件解析
            try:
                from openpyxl import load_workbook
            except ImportError:
                raise HTTPException(500, '服务端缺少 openpyxl 依赖，无法解析 Excel，请先 pip install openpyxl')
            wb = load_workbook(filename=io.BytesIO(file_content), read_only=True, data_only=True)
            ws = wb.active

            all_rows = list(ws.iter_rows(values_only=True))
            if not all_rows:
                raise HTTPException(400, '文件为空')

            if has_header:
                headers = [str(c) if c is not None else f'列{i+1}' for i, c in enumerate(all_rows[0])]
                rows_data = [list(row) for row in all_rows[1:]]
            else:
                # 自动生成列名
                first_row = all_rows[0]
                headers = [f'列{i+1}' for i in range(len(first_row))]
                rows_data = [list(row) for row in all_rows]
            wb.close()
        else:
            # CSV 文件解析（优先 UTF-8/BOM，兼容 Excel 导出的 GBK 编码）
            try:
                text = file_content.decode('utf-8-sig')
            except UnicodeDecodeError:
                text = file_content.decode('gb18030')
            reader = csv.reader(io.StringIO(text))
            all_rows = list(reader)

            if not all_rows:
                raise HTTPException(400, '文件为空')

            if has_header:
                headers = [str(c).strip() or f'列{i+1}' for i, c in enumerate(all_rows[0])]
                rows_data = all_rows[1:]
            else:
                headers = [f'列{i+1}' for i in range(len(all_rows[0]))]
                rows_data = all_rows
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(400, f'文件解析失败: {str(e)}')

    # 列匹配：表头 slug 与现有列 key 相同 → 复用该列；否则建新列。
    # 同一文件里的重复表头依次加后缀，避免互相覆盖。
    existing_keys = {c.key for c in GotionColumn.find_by_table(table_id)}
    col_map = {}        # 列索引 -> key
    used_keys = set()   # 本次导入已占用的 key
    new_columns = []    # 待创建的 (表头名, key)

    for i, header in enumerate(headers):
        key = _slug(header)
        if key in existing_keys and key not in used_keys:
            col_map[i] = key
            used_keys.add(key)
            continue
        base_key, counter = key, 1
        while key in existing_keys or key in used_keys:
            key = f'{base_key}_{counter}'
            counter += 1
        col_map[i] = key
        used_keys.add(key)
        new_columns.append((header, key))

    # 新列 + 全部行在一个事务中写入，失败整体回滚，不留半截导入
    new_cols_created = 0
    rows_imported = 0
    with DatabaseManager().transaction():
        next_col_sort = GotionColumn.get_next_sort_order(table_id)
        for header, key in new_columns:
            new_col = GotionColumn(
                table_id=table_id,
                name=header,
                key=key,
                type='text',
                config='{}',
                width=200,
                sort_order=next_col_sort,
            )
            if not new_col.save():
                raise HTTPException(500, f'创建列「{header}」失败')
            next_col_sort += 1
            new_cols_created += 1

        next_row_sort = GotionRow.get_next_sort_order(table_id)
        for row_values in rows_data:
            if not any(cell is not None and str(cell).strip() != '' for cell in row_values):
                continue  # 跳过空行

            data = {}
            for i, value in enumerate(row_values):
                if i in col_map:
                    data[col_map[i]] = '' if value is None else str(value).strip()

            row = GotionRow(table_id=table_id, data=data, sort_order=next_row_sort)
            if not row.save():
                raise HTTPException(500, f'导入第 {rows_imported + 1} 行失败')
            next_row_sort += 1
            rows_imported += 1

    return {
        'message': f'成功导入 {rows_imported} 行数据',
        'rows_imported': rows_imported,
        'new_columns_created': new_cols_created,
    }
