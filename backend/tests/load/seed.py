"""压测造数：灌进一个空的 PostgreSQL 库。默认 100 万个人用户 + 2000 个 20 人团队（每队 200 页 + 一张 5000 行的表），约 1340 万页，占盘 15~30GB（含日志），要跑十几分钟。

用法（在 backend 目录）：GOTION_DATABASE_URL=postgresql://… python tests/load/seed.py [用户数 团队数 每表行数]
只能对着专门的空库跑：会临时停用外键检查，并写入无法登录的假账号。会话令牌是 tok1 … tok<团队数*20>。
id 用 md5，故意打乱顺序，比真实的时间有序 id 更考验索引。
"""
import sys
import time

sys.path.insert(0, ".")
import psycopg  # noqa: E402

from app import config, fts, migrate  # noqa: E402
from app.util import search_tokens  # noqa: E402

if config.IS_SQLITE:
    sys.exit("请先把 GOTION_DATABASE_URL 指向一个空的 PostgreSQL 库")
migrate.upgrade()
U, TEAMS, ROWS = [int(a) for a in sys.argv[1:4]] or (1_000_000, 2000, 5000)
MEM, PG_, T = 20, 200, 1_780_000_000_000
c = psycopg.connect(config.DATABASE_URL.replace("postgresql+psycopg://", "postgresql://"), autocommit=True)
c.execute("SET synchronous_commit=off")
if c.execute("SELECT 1 FROM users LIMIT 1").fetchone():
    sys.exit("这个库里已经有数据了，换一个空库")


def run(name, sql, *a):
    t = time.time()
    n = c.execute(sql, a or None).rowcount
    print(f"{name}: {n:,} 条 {time.time() - t:.1f}s", flush=True)


idx = {r[0]: r[1] for r in c.execute("SELECT indexname, indexdef FROM pg_indexes WHERE schemaname='public' AND indexname LIKE 'ix_%'")}
for i in idx:
    c.execute(f'DROP INDEX "{i}"')
c.execute("SET session_replication_role=replica")
run('users', f"INSERT INTO users(id,email,name,password_hash,settings,is_admin,created_at) SELECT md5('u'||g), 'u'||g||'@load.test', '用户'||g, 'x', '{{}}', false, {T} FROM generate_series(1,{U}) g")
run('ws personal', f"INSERT INTO workspaces(id,name,settings,created_by,created_at) SELECT md5('w'||g), '个人'||g, '{{}}', md5('u'||g), {T} FROM generate_series(1,{U}) g")
run('members', f"INSERT INTO members(workspace_id,user_id,role,created_at) SELECT md5('w'||g), md5('u'||g), 'owner', {T} FROM generate_series(1,{U}) g")
cols = "id,workspace_id,parent_id,db_id,kind,title,props,settings,position,teamspace_id,owner_id,inherit,is_template,num,created_by,created_at,updated_by,updated_at"
pos = lambda e: f"'V'||lpad({e}::text,6,'0')||'V'"
run('pages personal', f"INSERT INTO pages({cols}) SELECT md5('p'||g||'-'||k), md5('w'||g), NULL, NULL, 'page', '笔记'||k, '{{}}', '{{}}', {pos('k')}, NULL, md5('u'||g), true, false, NULL, md5('u'||g), {T}+k, md5('u'||g), {T}+k FROM generate_series(1,{U}) g, generate_series(1,3) k")
run('teams', f"INSERT INTO workspaces(id,name,settings,created_by,created_at) SELECT md5('t'||g), '团队'||g, '{{}}', md5('u'||(g*{MEM})), {T} FROM generate_series(1,{TEAMS}) g")
run('team members', f"INSERT INTO members(workspace_id,user_id,role,created_at) SELECT md5('t'||g), md5('u'||((g-1)*{MEM}+k)), CASE WHEN k=1 THEN 'owner' ELSE 'member' END, {T} FROM generate_series(1,{TEAMS}) g, generate_series(1,{MEM}) k")
run('teamspaces', f"INSERT INTO teamspaces(id,workspace_id,name,access,default_role,auto_join,position,created_by,created_at) SELECT md5('s'||g), md5('t'||g), '公共', 'open', 'full', true, 'V', md5('u'||g), {T} FROM generate_series(1,{TEAMS}) g")
run('teamspace members', f"INSERT INTO teamspace_members(teamspace_id,user_id,role) SELECT md5('s'||g), md5('u'||((g-1)*{MEM}+k)), 'member' FROM generate_series(1,{TEAMS}) g, generate_series(1,{MEM}) k")
run('team pages', f"INSERT INTO pages({cols}) SELECT md5('tp'||g||'-'||k), md5('t'||g), CASE WHEN k<=20 THEN NULL ELSE md5('tp'||g||'-'||(k/10)) END, NULL, 'page', '文档'||k, '{{}}', '{{}}', {pos('k')}, CASE WHEN k<=20 THEN md5('s'||g) END, NULL, true, false, NULL, md5('u'||(g*{MEM})), {T}+k, md5('u'||(g*{MEM})), {T}+k FROM generate_series(1,{TEAMS}) g, generate_series(1,{PG_}) k")
run('team db', f"INSERT INTO pages({cols}) SELECT md5('d'||g), md5('t'||g), NULL, NULL, 'database', '客户表', '{{}}', '{{}}', 'W', md5('s'||g), NULL, true, false, {ROWS+1}, md5('u'||(g*{MEM})), {T}, md5('u'||(g*{MEM})), {T} FROM generate_series(1,{TEAMS}) g")
for i, (pid, name, typ, cfg) in enumerate([('title','名称','title','{}'), ('st','状态','status','{"options":[{"id":"a","name":"未开始","group":"todo"},{"id":"b","name":"进行中","group":"doing"},{"id":"c","name":"已完成","group":"done"}]}'), ('amt','金额','number','{}'), ('due','日期','date','{}'), ('memo','备注','text','{}'), ('rel','链接','page_ref','{}')]):
    run('prop '+pid, "INSERT INTO db_properties(database_id,id,name,type,config,position) SELECT md5('d'||g), %s, %s, %s, %s::jsonb, %s FROM generate_series(1,%s) g", pid, name, typ, cfg, f'V{i}V', TEAMS)
