import { useEffect, useState } from 'react'
import { fetchJSON } from '../../hooks/useApi'
import { Meter, Track } from '../Gauges'
import { DOWN, UP, colorPct, fmtHand } from './shared'

// ---------------------------------------------------------------------------
// 五档盘口
// ---------------------------------------------------------------------------
export function OrderBook({ data, prevClose, decimals = 2 }) {
  if (!data) return null
  // 五档按标的精度显示(A股 2 位 / ETF 3 位), 否则 178.28/178.29 会被压成同一个 178.3, 看着像没聚类
  const px = (p) => p == null ? '--' : <span className={colorPct(prevClose ? ((p / prevClose) - 1) * 100 : 0)}>{p.toFixed(decimals)}</span>
  const maxVol = Math.max(1, ...[...(data.bids || []), ...(data.asks || [])].map(l => Number(l['手']) || 0))
  const Row = ({ lvl, side, idx }) => (
    <div className="relative flex justify-between items-center px-1.5 py-[3px] text-[11px] font-mono">
      <div className="absolute inset-y-0 right-0 rounded-sm" style={{ width: `${(Number(lvl['手']) || 0) / maxVol * 100}%`, background: side === 'ask' ? 'rgba(95,168,108,.13)' : 'rgba(207,92,92,.13)' }} />
      <span className="relative text-text-muted">{side === 'ask' ? '卖' : '买'}{idx}</span>
      <span className="relative">{px(lvl.price)}</span>
      <span className="relative text-text-dim">{Math.round(Number(lvl['手']) || 0)}</span>
    </div>
  )
  return (
    <div>
      <div className="text-[10.5px] text-text-muted mb-1 flex justify-between"><span>五档盘口</span><span>手</span></div>
      {[...(data.asks || [])].slice(0, 5).reverse().map((l, i, arr) => <Row key={'a' + i} lvl={l} side="ask" idx={arr.length - i} />)}
      <div className="border-t border-border-subtle my-0.5" />
      {(data.bids || []).slice(0, 5).map((l, i) => <Row key={'b' + i} lvl={l} side="bid" idx={i + 1} />)}
      <div className="flex justify-between text-[10.5px] mt-1.5 px-1.5">
        <span className="text-bull">内盘 {fmtHand(data['内盘手'])}</span>
        <span className="text-bear">外盘 {fmtHand(data['外盘手'])}</span>
      </div>
    </div>
  )
}

// ---------------------------------------------------------------------------
// 逐笔成交
// ---------------------------------------------------------------------------
// fill: 占满父容器剩余高度(父级须是纵向 flex)。列表绝对定位, 不参与撑高 —— 否则 40 笔的内容高度
// 会反过来把侧栏和左侧主图一起拉长; 保底 150px, 与不 fill 时一致。
export function Ticks({ ticks, decimals = 2, fill = false }) {
  if (!ticks?.length) return null
  const vols = ticks.map(t => Number(t['手']) || 0)
  const avg = vols.reduce((a, b) => a + b, 0) / (vols.length || 1)
  const bigThresh = Math.max(avg * 3, 100)   // 大单: ≥均量3倍且≥100手
  const rows = ticks.map((t, i) => {
    const v = Math.round(Number(t['手']) || 0)
    const big = v >= bigThresh
    const dc = t.dir === '买' ? UP : t.dir === '卖' ? DOWN : 'var(--color-text-muted)'
    return (
      <div key={i} className="flex justify-between items-center text-[10.5px] font-mono py-[2px]"
        style={big ? { background: t.dir === '买' ? 'rgba(207,92,92,.12)' : t.dir === '卖' ? 'rgba(95,168,108,.12)' : 'transparent', borderRadius: 3 } : undefined}>
        <span className="text-text-muted px-1">{t.time}</span>
        <span className={big ? 'text-text-bright' : 'text-text'}>{t.price.toFixed(decimals)}</span>
        <span className="px-1" style={{ color: dc, fontWeight: big ? 700 : 400 }}>{v}{t.dir === '买' ? '↑' : t.dir === '卖' ? '↓' : ''}</span>
      </div>
    )
  })
  const head = <div className="text-[10.5px] text-text-muted mb-1 flex justify-between"><span>逐笔成交</span><span className="text-text-muted/70">大单加亮</span></div>
  if (fill) return (
    <div className="flex flex-col flex-1 min-h-0">
      {head}
      <div className="relative flex-1 min-h-[150px]">
        <div className="absolute inset-0 overflow-y-auto pr-1">{rows}</div>
      </div>
    </div>
  )
  return (
    <div>
      {head}
      <div className="max-h-[150px] overflow-y-auto pr-1">{rows}</div>
    </div>
  )
}

