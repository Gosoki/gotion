/** 地名搜索（经服务端转发）与「在地图中打开」的网址。 */
import { get } from '@/lib/api'
import type { Spot } from '@/lib/geo'
import { session } from './session'

export const mapLink = (v: Spot) => session.map.link.replace('{lat}', String(v.lat)).replace('{lng}', String(v.lng))
export const searchPlace = (q: string, signal?: AbortSignal) => get<Spot[]>(`/geo?q=${encodeURIComponent(q)}`, { signal })
export const whereIs = async (lat: number, lng: number): Promise<Spot | undefined> => (await get<Spot[]>(`/geo?lat=${lat}&lng=${lng}`))[0]
