import { useEffect, useMemo, useState } from 'react'
import { fetchJSON } from '../../hooks/useApi'

// 触发价离现价在这个幅度内就画进 K 线; 再远画线会把 K 线压扁, 改在图顶写「往上还有多远」
const DRAW_WITHIN = 0.3

/** 严重异常波动的测算(K 线画线与下方说明共用一次请求)。guides 传给 ProKline。 */
export function useAbnormalMove(code, on) {
  const [got, setGot] = useState({ code: null, data: null })
  useEffect(() => {
    if (!on || !code) return
    let alive = true
    fetchJSON(`/api/market/tdx/abnormal-move/${encodeURIComponent(code)}`)
      .then(r => { if (alive) setGot({ code, data: r?.data || null }) })
      .catch(() => { if (alive) setGot({ code, data: null }) })
    return () => { alive = false }
  }, [code, on])
  const data = on && got.code === code ? got.data : null
  const guides = useMemo(() => {
    const n = data?.next_day
    if (!n?.cap) return null
    return [{
      price: n.cap, label: '异动线', far: n.cap_pct > DRAW_WITHIN, hot: n.limit_up_crosses || n.cap_pct <= 0,
      text: `异动线 ${n.cap}, 还要涨 ${Math.round(n.cap_pct * 100)}%`,
      title: `收盘涨到 ${n.cap} 会被交易所认定严重异常波动(按指数明天不动算)`,
    }]
  }, [data])
  return { data, guides }
}
