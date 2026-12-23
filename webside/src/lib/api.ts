import { newId } from './ids'
import { t } from './i18n'

/** 每个标签页一个 id：服务端据此跳过「自己改的」回显。 */
export const clientId = newId()

export class ApiError extends Error {
  constructor(public status: number, public code: string, public detail = '', public extra: Record<string, any> = {}) { super(errorText(code, detail, extra)) }
  get offline() { return this.status === 0 || this.status === 502 || this.status === 503 || this.status === 504 }
}

function errorText(code: string, detail: string, extra: Record<string, any>): string {
  const map: Record<string, string> = {
    network: t('网络连接失败'), unauthorized: t('登录已过期，请重新登录'), forbidden: t('没有权限执行此操作'), export_disabled: t('管理员关闭了导出'), not_found: t('内容不存在或没有访问权限'),
    bad_credentials: t('邮箱或密码不正确'), email_taken: t('这个邮箱已经注册过'), invalid_email: t('邮箱格式不正确'), name_required: t('请填写名称'),
    password_too_short: t('密码至少需要 8 位'), wrong_password: t('当前密码不正确'), bad_totp: t('验证码不正确'), signup_closed: t('管理员已关闭注册'),
    too_many_attempts: t('尝试次数过多，请 {n} 分钟后再试', { n: Math.max(1, Math.ceil((extra.retry_after ?? 60) / 60)) }),
    invalid_invite: t('邀请链接已失效'), invite_email_mismatch: t('这个邀请是发给另一个邮箱的'), invalid_token: t('链接已失效'),
    file_too_large: t('文件超过大小上限'), parse_failed: t('文件解析失败'), zip_locked: t('压缩包设了密码或格式特殊，打不开。请重新压缩一份不带密码的 ZIP'), bundle_too_new: t('这个数据包来自更新的版本，请先升级这里的 Gotion'), not_a_calendar: t('这个网址给的不是日历，请检查是不是 iCal 格式的地址'), calendar_exists: t('这个日历已经加过了'), too_many_calendars: t('外部日历数量已到上限'), empty_file: t('文件是空的'), nothing_to_import: t('没有可以导入的内容'), too_many_rows: t('行数超过上限'),
    move_cycle: t('不能移动到自己的下级页面'), last_view: t('至少要保留一个视图'), cannot_delete_title: t('标题属性不能删除'), last_owner: t('至少要保留一位所有者'),
    slug_taken: t('这个网址已被占用'), invalid_slug: t('网址只能使用小写字母、数字和连字符'), would_lose_access: t('这样会让你自己失去访问权限'), confirm_mismatch: t('输入的名称不一致'),
    invalid_url: t('网址无效'), field_required: t('请填写必填项'), invalid_value: t('填写的内容无效'), too_deep: t('嵌套层数过多'), id_conflict: t('内容有冲突，请刷新后重试'), too_large: t('内容过大'), geocoder_off: t('管理员没有开启地名搜索，可以粘贴坐标或地图网址'), ai_off: t('还没有配置 AI 服务'), ai_failed: t('AI 服务出错：{why}', { why: detail }), login_required: t('需要先登录'), fetch_failed: t('对方服务没有响应，请稍后再试'), stt_off: t('还没有配置语音转文字服务'), stt_failed: t('转写失败：{why}', { why: detail }), emoji_taken: t('已经有同名的表情'), backup_failed: t('备份失败：{why}', { why: detail }), backup_no_space: t('磁盘空间不够，没有备份'),
    passkey_failed: t('通行密钥验证失败，请重试'), passkey_exists: t('这台设备已经添加过了'), passkey_unknown: t('这个通行密钥没有绑定任何账号，可能已被删除'), relogin_required: t('为了安全，请退出后重新登录，再做这个操作'), last_login_method: t('这是唯一的登录方式，请先设置密码再删除'),
    oidc_off: t('管理员没有开启单点登录'), oidc_failed: t('单点登录失败：{why}', { why: detail }), oidc_expired: t('登录过程超时或中断了，请重新开始'), oidc_taken: t('这个身份已经绑定了别的账号'), oidc_email_unverified: t('身份服务没有提供已验证的邮箱，请联系管理员'),
    oidc_link_required: t('这个邮箱已经有账号了。请先用密码登录，再到「设置 → 我的账号」里绑定单点登录'), oidc_no_admin: t('请先用邮箱注册管理员账号'), mention_gone: t('这一处在代码里、已有的链接里，或者刚被改过，没法自动换成链接'), mirror_forbidden: t('对方数据库里的「{name}」列存着同样的内容，而你不能编辑那个数据库，所以没法隐藏', { name: detail }), restricted_conversion: t('「{name}」设了隐藏，这种类型不支持隐藏。请先取消隐藏再转换', { name: detail }), locked_property: t('「{name}」只有能改结构的人能改', { name: detail }), row_cannot_be_database: t('数据库不能作为另一个数据库的行'),
  }
  return map[code] ?? (detail || t('操作失败，请重试'))
}