// ---------------------------------------------------------------------------
// 主弹窗
// ---------------------------------------------------------------------------
// 深度龙虎榜(可选扩展数据源): 折叠, 点开才拉(要凭证的接口, 别每次开K线都打)。席位带游资身份标签。
export function LhbPanel({ code }) {
  const [open, setOpen] = useState(false)
  const [d, setD] = useState(null)
  const [loading, setLoading] = useState(false)
  const [err, setErr] = useState('')
  // ⚠️ 必须跟着 code 走: 榜单里这个面板是**常驻**的(持仓弹窗里才随弹窗销毁重建),
  // 原来只在展开时 load 且 `if (d) return`, 换股票后会一直显示上一只票的龙虎榜。
  useEffect(() => {
    if (!open || !code) return
    let alive = true
    setLoading(true); setErr(''); setD(null)
    fetchJSON(`/api/market/provider/stock-lhb/${encodeURIComponent(code)}`)
      .then(r => {
        if (!alive) return
        if (r?.available === false) { setErr('unavailable'); return }
        if (r?.need_login) { setErr('need_login'); return }
        if (r?.error) { setErr(r.error); return }
        setD(r)
      })
      .catch(e => { if (alive) setErr(String(e?.message || e)) })
      .finally(() => { if (alive) setLoading(false) })
    return () => { alive = false }
  }, [open, code])

  const toggle = () => setOpen(v => !v)
  const yi = v => v == null ? '' : `${v}亿`

  return (
    <div className="mt-3 border-t border-border-subtle pt-2">
      <button onClick={toggle} className="flex items-center gap-1.5 text-[12px] text-text-dim hover:text-text cursor-pointer">
        <span className={`transition-transform ${open ? 'rotate-90' : ''}`}>▸</span>
        深度龙虎榜 <span className="text-[10px] text-text-muted">扩展数据源 · 席位带游资标签</span>
      </button>
      {open && (
        <div className="mt-2">
          {loading && <div className="text-[11px] text-text-dim">拉取中…</div>}
          {err === 'unavailable' && (
            <div className="text-[11px] text-text-muted">
              这一层席位身份标签由可选的扩展数据源提供，当前未接入 — 上面的龙虎榜(东财口径)不受影响。
            </div>
          )}
          {err === 'need_login' && (
            <div className="text-[11px] text-warn">
              扩展数据源凭证已失效 — 去 设置 → 扩展数据源 重新填一次。
            </div>
          )}
          {err && err !== 'need_login' && err !== 'unavailable' && <div className="text-[11px] text-text-muted">{err}</div>}
          {d && !d.上榜 && <div className="text-[11px] text-text-muted">{d.note}</div>}
          {d && d.上榜 && (
            <div className="space-y-2">
              <div className="text-[11px] text-text-dim flex flex-wrap gap-x-3">
                <span>{d.date}</span>
                <span>龙虎榜成交 <span className="font-mono text-text">{yi(d.龙虎榜成交额亿)}</span></span>
                {d.净买入亿 != null && (
                  <span title={(d.席位 || []).length > 1 ? `按第一张榜「${[].concat(d.席位[0].上榜原因 || []).join('')}」的买入减卖出` : '买入减卖出'}>
                    净买入 <span className={`font-mono ${d.净买入亿 >= 0 ? 'text-bear-bright' : 'text-bull-bright'}`}>{yi(d.净买入亿)}</span>
                  </span>
                )}
                {d.连板数 > 0 && <span className="text-accent">{d.连板数}连板</span>}
              </div>
              {(d.席位 || []).length > 1 && (
                <div className="text-[10.5px] text-text-muted">
                  同一天触发了 {d.席位.length} 个上榜条件, 交易所按条件各披露一张席位表; 「三个交易日…」那张是 3 日累计金额, 其余是当日。
                </div>
              )}
              {(d.席位 || []).map((b, i) => (
                <div key={i} className="bg-surface-3 rounded p-2">
                  {b.上榜原因 && <div className="text-[10.5px] text-text-muted mb-1">{Array.isArray(b.上榜原因) ? b.上榜原因.join(' · ') : b.上榜原因}</div>}
                  <div className="grid grid-cols-2 gap-x-4 gap-y-1">
                    <div>
                      <div className="text-[10px] text-bear-bright mb-0.5">买入 {yi(b.买入合计亿)}</div>
                      {(b.买入席位 || []).slice(0, 5).map((s, j) => (
                        <div key={j} className="text-[10.5px] text-text-dim flex justify-between gap-2">
                          <span className="truncate">{s.营业部}{s.标签 && <span className="text-accent ml-1">{s.标签.join('/')}</span>}</span>
                          <span className="font-mono text-bear-bright shrink-0">{yi(s.买入亿)}</span>
                        </div>
                      ))}
                    </div>
                    <div>
                      <div className="text-[10px] text-bull-bright mb-0.5">卖出 {yi(b.卖出合计亿)}</div>
                      {(b.卖出席位 || []).slice(0, 5).map((s, j) => (
                        <div key={j} className="text-[10.5px] text-text-dim flex justify-between gap-2">
                          <span className="truncate">{s.营业部}{s.标签 && <span className="text-accent ml-1">{s.标签.join('/')}</span>}</span>
                          <span className="font-mono text-bull-bright shrink-0">{yi(s.卖出亿)}</span>
                        </div>
                      ))}
                    </div>
                  </div>
                </div>
              ))}
              <div className="text-[10px] text-text-muted">深度龙虎榜(扩展数据源) · 标签为游资/机构身份识别 · 已披露数据不构成买卖建议</div>
            </div>
          )}
        </div>
      )}
    </div>
  )
}

