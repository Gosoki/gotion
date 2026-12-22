/** 通行密钥：浏览器接口用二进制，和服务端之间传 base64url。 */
import { ApiError, post } from './api'

const bytes = (s: string) => Uint8Array.from(atob(s.replace(/-/g, '+').replace(/_/g, '/')), (c) => c.charCodeAt(0))
const text = (b: ArrayBuffer) => btoa(String.fromCharCode(...new Uint8Array(b))).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '')
const ids = (l?: { id: string }[]) => l?.map((x) => ({ ...x, id: bytes(x.id) })) as PublicKeyCredentialDescriptor[] | undefined

/** 浏览器只在 https（或 localhost）下、用域名访问时才给用 */
export const passkeyReady = () => isSecureContext && 'PublicKeyCredential' in window && !/^(\d+\.){3}\d+$|^\[/.test(location.hostname)

/** 用户自己取消时返回 null */
async function ask<T>(f: () => Promise<T>): Promise<T | null> {
  try { return await f() } catch (e) {
    const n = (e as Error).name
    if (n === 'NotAllowedError' || n === 'AbortError') return null
    throw new ApiError(0, n === 'InvalidStateError' ? 'passkey_exists' : 'passkey_failed', (e as Error).message)
  }
}
export async function addPasskey(password: string, name: string): Promise<boolean> {
  const { flow, options: o } = await post('/me/passkeys/options', { password })
  const c = await ask(() => navigator.credentials.create({ publicKey: { ...o, challenge: bytes(o.challenge), user: { ...o.user, id: bytes(o.user.id) }, excludeCredentials: ids(o.excludeCredentials) } })) as PublicKeyCredential | null
  if (!c) return false
  const r = c.response as AuthenticatorAttestationResponse
  await post('/me/passkeys', { flow, name, credential: { id: c.id, rawId: text(c.rawId), type: c.type, response: { clientDataJSON: text(r.clientDataJSON), attestationObject: text(r.attestationObject), transports: r.getTransports?.() ?? [] } } })
  return true
}
export async function loginPasskey(): Promise<boolean> {
  const { flow, options: o } = await post('/auth/passkey/options')
  const c = await ask(() => navigator.credentials.get({ publicKey: { ...o, challenge: bytes(o.challenge), allowCredentials: ids(o.allowCredentials) } })) as PublicKeyCredential | null
  if (!c) return false
  const r = c.response as AuthenticatorAssertionResponse
  await post('/auth/passkey', { flow, credential: { id: c.id, rawId: text(c.rawId), type: c.type, response: { clientDataJSON: text(r.clientDataJSON), authenticatorData: text(r.authenticatorData), signature: text(r.signature), userHandle: r.userHandle ? text(r.userHandle) : null } } })
  return true
}