let onUnauthorized: (() => void) | null = null
export const setUnauthorizedHandler = (fn: () => void) => { onUnauthorized = fn }

type Opts = { json?: unknown; form?: FormData; raw?: boolean; signal?: AbortSignal; quiet401?: boolean }

export async function api<T = any>(method: string, path: string, opts: Opts = {}): Promise<T> {
  const headers: Record<string, string> = { 'X-Gotion': '1', 'X-Client-Id': clientId }
  if (opts.json !== undefined) headers['Content-Type'] = 'application/json'
  let res: Response
  try {
    res = await fetch('/api' + path, { method, headers, body: opts.form ?? (opts.json !== undefined ? JSON.stringify(opts.json) : undefined), signal: opts.signal, credentials: 'same-origin' })
  } catch (e) {
    if ((e as Error).name === 'AbortError') throw e
    throw new ApiError(0, 'network')
  }
  if (!res.ok) {
    let body: any = {}
    try { body = await res.json() } catch { /* 代理返回的非 JSON 错误页 */ }
    if (res.status === 401 && body.code === 'unauthorized' && !opts.quiet401) onUnauthorized?.()
    const { code = res.status >= 500 ? 'network' : 'unknown', detail = '', ...extra } = body
    throw new ApiError(res.status, code, detail, extra)
  }
  if (opts.raw) return new Uint8Array(await res.arrayBuffer()) as T
  return (res.headers.get('content-type') ?? '').includes('json') ? res.json() : (undefined as T)
}

export const get = <T = any>(p: string, o?: Opts) => api<T>('GET', p, o)
export const post = <T = any>(p: string, json: unknown = {}) => api<T>('POST', p, { json })
export const put = <T = any>(p: string, json: unknown = {}) => api<T>('PUT', p, { json })
export const patch = <T = any>(p: string, json: unknown = {}) => api<T>('PATCH', p, { json })
export const del = <T = any>(p: string) => api<T>('DELETE', p)

/** 带进度的上传（fetch 不提供上传进度）。 */
export function upload<T = any>(path: string, form: FormData, onProgress?: (ratio: number) => void): Promise<T> {
  return new Promise((resolve, reject) => {
    const x = new XMLHttpRequest()
    x.open('POST', '/api' + path)
    x.setRequestHeader('X-Gotion', '1')
    x.setRequestHeader('X-Client-Id', clientId)
    x.upload.onprogress = (e) => e.lengthComputable && onProgress?.(e.loaded / e.total)
    x.onerror = () => reject(new ApiError(0, 'network'))
    x.onload = () => {
      let b: any = {}
      try { b = JSON.parse(x.responseText) } catch { /* 忽略非 JSON */ }
      if (x.status < 300) resolve(b)
      else reject(new ApiError(x.status, b.code ?? 'unknown', b.detail ?? '', b))
    }
    x.send(form)
  })
}