// ---------------------------------------------------------------------------
// 顶底线: 日线 / 60 分 / 30 分在近 75 根区间里的位置(越高越超卖), 60/30 合判, 附大盘
// ---------------------------------------------------------------------------
const LEVEL_CLS = { 高位: 'text-warn', 低位: 'text-info', 中位: 'text-text-dim' }

const PLAIN_LEVEL = { 高位: '偏高', 低位: '偏低', 中位: '居中' }

export function TopBottomPanel({ code }) {
  const [d, setD] = useState(null)
  useEffect(() => {
    if (!code) return
    let alive = true
    setD(null)
    fetchJSON(`/api/market/tdx/topbottom/${encodeURIComponent(code)}`)
      .then(r => { if (alive) setD(r?.data || null) })
      .catch(() => { if (alive) setD(null) })
    return () => { alive = false }
  }, [code])
  if (!d) return null
  const Lv = ({ v }) => v ? <span className={LEVEL_CLS[v]}>{PLAIN_LEVEL[v]}</span> : <span className="text-text-muted">--</span>
  // 原指标越高代表价格越低, 画图时翻过来: 点越靠右 = 股价越高
  const NAME = { day: '近几个月', '60m': '近几周', '30m': '近几天' }
  return (
    <div className="mt-2 border-t border-border-subtle pt-2 text-[11px] text-text-dim flex flex-wrap gap-x-3 gap-y-1 items-center"
      title={`股价在最近 75 根 K 线的高低点之间偏高还是偏低(平滑过)。近几个月 = 日线, 近几周 = 60 分钟线, 近几天 = 30 分钟线。${d.note}`}>
      <span className="text-text-muted">股价位置</span>
      {['day', '60m', '30m'].map(k => d[k] && (
        <span key={k} className="inline-flex items-center gap-1.5" title={`${PLAIN_LEVEL[d[k].level]}。${d[k].label}顶底线数值 ${d[k].value}, 截至 ${d[k].at}`}>
          {NAME[k]} <Track pos={1 - d[k].value / 100} zones={[1 - d.lines.low / 100, 1 - d.lines.high / 100]} left="低" right="高" w={80} />
        </span>
      ))}
      <span>短线 <Lv v={d.combined} /></span>
      <span className="text-text-muted">大盘短线 <Lv v={d.market?.combined} /></span>
    </div>
  )
}

// ---------------------------------------------------------------------------
// 异常波动偏离值: 相对基准综指的 3/10/30 日偏离、同向异动次数、次日上沿与腾窗(客观测算)
// ---------------------------------------------------------------------------
// 比指数多涨的部分占触发线的多少
const Bar = ({ label, v, max, hot }) => (
  <span className="inline-flex items-center gap-1.5" title={`${label}内比指数多涨 ${pct1(v)}, 到 ${max * 100}% 触发`}>
    {label} <Meter value={Math.max(0, v)} max={max} tone={hot ? 'warn' : 'muted'} />
    <span className="font-mono text-text">{pct1(v)}</span>
  </span>
)
const pct1 = v => v == null ? '--' : `${(v * 100).toFixed(1)}%`

