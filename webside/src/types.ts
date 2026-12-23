export type Role = 'view' | 'comment' | 'content' | 'edit' | 'full'
export type WsRole = 'owner' | 'admin' | 'member' | 'guest'

export interface PageSettings {
  font?: 'serif' | 'mono'
  small?: boolean
  full_width?: boolean
  locked?: boolean
  toc?: boolean
  cover_pos?: number
  /** 页面验证：由服务端盖章 */
  verified?: { by: string; at: number; until?: number }
  /** 数据库：行的打开方式、默认模板、子项关系 */
  open_in?: 'side' | 'center' | 'full'
  default_template?: string
  subitems?: { parent: string; child: string }
  /** 数据库：把别的表的条目合并进来看。map 是手动指定的对应（本表列 id → 那张表的列 id） */
  sources?: { db: string; map?: Record<string, string> }[]
  /** 合并了别的表时，新条目默认放进哪张表；不填就是这张表 */
  new_in?: string
  /** 视图标签只显示图标或只显示文字；默认都显示 */
  tabs?: 'icon' | 'text'
  /** 数据库：条目规则。by 是某个人员属性的 id 或 created_by；restrict 时不能改结构的人只看得到命中的条目 */
  row_access?: { restrict: boolean; rules: { by: string; role: Role }[] }
  [k: string]: unknown
}

export interface Page {
  id: string
  workspace_id: string
  parent_id: string | null
  db_id?: string
  /** 合并进来的条目：原本住在哪张表。只在本地翻译时加上，见 store/sources */
  from?: string
  kind: 'page' | 'database'
  title: string
  icon?: string
  cover?: string
  props?: Record<string, any>
  settings?: PageSettings
  position: string
  teamspace_id?: string
  owner_id?: string
  inherit?: false
  is_template?: boolean
  num?: number
  created_by: string
  created_at: number
  updated_by: string
  updated_at: number
  trashed_at?: number
  trashed_by?: string
  archived_at?: number
  rev?: number
}

export type PropType =
  | 'title' | 'text' | 'number' | 'select' | 'multi_select' | 'status' | 'date' | 'person' | 'files' | 'checkbox' | 'url' | 'email' | 'phone' | 'place'
  | 'relation' | 'rollup' | 'formula' | 'page_ref' | 'backlinks' | 'unique_id' | 'button' | 'created_time' | 'created_by' | 'updated_time' | 'updated_by'

export interface Option { id: string; name: string; color?: string; group?: 'todo' | 'doing' | 'done' }

export interface Prop {
  id: string
  database_id: string
  name: string
  type: PropType
  config: Record<string, any>
  position: string
  description?: string
  deleted_at?: number
}

export type ViewType = 'table' | 'board' | 'list' | 'gallery' | 'calendar' | 'timeline' | 'chart' | 'form' | 'feed' | 'map' | 'dashboard'

export interface FilterRule { id?: string; prop: string; op: string; value?: any }
export interface FilterGroup { id?: string; and?: FilterNode[]; or?: FilterNode[] }
export type FilterNode = FilterRule | FilterGroup
export interface SortRule { prop: string; dir: 'asc' | 'desc' }

export interface Widget { id: string; db: string; w: number; h: number }

export interface ViewConfig {
  filter?: FilterGroup
  sorts?: SortRule[]
  group?: { prop: string; hidden?: string[]; collapsed?: string[]; hide_empty?: boolean; order?: string[]; sort?: 'asc' | 'desc'; by?: string }
  subgroup?: { prop: string }
  widths?: Record<string, number>
  order?: string[]
  hidden?: string[]
  shown?: string[]
  calc?: Record<string, string>
  wrap?: boolean
  /** 个别列与整个视图的换行设置不同时记在这里 */
  wraps?: Record<string, boolean>
  /** 子项怎么显示：默认按层级；parents 只用筛选挑上级、子项全部带出；flat 不分层级 */
  sub_show?: 'parents' | 'flat'
  /** 连同已归档的条目一起显示 */
  archived?: boolean
  freeze?: number
  row_height?: 'short' | 'medium' | 'tall'
  card_size?: 'small' | 'medium' | 'large'
  card_cover?: string
  cover_fit?: 'cover' | 'contain'
  color_columns?: boolean
  /** 条件配色：on 是 'row' 或某个属性的 id */
  colors?: { id: string; filter: FilterGroup; color: string; on: string }[]
  date?: string
  /** 日历只显示周一到周五 */
  hide_weekends?: boolean
  date_end?: string
  place?: string
  zoom?: 'day' | 'week' | 'month' | 'quarter' | 'year'
  week_start?: 0 | 1
  /** 时间线：存放前置条目的关联列；拖动后依赖它的条目怎么跟着挪（默认 overlap） */
  depends_on?: string
  dep_shift?: 'overlap' | 'gap' | 'off'
  /** 跟着挪的条目避开周末 */
  dep_workdays?: boolean
  chart?: Record<string, any>
  /** 仪表盘：每个组件是某个数据库的一组视图（host_id = 组件 id） */
  widgets?: Widget[]
  /** 仪表盘的共同筛选：对所有含有同名同类属性的组件生效 */
  globals?: (FilterRule & { db: string })[]
  open_in?: 'side' | 'center' | 'full'
  public?: boolean
  [k: string]: any
}

export interface View { id: string; database_id: string; host_id: string | null; name: string; type: ViewType; config: ViewConfig; position: string }

export interface Member { id: string; name: string; email: string; avatar?: string | null; role: WsRole; joined_at: number }
export interface Group { id: string; name: string; icon?: string | null; members: string[] }
export interface Teamspace {
  id: string; name: string; icon?: string | null; description?: string | null; access: 'open' | 'closed' | 'private'; default_role: Role; auto_join: boolean
  position: string; joined: boolean; my_role?: Role; members: { id: string; role: 'owner' | 'member' }[]
}
export interface Me { id: string; email: string; name: string; avatar?: string | null; settings: Record<string, any>; is_admin: boolean; totp: boolean; has_password: boolean; created_at: number }
export interface WsInfo { id: string; name: string; icon?: string | null; role: WsRole; settings?: Record<string, any> }

export interface CommentSeg { t: 'text' | 'user' | 'page' | 'file'; v?: string; id?: string; url?: string; name?: string; mime?: string }
export interface CommentItem { id: string; author_id: string; body: CommentSeg[]; created_at: number; edited_at?: number | null; reactions: Record<string, string[]> }
export interface Discussion {
  id: string; page_id: string; anchor: { from?: any; to?: any; doc?: string; prop?: string; db?: string } | null; quote?: string | null; created_by: string; created_at: number
  resolved_at?: number | null; resolved_by?: string | null; comments: CommentItem[]; muted?: boolean
}
export interface Notice {
  id: string; workspace_id: string; type: string; page_id?: string | null; actor_id?: string | null; data: Record<string, any>; created_at: number
  read_at?: number | null; archived_at?: number | null; page_title?: string; page_icon?: string
  /** 申请访问：对方已经能打开了 */
  granted?: boolean
}
export interface FileInfo { id: string; name: string; mime: string; size: number; url: string }

export type Op = { op: string; id?: string; [k: string]: any }
