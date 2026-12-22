/** 内置模板库。每个模板是一组可以直接提交的操作，用完和手工建的页面没有区别。 */
import type { Op, Prop, View } from '@/types'
import { addDays, ymd } from './dates'
import { t } from './i18n'
import { newId, posBetween, shortId } from './ids'

export interface Built { ops: Op[]; id: string }
export interface Template { id: string; icon: string; name: string; desc: string; group: string; tint: string; build: (place: Record<string, unknown>) => Built }

type P = Omit<Partial<Prop>, 'config'> & { config?: Record<string, any> }
const opts = (l: [string, string, ('todo' | 'doing' | 'done')?][]) => l.map(([name, color, group]) => ({ id: shortId(), name, color, ...(group ? { group } : {}) }))
const status = () => opts([[t('未开始'), 'gray', 'todo'], [t('进行中'), 'blue', 'doing'], [t('已完成'), 'green', 'done']])
const day = (n: number) => ({ start: ymd(addDays(new Date(), n)) })
const span = (a: number, b: number) => ({ start: ymd(addDays(new Date(), a)), end: ymd(addDays(new Date(), b)) })

/** 数据库 + 示例数据。rows: [标题, 图标, { 属性下标: 值 }, 正文] */
function database(place: Record<string, unknown>, o: { title: string; icon: string; cover?: string; props: P[]; views: (ids: string[]) => { name: string; type: View['type']; config?: Record<string, any> }[]; rows?: [string, string, Record<number, any>, string?][]; settings?: Record<string, unknown>; id?: string }): Built & { props: string[] } {
  const id = o.id ?? newId(), ids = o.props.map((p) => p.id ?? (p.type === 'title' ? 'title' : shortId()))
  let a: string | null = null, b: string | null = null, c: string | null = null
  const ops: Op[] = [{
    op: 'page.create', kind: 'database', ...place, id, title: o.title, icon: o.icon, cover: o.cover, settings: o.settings,
    properties: o.props.map((p, i) => ({ config: {}, ...p, id: ids[i], position: (a = posBetween(a, null)) })), views: o.views(ids).map((v) => ({ id: newId(), config: {}, ...v, position: (b = posBetween(b, null)) })),
  }]
  for (const [title, icon, vals, markdown] of o.rows ?? []) ops.push({ op: 'page.create', id: newId(), db_id: id, title, icon: icon || undefined, position: (c = posBetween(c, null)), props: Object.fromEntries(Object.entries(vals).map(([k, v]) => [ids[+k], v])), ...(markdown ? { markdown } : {}) })
  return { ops, id, props: ids }
}
const page = (place: Record<string, unknown>, title: string, icon: string, markdown: string, cover?: string): Built => { const id = newId(); return { id, ops: [{ op: 'page.create', kind: 'page', ...place, id, title, icon, cover, markdown }] } }
const md = (...l: string[]) => l.join('\n\n')
const todo = (...l: string[]) => l.map((x) => `- [ ] ${x}`).join('\n')
const list = (...l: string[]) => l.map((x) => `- ${x}`).join('\n')