export function AbnormalMovePanel({ code }) {
  const [d, setD] = useState(null)
  const [open, setOpen] = useState(false)
  useEffect(() => {
    if (!code) return
    let alive = true
    setD(null)
    fetchJSON(`/api/market/tdx/abnormal-move/${encodeURIComponent(code)}`)
      .then(r => { if (alive) setD(r?.data || null) })
      .catch(() => { if (alive) setD(null) })
    return () => { alive = false }
  }, [code])
  if (!d) return null
  const o = d.ordinary, s = d.severe, n = d.next_day, km = d.key_monitor
  const near = space => space != null && space < 0.1
  const Item = ({ label, val, limit, hot, title }) => (
    <span title={title}>{label} <span className={`font-mono ${hot ? 'text-warn' : 'text-text'}`}>{val}</span>
      {limit && <span className="text-text-muted"> / {limit}</span>}</span>
  )
  // 一句话结论: 明天涨到多少会碰线, 涨停够不够得着
  const verdict = n.cap_pct <= 0
    ? { warn: true, word: '已到线', text: `已经到严重异动线了(触发价 ${n.cap} 元, 按指数明天不动算)。` }
    : n.limit_up_crosses
      ? { warn: true, word: '很近', text: `离严重异动线很近: 明天涨到 ${n.cap} 元(+${pct1(n.cap_pct)})就会触发, 涨停 ${n.limit_up} 元会碰到。` }
      : { warn: false, word: '碰不到', text: `明天碰不到严重异动线: 要涨到 ${n.cap} 元(+${pct1(n.cap_pct)})才触发, 涨停也只到 ${n.limit_up} 元。` }
  return (
    <div className="mt-2 border-t border-border-subtle pt-2 text-[11px] text-text-dim space-y-1"
      title={`${d.board} · 基准 ${d.index_name} · 截至 ${d.as_of}。${d.note}`}>
      <button onClick={() => setOpen(v => !v)} className="w-full text-left flex items-center gap-2 cursor-pointer">
        <span className="text-text-muted text-[9px] shrink-0">{open ? '▾' : '▸'}</span>
        <span className="text-text-muted shrink-0">异动监管线</span>
        <span className={`shrink-0 ${verdict.warn ? 'text-warn' : 'text-text'}`}>{verdict.word}</span>
        <span className="inline-flex gap-x-4 gap-y-1 flex-wrap items-center">
          <Bar label="10 天" v={s.d10} max={1} hot={near(s.space10)} />
          <Bar label="30 天" v={s.d30} max={2} hot={near(s.space30)} />
          <span className="inline-flex items-center gap-1.5" title={`亮的一段 = 明天涨停价 ${n.limit_up}, 整条 = 触发价 ${n.cap}`}>明天触发价
            <Meter value={n.limit_up} max={Math.max(n.cap, n.limit_up)} tone={verdict.warn ? 'warn' : 'muted'} />
            <span className="font-mono text-text">{n.cap}</span></span>
        </span>
      </button>
      {open && (
        <div className="pl-4 space-y-1">
          <div className="text-text leading-snug">{verdict.text}</div>
          <div className="text-text-muted text-[10.5px] leading-snug">
            短期涨得比 {d.index_name} 多太多, 交易所会认定「严重异常波动」, 公司要核查并发公告, 有时会停牌。下面是现在的累计值 / 触发线。
          </div>
          <div className="flex flex-wrap gap-x-3 gap-y-1 items-baseline">
            <Item label="10 天比指数多涨" val={pct1(s.d10)} limit="100%" hot={near(s.space10)} />
            <Item label="30 天比指数多涨" val={pct1(s.d30)} limit="200%" hot={near(s.space30)} />
            <Item label="3 天累计(普通异动)" val={pct1(o.d3)} limit={`±${Math.round(o.threshold * 100)}%`} hot={near(o.space)}
              title="普通异常波动: 3 个交易日每天比指数多涨的部分相加, 触发后次日重新累计" />
            <Item label="10 天内向上的普通异动" val={`${o.recent_up} 次`} limit={`${o.limit} 次`} hot={o.recent_up >= o.limit - 1} />
          </div>
          {d.window_ahead?.length > 0 && (
            <div className="flex flex-wrap gap-x-3 text-text-muted" title="假设股价和指数都不动, 只看 10 天这条线: 早期的涨幅滑出 10 天窗口后, 触发价会变">
              <span>如果股价先不动, 触发价会变成</span>
              {d.window_ahead.map(a => (
                <span key={a.in_days}>第 {a.in_days} 天 <span className="font-mono text-text-dim">{a.cap10}</span></span>
              ))}
            </div>
          )}
        </div>
      )}
      {km && (
        <div className="flex flex-wrap gap-x-3 items-baseline" title="交易所重点监控名单: 期内交易所会关注这只票的异常交易, 止日收盘后解除">
          {km.state === 'current'
            ? <span className="text-warn">重点监控中</span>
            : <span className="text-text-muted">重点监控已结束</span>}
          <span className="font-mono">{km.start?.slice(5)} ~ {km.end?.slice(5)}</span>
          {km.state === 'current' && km.days_left != null && <span>剩 <span className="font-mono text-text">{km.days_left}</span> 个交易日</span>}
          {km.change != null && <span>监控期以来 <span className="font-mono text-text">{km.change >= 0 ? '+' : ''}{pct1(km.change)}</span>
            <span className="text-text-muted"> (较开始前收盘 {km.base_close})</span></span>}
        </div>
      )}
    </div>
  )
}
