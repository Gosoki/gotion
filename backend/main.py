# -*- coding: utf-8 -*-
"""GameCharTable 后端入口"""

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from src.API import router as api_router
from src.db_manage.database import DatabaseManager
from src.db_manage.models.gotion_table import GotionTable
from src.db_manage.models.gotion_column import GotionColumn
from src.db_manage.models.gotion_row import GotionRow


@asynccontextmanager
async def lifespan(app: FastAPI):
    GotionTable.ensure_table_exists()
    GotionColumn.ensure_table_exists()
    GotionRow.ensure_table_exists()
    print('[GameCharTable] 数据库就绪')
    yield


app = FastAPI(title='GameCharTable', version='1.0.0', lifespan=lifespan)

# 本应用不使用 cookie 凭证；'*' 与 allow_credentials=True 组合无效，浏览器会拒绝
app.add_middleware(
    CORSMiddleware,
    allow_origins=['*'],
    allow_credentials=False,
    allow_methods=['*'],
    allow_headers=['*'],
)

# 注册 API 路由
app.include_router(api_router, prefix='/api')


@app.get('/api/health')
def health():
    return {'status': 'ok'}

# ── 示例数据初始化 ────────────────────────────────────────────

@app.get('/api/init-demo')
def init_demo():
    """初始化演示数据：游戏列表（父表）+ 两个角色子表"""
    import json

    # 若已存在则跳过
    existing = GotionTable.find_all()
    if existing:
        return {'ok': False, 'msg': '已存在数据，跳过初始化'}

    with DatabaseManager().transaction():
        return _create_demo_data(json)


def _create_demo_data(json):
    # ── 创建「原神」角色表（子表）─────────────
    t_genshin = GotionTable(name='原神 角色表', icon='🌟', parent_id=None, sort_order=0)
    t_genshin.save()
    GotionColumn(table_id=t_genshin.id, name='日语名', key='ja_name',
                 type='text', sort_order=0, width=200).save()
    GotionColumn(table_id=t_genshin.id, name='中文名', key='zh_name',
                 type='text', sort_order=1, width=200).save()
    GotionColumn(table_id=t_genshin.id, name='标签', key='tags',
                 type='tags', sort_order=2, width=180,
                 config=json.dumps({'options': [
                     {'label': '主角', 'color': '#409eff'},
                     {'label': '五星', 'color': '#e6a23c'},
                     {'label': '四星', 'color': '#909399'},
                 ]}, ensure_ascii=False)).save()
    for row_data in [
        {'ja_name': 'トラベラー', 'zh_name': '旅行者', 'tags': ['主角', '五星']},
        {'ja_name': 'パイモン',   'zh_name': '派蒙',   'tags': []},
        {'ja_name': 'ディルック', 'zh_name': '迪卢克', 'tags': ['五星']},
        {'ja_name': '胡桃',       'zh_name': '胡桃',   'tags': ['五星']},
    ]:
        GotionRow(table_id=t_genshin.id, data=json.dumps(row_data, ensure_ascii=False),
                  sort_order=GotionRow.get_next_sort_order(t_genshin.id)).save()

    # ── 创建「崩坏：星穹铁道」角色表（子表）─────────────
    t_sr = GotionTable(name='崩坏：星穹铁道 角色表', icon='🚄', parent_id=None, sort_order=1)
    t_sr.save()
    GotionColumn(table_id=t_sr.id, name='日语名', key='ja_name',
                 type='text', sort_order=0, width=200).save()
    GotionColumn(table_id=t_sr.id, name='中文名', key='zh_name',
                 type='text', sort_order=1, width=200).save()
    GotionColumn(table_id=t_sr.id, name='稀有度', key='rarity',
                 type='select', sort_order=2, width=120,
                 config=json.dumps({'options': [
                     {'label': '五星', 'color': '#e6a23c'},
                     {'label': '四星', 'color': '#909399'},
                 ]}, ensure_ascii=False)).save()
    for row_data in [
        {'ja_name': '三月なのか', 'zh_name': '三月七',   'rarity': '四星'},
        {'ja_name': 'ダン・ヘン', 'zh_name': '丹恒',     'rarity': '四星'},
        {'ja_name': 'ブローニャ', 'zh_name': '布洛妮娅', 'rarity': '五星'},
    ]:
        GotionRow(table_id=t_sr.id, data=json.dumps(row_data, ensure_ascii=False),
                  sort_order=GotionRow.get_next_sort_order(t_sr.id)).save()

    # ── 创建「游戏列表」主表（父表，包含上面两张子表）─────────────
    t_main = GotionTable(name='游戏列表', icon='🎮', parent_id=None, sort_order=0)
    t_main.save()

    # 将原神和崩坏表设为游戏列表的子表
    t_genshin._data['parent_id'] = t_main.id
    t_genshin._data['sort_order'] = 0
    t_genshin.save()

    t_sr._data['parent_id'] = t_main.id
    t_sr._data['sort_order'] = 1
    t_sr.save()

    # 为主表添加列
    GotionColumn(table_id=t_main.id, name='游戏名称', key='game_name',
                 type='text', sort_order=0, width=220).save()
    GotionColumn(table_id=t_main.id, name='平台', key='platform',
                 type='select', sort_order=1, width=140,
                 config=json.dumps({'options': [
                     {'label': 'PC',      'color': '#409eff'},
                     {'label': '手游',    'color': '#67c23a'},
                     {'label': 'PS5',     'color': '#0070cc'},
                 ]}, ensure_ascii=False)).save()
    GotionColumn(table_id=t_main.id, name='角色表', key='char_table',
                 type='table_ref', sort_order=2, width=180).save()

    # 为主表添加行（table_ref 指向子表）
    for row_data in [
        {'game_name': '原神',           'platform': '手游', 'char_table': t_genshin.id},
        {'game_name': '崩坏：星穹铁道', 'platform': '手游', 'char_table': t_sr.id},
    ]:
        GotionRow(table_id=t_main.id, data=json.dumps(row_data, ensure_ascii=False),
                  sort_order=GotionRow.get_next_sort_order(t_main.id)).save()

    return {'ok': True, 'msg': '示例数据初始化完成',
            'tables': [t_main.id, t_genshin.id, t_sr.id]}


if __name__ == '__main__':
    from src.server import run
    run(app)
