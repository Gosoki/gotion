# Gotion

随手记、随便链接的数据表，外加一整套 Notion 式的文档和多人实时协作。自己部署，数据都在自己的机器上。

一个进程、一个 SQLite 文件就能跑；人多了换成 PostgreSQL，加进程、加机器即可，不需要 Redis 或消息队列。

## 开始使用

需要 Python 3.11+ 和 Node.js 22+。

```bash
./start.sh
```

首次运行会自动安装依赖并构建前端，然后打开 <http://localhost:8900>。第一个注册的账号就是管理员。

如果 `backend/gotion.db` 是旧版（纯表格时代）的数据库，第一个账号注册时会把里面的表格全部导入新版。旧文件只读，不会被改动。

## 功能

**自由记录**
- 不用先设计表。最右边永远空着一列，直接写就多出一列，类型按内容猜（数字、金额、日期、网址……）
- 猜错了也不拦人：往数字列里写文字，整列自动变回文本，写下的内容一个字都不会丢
- 正文里随手画的表格、列的清单，一键转成数据库
- 随手记：首页的输入框，或在任何地方按 `⌘⌥N` / `Ctrl+Alt+N`，写一句回车就存进表里。里面的 `#标签`、「明天」「周五」、`@链接` 会自动放进标签、日期、自由链接列
- 从 Excel 或网页粘贴时自动补行补列，认得出表头，一次撤销就能全部退回

**自由链接**
- 任何一格文字里输入 `@` 或 `[[`，就能链接到任何表的任何一条、任何页面；对方不存在就当场新建
- 在标签格里输入 `@` 也行：找到的页面会记到同一行的链接列，没有这一列就自动加上
- 「自由链接」列：一格放多个链接，不限定对方在哪张表
- 每一条的页脚都列出谁链接到了它、写在哪句话里；加一列「反向链接」可以直接在表里看，还能拿来筛选、写公式
- 「汇总」可以沿着自由链接、反向链接、文字里的链接去算，比如把链接到这个项目的所有账单加总，不用先建关联
- 「关系图」把链接画成一张网：看整个工作区，或以某一条、某张表为中心往外看几圈，点着走就能找到隔着几层的关联
- 文字里写过名字、当时没顾上链接的地方，会列在那一条的页脚，点一下就变成链接
- 同一件事记了两遍也不要紧：「查找重复条目」把同名的找出来合成一条，内容并在一起，链接自动改过来，一次撤销就能全部还原
- 对方改名，所有链接跟着变；链接列和文本列来回转换，链接都还在

**写作**
- 标题、待办、折叠、标注、代码、表格、分栏、标签页、同步块、目录、公式、Mermaid 图、按钮、图片/视频/音频/文件、网页书签与嵌入
- `/` 插入，`@` 提及成员/页面/日期，`[[` 链接页面，支持 Markdown 输入与粘贴
- 块可以框选、拖动、批量转换；手机上有专用工具条
- 建议模式：改动先以建议形式留下，逐条采纳或拒绝
- 自定义表情：工作区共用，正文、评论、回应、页面图标里都能用，输入 `:名字` 就出来
- 录音直接放进页面（离开页面也不中断），配了转写服务就自动变成带时间的文字，还能让 AI 总结出要点和待办
- 行内评论、针对某一列内容的讨论（可以单独静音某一条）、历史版本（标出和上一版的差别）、页面验证（到期提醒）、演示模式

**数据库**
- 视图：表格、看板、画廊、列表、日历、时间线、地图、图表、仪表盘、动态、表单
- 属性：文本、数字、单选、多选、状态、日期、人员、文件、复选框、网址、邮箱、电话、地点、自由链接、反向链接、关联、汇总、公式、按钮、自动编号、创建/修改信息
- 嵌套筛选、多级排序、分组与子分组、子条目（表格、列表、时间线、卡片上都能展开，筛选可以只看上级）、条件配色、行模板
- 改动记录：整张表谁在什么时候改了哪一条的什么，改错的逐项改回，删掉的就地恢复
- 表格操作和 Excel 一致：方向键、范围选择、复制粘贴、拖动填充
- 自动化：属性变化、新建条目、定时或收到外部 Webhook 时触发，可再加条件；能改属性（含加减、变量）、批量改条目、建条目、归档、通知、发消息到 Slack / Discord / 飞书等、发 Webhook
- 公开表单，题目可以按前面的回答决定是否出现；可以只让成员填，并记录是谁填的
- 仪表盘：把多张表的数字、图表和清单拼在一页，一个筛选作用到全部组件
- 日历可以订阅到手机、Google、Outlook：日历视图的设置里生成网址，之后自动更新
- 地图：粘贴坐标或 Google 地图网址就能落点，拖动图钉改位置，在图上搜索或点右键直接新建

