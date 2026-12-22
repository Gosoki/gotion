import { expect, test } from 'vitest'
import { parseCoord, parsePlace, placeText } from '@/lib/geo'

test('从文字和地图网址里取坐标', () => {
  expect(parseCoord('35.3191, 139.5506')).toEqual({ lat: 35.3191, lng: 139.5506 })
  expect(parseCoord('高德院（35.316774，139.535727）')).toEqual({ name: '高德院', lat: 35.316774, lng: 139.535727 })
  expect(parseCoord('https://www.google.com/maps/place/%E6%B1%9F%E3%81%AE%E5%B3%B6/@35.2997,139.4801,15z')).toEqual({ name: '江の島', lat: 35.2997, lng: 139.4801 })
  expect(parseCoord('https://www.openstreetmap.org/#map=15/35.3191/139.5506')).toEqual({ lat: 35.3191, lng: 139.5506 })
  for (const s of ['3, 4 号会议室', '苹果 3, 4', '95.5, 10.5', '东京']) expect(parseCoord(s)).toBeNull()
})
test('写成文字再读回来不变', () => { const v = { name: '镰仓站', lat: 35.3191, lng: 139.5506 }; expect(parsePlace(placeText(v))).toEqual(v); expect(parsePlace('东京')).toEqual({ name: '东京' }) })
