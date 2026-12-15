// 日K 图上的标注: 问答组件标记 ⟦K线:代码|天数|标注⟧ 里的文字 → 结构化标注。
//
// 写法(多条用 ; 或 ；分隔, 每条以类型字开头; 「｜」(全角竖线)后面是补充说明):
//   线 67.65 12-08 涨停收盘, 最近的参照位            参照价位线(蓝)
//   买 67.65 回踩参照位缩量收回｜买点条件              计划买点价位线(红)
//   卖 78.00 前高压力｜减仓参考                        计划卖点价位线(绿)
//   止 66.30 收盘跌破参照位离场                        止损线(琥珀)
//   区 45.16-47.77 向上跳空缺口                        价格带
//   点 2026-12-08 67.65 涨停                           某根K线上的标注点(日期可写 12-08)
//   买 2026-12-10 68.94 追高买入｜复盘                  某根K线上的买点(带日期即为点, 不带日期即为价位线)
//   题 回踩参照位的买点计划                            图的标题
// 解析不了的条目直接跳过, 不影响其余标注与底图。

const NUM = String.raw`(\d+(?:\.\d+)?)`
const DATE = String.raw`((?:\d{4}-)?\d{1,2}-\d{1,2})`
const SEP = String.raw`\s*[-~～–—至]\s*`

const ZONE_RE = new RegExp(String.raw`^区\s*${NUM}${SEP}${NUM}\s*(.*)$`)
const POINT_RE = new RegExp(String.raw`^([点买卖])\s*${DATE}\s+${NUM}\s*(.*)$`)
const LINE_RE = new RegExp(String.raw`^([线买卖止])\s*${NUM}\s*(.*)$`)
const TITLE_RE = /^题\s*(.+)$/

const ROLE = { 线: 'ref', 买: 'buy', 卖: 'sell', 止: 'stop', 点: 'watch' }

const split = (s) => {
  const [title, sub = ''] = String(s || '').replace(/^[\s,，、:：]+/, '').trim().split('｜').map(x => x.trim())
  return { label: title, sub }
}

export function parseKlineMarks(text) {
  const out = []
  for (const raw of String(text || '').split(/[;；]/)) {
    const s = raw.trim()
    if (!s) continue
    let m
    if ((m = s.match(ZONE_RE))) {
      const a = parseFloat(m[1]), b = parseFloat(m[2])
      out.push({ type: 'zone', lo: Math.min(a, b), hi: Math.max(a, b), ...split(m[3]) })
    } else if ((m = s.match(POINT_RE))) {
      out.push({ type: 'point', role: ROLE[m[1]], date: m[2], price: parseFloat(m[3]), ...split(m[4]) })
    } else if ((m = s.match(LINE_RE))) {
      out.push({ type: 'line', role: ROLE[m[1]], price: parseFloat(m[2]), ...split(m[3]) })
    } else if ((m = s.match(TITLE_RE))) {
      out.push({ type: 'title', label: m[1].trim() })
    }
  }
  return out
}

// 去掉与成本价几乎重合的价位线(成本线本就自动画出), 其余标注按顺序编号 ① ② …,
// 图上(价格轴标签 / 标注点)与下方说明一一对应
export function prepareMarks(marks, cost) {
  const out = marks.filter(k => k.type !== 'title' &&
    !(k.type === 'line' && cost > 0 && Math.abs(k.price - cost) / cost < 0.004))
  return out.map((k, i) => ({ ...k, tag: String.fromCharCode(0x2460 + Math.min(i, 19)) }))
}

// 组件标记里 | 后的某一段是不是日K标注
export const looksLikeKlineMarks = (s) => /^\s*([线买卖止点区]\s*\d|题\s*\S)/.test(String(s || ''))

// 把标注里的日期(可省年份)对到K线的日期键 YYYY-MM-DD: 省年份时取最近一根同月日的K线
export function resolveMarkDate(date, barTimes) {
  const d = String(date || '')
  if (/^\d{4}-\d{1,2}-\d{1,2}$/.test(d)) {
    const [y, mo, da] = d.split('-')
    return `${y}-${mo.padStart(2, '0')}-${da.padStart(2, '0')}`
  }
  const [mo, da] = d.split('-')
  const tail = `-${String(mo).padStart(2, '0')}-${String(da).padStart(2, '0')}`
  for (let i = barTimes.length - 1; i >= 0; i--) if (barTimes[i].endsWith(tail)) return barTimes[i]
  return null
}

// 买绿卖红: 与图上你的真实成交 B/S(BUY_COLOR/SELL_COLOR)同一口径
export const MARK_COLORS = { ref: '#5b9bd5', buy: '#3fae6a', sell: '#d04a4a', stop: '#e8b04a', watch: '#c8a876' }
export const MARK_NAMES = { ref: '参照', buy: '买点', sell: '卖点', stop: '止损', watch: '' }