**协作**
- 实时光标与同步编辑（CRDT，断网也能写，恢复后自动合并）
- 工作区、团队空间、用户组、访客；页面级权限：查看、评论、填内容、编辑、完全
- 条目级权限：按「负责人」等人员属性或创建者给条目授权；可以让大家只看得到与自己相关的条目
- 列权限：单独一列可以设成「其他人只读」或「其他人看不到」；看不到的列由服务端去掉，搜索、导出、公开页面、API、复制出去的副本里都没有
- 点 @ 的人能看到是谁、在哪些组、最近改过什么
- 可以限制只有管理员能导出和打印
- 「所有页面」：按位置、类型、名称、成员筛选和排序，多选后一起移动、归档、删除
- 归档：把不再用的页面和条目从侧边栏、搜索、表格里收起来，链接照常能打开，随时取回
- 操作记录：管理员能查到谁改了成员、权限、发布和令牌，导出或彻底删除了什么；别人私人页面的标题不会显示
- 发布成网页，可设到期时间、是否允许搜索引擎收录、是否允许别人复制

**AI（可选，默认关闭）**
- 接自己的模型：任何兼容 OpenAI 的接口都行，例如本机的 Ollama，不需要付费账号
- `⌘J` / `Ctrl J` 改写选中的文字或续写；就工作区里的内容提问，回答注明出处；按要求逐行填写表格的一列
- 提问只会用到提问的人看得到的页面

**其他**
- 离线可用，可安装为桌面/手机应用
- 存网页：书签按钮一点，把当前网页的正文（或选中的一段）存进指定的表或页面；安卓安装后可以从系统「分享」里存，iPhone 用快捷指令。按钮在「设置 → 偏好」
- 所有操作都能撤销，包括删除页面、移动和数据库改动
- 中文、日文全文搜索；界面有中文、日本語、English
- 导入 Word（标题编号、公式、合并单元格、图片、脚注都保留）、Evernote 笔记本、Markdown、CSV、Excel、HTML、Notion 导出包；导出 Markdown、CSV、HTML，「文件」列里的附件一起打包，导回来仍是附件
- Gotion 数据包：一页、一张表或整个工作区导出成一个 ZIP，在任何一台 Gotion 上导入都能还原视图、公式、双向关联、仪表盘、模板、同步块和附件。人员按邮箱对应，对不上的会列出来；自动化先停用；评论、历史版本、分享设置不带
- 从 Obsidian 搬家：整个库压成 ZIP 导入，`[[双链]]`、别名、`![[附件]]`、高亮都接得上；笔记写了属性的文件夹变成一张表，属性变成列。Notion 导出的关联列也会还原成链接
- 导入 CSV、粘贴表格、脚本接口和 AI 助手写入时，文字里的 `[[标题]]` 都会变成真正的链接，同一批里不分先后
- 登录方式：密码、通行密钥（指纹、面容、安全密钥）、单点登录（OpenID Connect）；两步验证、API 令牌
- 深色、六种主题色、高对比度

按 `?` 查看全部快捷键，按 `⌘K` / `Ctrl K` 打开命令面板。

## 部署

用 systemd 常驻（路径按实际情况改）：

```ini
[Unit]
Description=Gotion
After=network.target

[Service]
WorkingDirectory=/opt/gotion
ExecStart=/opt/gotion/start.sh
Environment=GOTION_HOST=127.0.0.1
Restart=always

[Install]
WantedBy=multi-user.target
```

对外开放时请放在 HTTPS 反向代理后面，并放行 WebSocket：

```nginx
location / {
    proxy_pass http://127.0.0.1:8900;
    proxy_http_version 1.1;
    proxy_set_header Host $http_host;
    proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
    proxy_set_header X-Forwarded-Proto $scheme;
    proxy_set_header Upgrade $http_upgrade;
    proxy_set_header Connection "upgrade";
    proxy_read_timeout 1h;
    client_max_body_size 0;
}
```

`Host` 必须原样传递，后端靠它拦截跨站的 WebSocket 连接，也靠它核对通行密钥。

代理和 Gotion 不在同一台机器（或在不同容器）时，另外设置 `FORWARDED_ALLOW_IPS=代理的 IP`，否则后端不认 `X-Forwarded-Proto`，会把 https 当成 http，单点登录的回调地址就对不上。

通行密钥和录音是浏览器的限制：只有通过 https 或 localhost 打开才能用，通行密钥还要求用域名，不能用 IP。

