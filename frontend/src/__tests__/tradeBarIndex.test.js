import { describe, expect, it } from 'vitest'
import { tradeBarIndex } from '../components/kline/MinuteChart'

const rows = ['09:31', '09:32', '09:33', '11:30', '13:01', '14:59', '15:00'].map(time => ({ time }))

describe('tradeBarIndex 成交时刻对分时序号', () => {
  it('HH:MM 成交落在结束时刻为 HH:MM+1 的那根', () => {
    expect(tradeBarIndex(rows, '09:31')).toBe(1)
    expect(tradeBarIndex(rows, '09:30')).toBe(0)
  })
  it('集合竞价落第一根, 午休落上午最后一根, 收盘落最后一根', () => {
    expect(tradeBarIndex(rows, '09:25')).toBe(0)
    expect(tradeBarIndex(rows, '11:45')).toBe(3)
    expect(tradeBarIndex(rows, '15:00')).toBe(6)
  })
  it('时刻格式不对返回 null', () => {
    expect(tradeBarIndex(rows, '')).toBe(null)
  })
})