export const TEMPLATES = (): Template[] => [
  {
    id: 'tasks', icon: '✅', name: t('任务清单'), desc: t('看板、日历和「今天要做」，个人或小团队都合适。'), group: t('工作'), tint: 'green', build: (pl) => {
      const st = status(), pr = opts([[t('高'), 'red'], [t('中'), 'yellow'], [t('低'), 'gray']])
      return database(pl, {
        title: t('任务清单'), icon: '✅', props: [{ type: 'title', name: t('任务') }, { type: 'status', name: t('状态'), config: { options: st } }, { type: 'select', name: t('优先级'), config: { options: pr } }, { type: 'date', name: t('截止') }, { type: 'person', name: t('负责人') }],
        views: (p) => [
          { name: t('全部'), type: 'table' }, { name: t('看板'), type: 'board', config: { group: { prop: p[1] }, shown: [p[2], p[3], p[4]], color_columns: true } },
          { name: t('今天要做'), type: 'list', config: { filter: { and: [{ id: shortId(), prop: p[3], op: 'on_or_before', value: 'today' }, { id: shortId(), prop: p[1], op: 'is_not', value: [st[2]!.id] }] }, sorts: [{ prop: p[2], dir: 'asc' }], shown: [p[1], p[2], p[3]] } },
          { name: t('日历'), type: 'calendar', config: { date: p[3], shown: [p[1]] } },
        ],
        rows: [[t('拖动卡片到「进行中」试试'), '', { 1: st[0]!.id, 2: pr[1]!.id, 3: day(0) }], [t('整理这周的会议结论'), '', { 1: st[1]!.id, 2: pr[0]!.id, 3: day(0) }], [t('订下周的高铁票'), '', { 1: st[0]!.id, 2: pr[2]!.id, 3: day(4) }], [t('把旧文档导入进来'), '', { 1: st[2]!.id, 3: day(-2) }]],
      })
    },
  },
  {
    id: 'project', icon: '🧭', name: t('项目管理'), desc: t('项目与任务两张表互相关联，进度自动汇总，带时间线。'), group: t('工作'), tint: 'blue', build: (pl) => {
      const root = newId(), st = status(), ps = opts([[t('规划中'), 'gray', 'todo'], [t('进行中'), 'blue', 'doing'], [t('已上线'), 'green', 'done']]), rel = shortId(), mirror = shortId(), proj = newId(), task = newId(), pst = shortId()
      const projects = database({ parent_id: root }, {
        id: proj, title: t('项目'), icon: '🗂️', props: [{ type: 'title', name: t('项目名称') }, { type: 'status', name: t('阶段'), config: { options: ps } }, { type: 'date', name: t('周期') }, { type: 'person', name: t('负责人') }],
        views: (p) => [{ name: t('全部项目'), type: 'table' }, { name: t('时间线'), type: 'timeline', config: { date: p[2], zoom: 'month' } }, { name: t('按阶段'), type: 'board', config: { group: { prop: p[1] }, shown: [p[2], p[3]] } }], rows: [[t('官网改版'), '🌐', { 1: ps[1]!.id, 2: span(-12, 20) }], [t('移动端 2.0'), '📱', { 1: ps[0]!.id, 2: span(14, 70) }]],
      })
      const tasks = database({ parent_id: root }, {
        id: task, title: t('任务'), icon: '✅', props: [{ type: 'title', name: t('任务') }, { id: pst, type: 'status', name: t('状态'), config: { options: st } }, { type: 'person', name: t('负责人') }, { type: 'date', name: t('日期') }],
        views: (p) => [{ name: t('看板'), type: 'board', config: { group: { prop: p[1] }, shown: [rel, p[2], p[3]] } }, { name: t('按项目'), type: 'table', config: { group: { prop: rel } } }, { name: t('时间线'), type: 'timeline', config: { date: p[3], zoom: 'week' } }],
      })
      const siteRow = projects.ops[1]!.id!, appRow = projects.ops[2]!.id!
      let c: string | null = null
      const rows: Op[] = ([[t('整理现有页面清单'), 2, span(-12, -8), siteRow], [t('首页视觉稿'), 1, span(-3, 4), siteRow], [t('文案校对'), 0, span(5, 9), siteRow], [t('用户访谈'), 0, span(14, 21), appRow]] as [string, number, any, string][]).map(([title, s, d, r]) => ({ op: 'page.create', id: newId(), db_id: task, title, position: (c = posBetween(c, null)), props: { [tasks.props[1]!]: st[s]!.id, [tasks.props[3]!]: d, [rel]: [r] } }))
      return {
        id: root, ops: [
          { op: 'page.create', kind: 'page', ...pl, id: root, title: t('项目管理'), icon: '🧭', markdown: md(t('> [!NOTE] 每个任务都关联到一个项目，项目表里的「进度」会自动按任务完成情况计算。'), `## ${t('怎么用')}`, list(t('在「项目」里新建项目，写清目标和周期'), t('在「任务」里新建任务，选上所属项目'), t('打开某个项目，就能看到它的全部任务')), `![[${proj}]]`, `![[${task}]]`) },
          ...projects.ops, ...tasks.ops,
          { op: 'prop.create', database_id: task, id: rel, name: t('项目'), type: 'relation', config: { database_id: proj, mirror_id: mirror, limit: 1 } },
          { op: 'prop.create', database_id: proj, id: mirror, name: t('任务'), type: 'relation', config: { database_id: task, mirror_id: rel } },
          { op: 'prop.create', database_id: proj, id: shortId(), name: t('进度'), type: 'rollup', config: { relation_prop: mirror, target_prop: pst, fn: 'percent_done', show: 'bar' } },
          ...rows,
        ],
      }
    },
  },
  {
    id: 'meeting', icon: '📝', name: t('会议记录'), desc: t('议程、结论和待办分开写，会后一眼看清谁做什么。'), group: t('工作'), tint: 'yellow', build: (pl) => page(pl, t('会议记录'), '📝', md(t('**时间**：　**参加**：'), `## ${t('议程')}`, list(t('上次待办的进展'), t('今天要定的事'), t('其他')), `## ${t('讨论')}`, '', `## ${t('结论')}`, t('> [!IMPORTANT] 把定下来的事写在这里，一句话一条。'), `## ${t('待办')}`, todo(t('谁 · 做什么 · 什么时候完成'), ''))),
  },
  {
    id: 'prd', icon: '📐', name: t('需求文档'), desc: t('背景、目标、方案、验收标准，适合评审和留档。'), group: t('工作'), tint: 'purple', build: (pl) => page(pl, t('需求文档'), '📐', md(t('> [!NOTE] 一句话说明：给谁、解决什么问题。'), `## ${t('背景')}`, t('现在的情况是什么，为什么现在要做。'), `## ${t('目标')}`, list(t('要达到的结果，最好能衡量'), t('明确不做什么')), `## ${t('方案')}`, `### ${t('主流程')}`, '1. ' + t('第一步') + '\n2. ' + t('第二步'), `### ${t('边界情况')}`, '', `## ${t('验收标准')}`, todo(t('可以逐条打勾的检查项'), ''), `## ${t('排期')}`, `| ${t('阶段')} | ${t('负责人')} | ${t('时间')} |\n| --- | --- | --- |\n| ${t('设计')} |  |  |\n| ${t('开发')} |  |  |\n| ${t('测试')} |  |  |`, `## ${t('未决问题')}`, todo(''))),
  },
  {
    id: 'wiki', icon: '📚', name: t('团队知识库'), desc: t('新人指南、流程规范和常见问题的起点。'), group: t('工作'), tint: 'brown', build: (pl) => {
      const root = newId(), kids: [string, string, string][] = [
        [t('新人指南'), '👋', md(`## ${t('第一天')}`, todo(t('开通账号'), t('认识团队成员'), t('读完「怎么协作」')), `## ${t('第一周')}`, todo(t('独立完成一个小任务'), t('和负责人聊一次')))],
        [t('怎么协作'), '🤝', md(`## ${t('沟通')}`, list(t('决定写进文档，聊天只用来提醒'), t('需要别人看的内容用 @ 提到他')), `## ${t('会议')}`, list(t('没有议程就不开会'), t('会后当天写完结论')))],
        [t('常见问题'), '💬', md(`### ${t('怎么申请权限？')}`, t('在页面右上角点「分享」，或直接问页面的创建者。'), `### ${t('删错了怎么办？')}`, t('按撤销，或者去回收站恢复。'))],
      ]
      let c: string | null = null
      return { id: root, ops: [{ op: 'page.create', kind: 'page', ...pl, id: root, title: t('团队知识库'), icon: '📚', cover: 'g:sand', markdown: md(t('把反复被问到的事写在这里。点下面的页面开始补充：')) }, ...kids.map(([title, icon, markdown]) => ({ op: 'page.create', kind: 'page', id: newId(), parent_id: root, title, icon, markdown, position: (c = posBetween(c, null)) }))] }
    },
  },
  {
    id: 'okr', icon: '🎯', name: t('目标与关键结果'), desc: t('按季度记录目标，用进度条看完成度。'), group: t('工作'), tint: 'red', build: (pl) => {
      const q = opts([['Q1', 'blue'], ['Q2', 'green'], ['Q3', 'orange'], ['Q4', 'purple']]), cur = shortId(), tar = shortId()
      return database(pl, {
        title: t('目标与关键结果'), icon: '🎯', props: [{ type: 'title', name: t('关键结果') }, { type: 'text', name: t('目标') }, { type: 'select', name: t('季度'), config: { options: q } }, { id: cur, type: 'number', name: t('当前') }, { id: tar, type: 'number', name: t('目标值') }, { type: 'formula', name: t('完成度'), config: { expression: `if(prop("${tar}") > 0, prop("${cur}") / prop("${tar}"), 0)`, format: 'percent', show: 'bar' } }, { type: 'person', name: t('负责人') }],
        views: (p) => [{ name: t('按目标'), type: 'table', config: { group: { prop: p[1] } } }, { name: t('按季度'), type: 'board', config: { group: { prop: p[2] }, shown: [p[1], p[5]] } }],
        rows: [[t('每周活跃用户达到 1000'), '', { 1: t('让更多人每天用起来'), 2: q[0]!.id, 3: 420, 4: 1000 }], [t('新用户次周留存 40%'), '', { 1: t('让更多人每天用起来'), 2: q[0]!.id, 3: 31, 4: 40 }], [t('首页加载时间减半'), '', { 1: t('又快又稳'), 2: q[1]!.id, 3: 1, 4: 2 }]],
      })
    },
  },
  {
    id: 'crm', icon: '🤝', name: t('客户跟进'), desc: t('销售漏斗看板，金额自动合计。'), group: t('工作'), tint: 'orange', build: (pl) => {
      const st = opts([[t('线索'), 'gray', 'todo'], [t('沟通中'), 'blue', 'doing'], [t('报价'), 'yellow', 'doing'], [t('成交'), 'green', 'done'], [t('暂缓'), 'red', 'done']])
      return database(pl, {
        title: t('客户跟进'), icon: '🤝', props: [{ type: 'title', name: t('客户') }, { type: 'status', name: t('阶段'), config: { options: st } }, { type: 'number', name: t('金额'), config: { format: 'CNY' } }, { type: 'text', name: t('联系人') }, { type: 'email', name: t('邮箱') }, { type: 'date', name: t('下次跟进') }],
        views: (p) => [{ name: t('漏斗'), type: 'board', config: { group: { prop: p[1] }, shown: [p[2], p[3], p[5]], calc: { [p[2]!]: 'sum' }, color_columns: true } }, { name: t('全部客户'), type: 'table', config: { calc: { [p[2]!]: 'sum' } } }, { name: t('金额分布'), type: 'chart', config: { chart: { type: 'bar', x: p[1], y: p[2], fn: 'sum' } } }],
        rows: [[t('青木设计'), '', { 1: st[1]!.id, 2: 28000, 3: t('青木'), 5: day(2) }], [t('山海咖啡'), '', { 1: st[2]!.id, 2: 12500, 3: t('林小满'), 5: day(1) }], [t('北岸出版社'), '', { 1: st[3]!.id, 2: 46000 }], [t('纸飞机工作室'), '', { 1: st[0]!.id, 2: 8000, 5: day(6) }]],
      })
    },
  },
  {
    id: 'feedback', icon: '📮', name: t('反馈收集'), desc: t('公开表单收集，回答自动进表，方便分类处理。'), group: t('工作'), tint: 'pink', build: (pl) => {
      const k = opts([[t('建议'), 'blue'], [t('问题'), 'red'], [t('其他'), 'gray']]), st = status()
      return database(pl, {
        title: t('反馈收集'), icon: '📮', props: [{ type: 'title', name: t('一句话说明') }, { type: 'select', name: t('类型'), config: { options: k } }, { type: 'text', name: t('详细描述') }, { type: 'email', name: t('联系邮箱') }, { type: 'status', name: t('处理状态'), config: { options: st } }, { type: 'created_time', name: t('提交时间') }],
        views: (p) => [{ name: t('表单'), type: 'form', config: { title: t('告诉我们你的想法'), description: t('每一条我们都会看。'), questions: [{ id: p[0], required: true }, { id: p[1] }, { id: p[2], long: true }, { id: p[3] }] } }, { name: t('全部反馈'), type: 'table', config: { sorts: [{ prop: p[5], dir: 'desc' }] } }, { name: t('处理进度'), type: 'board', config: { group: { prop: p[4] }, shown: [p[1], p[5]] } }],
      })
    },
  },
  {
    id: 'week', icon: '🗓️', name: t('每周计划'), desc: t('这周最重要的三件事，加上每天的清单。'), group: t('个人'), tint: 'blue', build: (pl) => page(pl, t('每周计划'), '🗓️', md(`## ${t('这周最重要的三件事')}`, todo('', '', ''), ...[t('周一'), t('周二'), t('周三'), t('周四'), t('周五')].flatMap((d) => [`### ${d}`, todo('')]), `## ${t('周末')}`, todo(''), `## ${t('回顾')}`, list(t('做得好的'), t('下周想改的')))),
  },
  {
    id: 'journal', icon: '🌿', name: t('日记'), desc: t('按天写，可以用日历翻看，也能像信息流一样连着读。'), group: t('个人'), tint: 'green', build: (pl) => {
      const m = opts([['😊', 'yellow'], ['😌', 'green'], ['😐', 'gray'], ['😔', 'blue'], ['😤', 'red']])
      return database(pl, {
        title: t('日记'), icon: '🌿', cover: 'g:moss', props: [{ type: 'title', name: t('标题') }, { type: 'date', name: t('日期') }, { type: 'select', name: t('心情'), config: { options: m } }], settings: { open_in: 'center' },
        views: (p) => [{ name: t('日历'), type: 'calendar', config: { date: p[1], shown: [p[2]] } }, { name: t('连着读'), type: 'feed', config: { sorts: [{ prop: p[1], dir: 'desc' }], shown: [p[1], p[2]] } }, { name: t('全部'), type: 'table', config: { sorts: [{ prop: p[1], dir: 'desc' }] } }, { name: t('心情统计'), type: 'chart', config: { chart: { type: 'donut', x: p[2], y: 'count' } } }],
        rows: [[t('第一篇'), '🌱', { 1: day(0), 2: m[1]!.id }, md(t('今天发生了什么？'), list(t('一件高兴的事'), t('一件想记住的事')))]],
      })
    },
  },
  {
    id: 'reading', icon: '📖', name: t('阅读清单'), desc: t('书、文章、电影都能放，封面墙很好看。'), group: t('个人'), tint: 'brown', build: (pl) => {
      const st = opts([[t('想看'), 'gray', 'todo'], [t('在看'), 'blue', 'doing'], [t('看完'), 'green', 'done']]), k = opts([[t('书'), 'brown'], [t('文章'), 'blue'], [t('电影'), 'purple'], [t('播客'), 'orange']]), r = opts([['★★★★★', 'yellow'], ['★★★★', 'yellow'], ['★★★', 'gray'], ['★★', 'gray']])
      return database(pl, {
        title: t('阅读清单'), icon: '📖', props: [{ type: 'title', name: t('名称') }, { type: 'status', name: t('状态'), config: { options: st } }, { type: 'select', name: t('类型'), config: { options: k } }, { type: 'select', name: t('评分'), config: { options: r } }, { type: 'text', name: t('作者') }, { type: 'url', name: t('链接') }],
        views: (p) => [{ name: t('封面墙'), type: 'gallery', config: { card_cover: 'cover', shown: [p[1], p[2], p[3]] } }, { name: t('按状态'), type: 'board', config: { group: { prop: p[1] }, shown: [p[2], p[4]] } }, { name: t('全部'), type: 'table' }],
        rows: [[t('夜晚的潜水艇'), '📘', { 1: st[1]!.id, 2: k[0]!.id, 4: t('陈春成') }], [t('小森林 夏秋篇'), '🎬', { 1: st[2]!.id, 2: k[2]!.id, 3: r[0]!.id }], [t('如何阅读一本书'), '📗', { 1: st[0]!.id, 2: k[0]!.id }]],
      })
    },
  },
  {
    id: 'money', icon: '💰', name: t('记账'), desc: t('记支出，按类别和月份自动出图。'), group: t('个人'), tint: 'yellow', build: (pl) => {
      const k = opts([[t('餐饮'), 'orange'], [t('交通'), 'blue'], [t('购物'), 'pink'], [t('居住'), 'brown'], [t('娱乐'), 'purple'], [t('其他'), 'gray']])
      return database(pl, {
        title: t('记账'), icon: '💰', props: [{ type: 'title', name: t('项目¦记账') }, { type: 'number', name: t('金额'), config: { format: 'CNY' } }, { type: 'select', name: t('类别'), config: { options: k } }, { type: 'date', name: t('日期') }],
        views: (p) => [{ name: t('明细'), type: 'table', config: { sorts: [{ prop: p[3], dir: 'desc' }], group: { prop: p[3], by: 'month', sort: 'desc' }, calc: { [p[1]!]: 'sum' } } }, { name: t('按类别'), type: 'chart', config: { chart: { type: 'donut', x: p[2], y: p[1], fn: 'sum' } } }, { name: t('每月趋势'), type: 'chart', config: { chart: { type: 'bar', x: p[3], by: 'month', y: p[1], fn: 'sum' } } }],
        rows: [[t('咖啡'), '☕️', { 1: 28, 2: k[0]!.id, 3: day(0) }], [t('地铁充值'), '🚇', { 1: 100, 2: k[1]!.id, 3: day(-1) }], [t('房租'), '🏠', { 1: 3200, 2: k[3]!.id, 3: day(-6) }], [t('电影票'), '🎬', { 1: 45, 2: k[4]!.id, 3: day(-34) }]],
      })
    },
  },
  {
    id: 'habit', icon: '🪴', name: t('习惯打卡'), desc: t('每天勾一勾，自动算出当天完成度。'), group: t('个人'), tint: 'teal', build: (pl) => {
      const a = shortId(), b = shortId(), c = shortId(), d = shortId()
      return database(pl, {
        title: t('习惯打卡'), icon: '🪴', props: [{ type: 'title', name: t('日期') }, { type: 'date', name: t('哪天') }, { id: a, type: 'checkbox', name: t('早起') }, { id: b, type: 'checkbox', name: t('运动') }, { id: c, type: 'checkbox', name: t('阅读') }, { id: d, type: 'checkbox', name: t('喝水') }, { type: 'formula', name: t('完成度'), config: { expression: `(toNumber(prop("${a}")) + toNumber(prop("${b}")) + toNumber(prop("${c}")) + toNumber(prop("${d}"))) / 4`, format: 'percent', show: 'ring' } }],
        views: (p) => [{ name: t('打卡表'), type: 'table', config: { sorts: [{ prop: p[1], dir: 'desc' }], calc: { [a]: 'percent_checked', [b]: 'percent_checked', [c]: 'percent_checked', [d]: 'percent_checked' } } }, { name: t('日历'), type: 'calendar', config: { date: p[1], shown: [p[6]] } }],
        rows: [0, -1, -2, -3].map((n, i) => [ymd(addDays(new Date(), n)), '', { 1: day(n), 2: i !== 2, 3: i % 2 === 1, 4: i > 0, 5: i !== 3 }] as [string, string, Record<number, any>]),
      })
    },
  },
  {
    id: 'trip', icon: '🧳', name: t('旅行计划'), desc: t('想去的地方标在地图上，行程和行李清单放在一页。'), group: t('个人'), tint: 'pink', build: (pl) => {
      const root = newId(), st = opts([[t('想去'), 'gray', 'todo'], [t('已预订'), 'blue', 'doing'], [t('去过'), 'green', 'done']]), k = opts([[t('景点'), 'green'], [t('餐饮'), 'orange'], [t('住宿'), 'purple'], [t('交通'), 'blue']])
      const spots = database({ parent_id: root }, {
        title: t('想去的地方'), icon: '📍', props: [{ type: 'title', name: t('名称') }, { type: 'place', name: t('地点') }, { type: 'select', name: t('类型'), config: { options: k } }, { type: 'status', name: t('状态'), config: { options: st } }, { type: 'date', name: t('日期') }],
        views: (p) => [{ name: t('地图'), type: 'map', config: { place: p[1], shown: [p[2], p[3], p[4]] } }, { name: t('按天'), type: 'table', config: { group: { prop: p[4], by: 'day' } } }, { name: t('全部'), type: 'table' }],
        rows: [
          [t('看大佛'), '🗿', { 1: { name: '高徳院', lat: 35.316774, lng: 139.535727 }, 2: k[0]!.id, 3: st[0]!.id, 4: day(30) }], [t('江之岛看日落'), '🌅', { 1: { name: '江の島', lat: 35.299722, lng: 139.480278 }, 2: k[0]!.id, 3: st[0]!.id, 4: day(30) }],
          [t('鹤冈八幡宫'), '⛩️', { 1: { name: '鶴岡八幡宮', lat: 35.326086, lng: 139.556389 }, 2: k[0]!.id, 3: st[0]!.id, 4: day(31) }], [t('订海边的旅馆'), '🛏️', { 2: k[2]!.id, 3: st[1]!.id, 4: day(30) }],
        ],
      })
      return { id: root, ops: [{ op: 'page.create', kind: 'page', ...pl, id: root, title: t('旅行计划'), icon: '🧳', cover: 'g:lake', markdown: md(`| | |\n| --- | --- |\n| ${t('目的地')} |  |\n| ${t('日期')} |  |\n| ${t('同行')} |  |\n| ${t('预算')} |  |`, t('在地图上搜索或点右键就能添加地点。'), `![[${spots.id}]]`, `## ${t('行李清单')}`, todo(t('证件'), t('充电器'), t('常用药'), t('换洗衣物')), `## ${t('预订')}`, list(t('机票'), t('酒店'))) }, ...spots.ops] }
    },
  },
]