### 单点登录

支持任何 OpenID Connect 服务（Authentik、Keycloak、Google、Entra ID 等）：

1. 在身份服务里登记一个 Web 应用，回调地址填 `https://你的网址/api/auth/oidc/callback`。
2. 在「设置 → 管理 → 单点登录」填身份服务地址（issuer）、客户端 ID 和密钥，登录页就会出现按钮。

第一次来的人会自动建账号。邮箱已经有账号的，要先用密码登录，再到「设置 → 我的账号」绑定，不会自动合并：注册时不验证邮箱，自动合并等于让抢先注册的人接管别人的账号。停用账号或收回权限要在 Gotion 里做，在身份服务里删掉的人，已登录的设备仍有效到会话过期。

### 环境变量

只有改了必须重启的项放在这里。注册开关、上传上限、回收站天数等规则在「设置 → 管理」里改，立即生效。

| 变量 | 默认值 | 说明 |
| --- | --- | --- |
| `GOTION_PORT` | `8900` | 端口 |
| `GOTION_HOST` | `0.0.0.0` | 监听地址 |
| `GOTION_DATA_DIR` | `backend/data` | 数据库与上传文件的目录 |
| `GOTION_BACKUP_DIR` | `数据目录/backups` | 自动备份的位置（SQLite） |
| `GOTION_DATABASE_URL` | 数据目录里的 SQLite | 例：`postgresql://user:pass@host/gotion` |
| `GOTION_WORKERS` | `1` | 工作进程数，只对 PostgreSQL 有效，建议设为 CPU 核数 |
| `GOTION_WEB_DIST` | `webside/dist` | 前端构建产物 |
| `GOTION_LEGACY_DB` | `backend/gotion.db` | 旧版数据库 |

### 对外请求

服务端和浏览器只在下面几种情况访问外网，都可以在「设置 → 管理」里关掉或换成自己的服务：

| 什么时候 | 访问哪里 | 对应设置 |
| --- | --- | --- |
| 打开地图视图 | OpenStreetMap 的底图，由浏览器直接加载 | 地图底图地址 |
| 搜索地名、在地图上新建 | Nominatim，由服务端转发，每秒最多一次 | 地名搜索服务，留空即关闭 |
| 粘贴网址生成书签 | 那个网址本身 | 抓取网页标题和封面 |
| 自动化发 Webhook 或聊天消息 | 自动化里填写的地址 | 允许自动化发送 Webhook |
| 单点登录 | 填写的身份服务 | 身份服务地址，留空即关闭 |
| 把录音转成文字 | 填写的转写服务 | 转写服务地址，留空即关闭 |

OpenStreetMap 和 Nominatim 的公共服务只适合少量使用，人多时请自建或换成付费服务。

AI 只在管理面板填了「模型服务地址」和「模型名称」之后才会工作，页面内容只发到这个地址。以 Ollama 为例：`ollama pull qwen3:8b`，地址填 `http://localhost:11434/v1`，点「试连并选择」。Gotion 跑在 Docker 里时，`localhost` 指的是容器自己，要写宿主机的地址。