run('views', f"INSERT INTO db_views(id,database_id,name,type,config,position,created_by) SELECT md5('v'||g), md5('d'||g), '表格', 'table', '{{}}', 'V', md5('u'||g) FROM generate_series(1,{TEAMS}) g")
run('rows', f"""INSERT INTO pages({cols}) SELECT md5('r'||g||'-'||k), md5('t'||g), md5('d'||g), md5('d'||g), 'page', '客户 '||k, jsonb_build_object('st', (ARRAY['a','b','c'])[1+k%3], 'amt', (k*37)%10000, 'due', jsonb_build_object('start','2026-'||lpad((1+k%12)::text,2,'0')||'-'||lpad((1+k%28)::text,2,'0')), 'memo', '跟进记录 '||k||'，下周再联系', 'rel', jsonb_build_array(md5('r'||g||'-'||(1+k%50)))), '{{}}', {pos('k')}, NULL, NULL, true, false, k, md5('u'||(g*{MEM})), {T}+k, md5('u'||(g*{MEM})), {T}+k FROM generate_series(1,{TEAMS}) g, generate_series(1,{ROWS}) k""")
run('links', f"INSERT INTO page_links(source_id,target_id,kind) SELECT md5('r'||g||'-'||k), md5('r'||g||'-'||(1+k%50)), 'prop' FROM generate_series(1,{TEAMS}) g, generate_series(1,{ROWS}) k")
run('texts', f"INSERT INTO page_texts(page_id,text) SELECT md5('tp'||g||'-'||k), '会议纪要：讨论了第 '||k||' 项需求，负责人跟进。' FROM generate_series(1,{TEAMS}) g, generate_series(1,{PG_}) k")
N = TEAMS * MEM
run('sessions', f"INSERT INTO sessions(id,user_id,created_at,last_seen_at,expires_at) SELECT encode(sha256(('tok'||g)::bytea),'hex'), md5('u'||g), {T}, {int(time.time()*1000)}, {int(time.time()*1000)+86400000*30} FROM generate_series(1,{N}) g")
# 搜索索引：与 app/fts.py 同样的格式。# 处换成各工作区的短码，@ 处换成编号
def template(title: str, body: str) -> str:
    words = [(w, "A") for w in search_tokens(title).split()] + [(w, "C") for w in search_tokens(body).split()]
    return " ".join(f"'#{w}':{i}{a}" for i, (w, a) in enumerate(words, 2)) + " '#@':1A"


for name, key, title, body, count in (("页面", "tp", "文档", "会议纪要：讨论了第项需求，负责人跟进。", PG_), ("行", "r", "客户", "跟进记录，下周再联系", ROWS)):
    run("搜索索引 " + name, f"INSERT INTO page_fts(page_id,tsv) SELECT md5('{key}'||g||'-'||k), replace(replace(%s, '#', right(md5('t'||g), 8)), '@', k::text)::tsvector FROM generate_series(1,{TEAMS}) g, generate_series(1,{count}) k", template(title, body))
c.execute("INSERT INTO settings(key,value) VALUES('_index',%s::jsonb)", (str(fts.VERSION),))
for n, d in idx.items():
    run("index " + n, d)
print([r for r in c.execute("SELECT relname, pg_size_pretty(pg_total_relation_size(oid)) FROM pg_class WHERE relkind='r' AND relnamespace='public'::regnamespace ORDER BY pg_total_relation_size(oid) DESC LIMIT 6")])
run('analyze', "VACUUM ANALYZE")