语音转文字同样要自己提供服务，接口是 OpenAI 的 `/audio/transcriptions`，例如在本机跑 [Speaches](https://github.com/speaches-ai/speaches)，地址填 `http://localhost:8000/v1`。没配置时仍然可以录音，只是不会变成文字。

### 扩容

设置 `GOTION_DATABASE_URL` 后，用 `GOTION_WORKERS` 开多个工作进程，或在多台机器上各起一份，前面放负载均衡，不需要会话保持。实时消息通过 PostgreSQL 的 `LISTEN/NOTIFY` 在进程间传递，定时任务由数据库保证只执行一次。

- 每个进程最多用 50 条数据库连接，另有 3 条常驻，PostgreSQL 的 `max_connections` 要留够。
- 数据库重启或断线时不用管应用：改动留在各人的浏览器里，恢复后自动补交并重新同步。实测停机 75 秒，两个人写的内容都没有丢。
- 多台机器需要共享 `GOTION_DATA_DIR`（NFS 等），因为上传的文件存在那里。

实测（一台 10 核 M 系列 Mac，应用、数据库、压测程序都在同一台上，日常软件也开着；库里有 100 万用户、1340 万个页面）：

| 场景 | 结果 |
| --- | --- |
| 6 个进程，只有打开页面 | 约 1160 次/秒，中位 34 毫秒 |
| 6 个进程，混合请求（含整表加载、搜索），并发 24 | 约 570 次/秒，打开页面中位 17 毫秒，保存中位 32 毫秒 |
| 15000 条在线长连接，每秒 400 次写入，每次推送给 20 人 | 12 万次推送全部送达，中位 19 毫秒，95% 在 75 毫秒内 |
| 单张表 10 万行（浏览器） | 2.3 秒全部加载，排序约 0.1 秒，滚动 60 帧 |

瓶颈在应用进程的 CPU，数据库还很空闲，所以加进程、加机器就能继续往上走。压测工具在 `backend/tests/load/`。

### 备份

用 SQLite 时，Gotion 每天自动备份一次数据库，存在 `GOTION_DATA_DIR/backups`，默认保留 7 天；每次升级表结构之前也会先存一份。天数和「立即备份」都在「设置 → 管理 → 备份」里，备份失败也会显示在那里。

默认位置和数据在同一块硬盘上，硬盘坏了会一起丢。建议把环境变量 `GOTION_BACKUP_DIR` 指到另一块硬盘或 NAS，这时附件也会一起复制过去（只补新增的）。

恢复时先停掉 Gotion，再执行：

```bash
cd backend && .venv/bin/python main.py restore            # 列出现有的备份
cd backend && .venv/bin/python main.py restore 备份文件    # 换成这一份
```

恢复前的数据会先另存一份，反悔还能换回来。彻底删除的附件会保留到提到它的备份都过期，所以换回旧备份时图片还在。

用 PostgreSQL 时没有自动备份，请定期执行 `pg_dump`，并另外备份 `GOTION_DATA_DIR`。

### 忘记密码

管理员可以在「设置 → 管理」里给任何人生成重设链接。管理员自己也进不去时，在服务器上执行：

```bash
cd backend && .venv/bin/python main.py reset 你的邮箱
```

重设链接会同时关闭两步验证，并删掉这个账号的通行密钥。

## 接给 AI 助手

Gotion 自带 MCP 服务，Claude Code、Cursor 等支持 MCP 的助手可以直接查、写你的页面和数据表，Gotion 这边不需要配置任何模型。在「设置 → API」生成令牌，然后执行：

```bash
claude mcp add --transport http gotion http://localhost:8900/mcp --header "Authorization: Bearer <令牌>"
```

助手能搜索、按条件查表、分组汇总、顺着链接找、建页面和条目、改属性、写正文、建表加列。它的权限和令牌的主人一样，看不到隐藏的列；只读令牌只给查询类工具。它改过的内容和人改的一样留有改动记录和历史版本，删除只是移到回收站。

只在内网能访问的 Gotion，要用装在自己电脑上的助手来连；claude.ai 网页版是从外网连过来的，连不到。

## API

在「设置 → API」生成令牌，接口文档在 `/api/docs`。

```bash
curl http://localhost:8900/api/v1/databases/<id>/query \
  -H "Authorization: Bearer <令牌>" -H "Content-Type: application/json" -d '{"limit": 50}'
```

## 开发

```bash
./start.sh dev        # 后端 8900 + Vite 热更新 9700
```

```bash
cd backend
.venv/bin/python -m pip install -r requirements-dev.txt
.venv/bin/python -m pytest                      # SQLite
GOTION_TEST_PG=1 .venv/bin/python -m pytest     # 内嵌 PostgreSQL，同一套用例

cd webside
npm test              # 单元测试
npm run build         # 类型检查 + 构建
npm run e2e           # 端到端测试，需要先 build，并执行 npx playwright install chromium
E2E_BROWSER=webkit npm run e2e   # 换成 Safari 内核；firefox 同理，先 npx playwright install webkit firefox
npm run e2e:pg        # 同一套用例，换成 PostgreSQL 加 4 个工作进程
```

压测要准备一个空的 PostgreSQL 库，用法写在 `backend/tests/load/` 各文件开头：先跑 `seed.py` 造数，再用 `http.mjs` 压接口、`ws.mjs` 压长连接。

```
backend/
  main.py             入口，提供 API、WebSocket 和前端静态文件
  app/ops.py          所有写操作：一次请求里的多个操作要么全成功，要么全不生效
  app/perms.py        权限计算
  app/realtime.py     实时网关
  app/ydoc.py         正文（Yjs 文档）的读写与转换
  app/routers/        各接口
  migrations/         数据库迁移，启动时自动执行
webside/src/
  editor/             编辑器
  database/           数据库视图与公式
  store/              本地数据、离线队列、撤销、实时连接
  locales/            译文，键就是中文原文
```

页面、数据库、数据库里的每一行都是同一种记录（`pages` 表），所以任何一行都能打开成完整页面，也能嵌套子页面。
