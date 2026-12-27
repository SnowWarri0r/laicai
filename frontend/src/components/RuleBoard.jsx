import { useState, useEffect } from 'react'
import { fetchJSON } from '../hooks/useApi'
import SkeletonCard from './Skeleton'
import StockKlineModal from './StockKlineModal'
import { Diverge, Meter, Track } from './Gauges'
import VerdictChip from './VerdictChip'

// 规则监控(services/rule_watch.py): 只画现在处在什么状态。历史统计与编号来自插件的 notes(没有就不显示)。
const LV = {
  on: { background: 'var(--color-warn)', color: 'var(--color-surface-0, #111)', fontWeight: 600 },
  near: { boxShadow: 'inset 0 0 0 1px var(--color-warn)', color: 'var(--color-warn)' },
  weak: { boxShadow: 'inset 0 0 0 1px var(--color-border)', color: 'var(--color-text-dim)' },
  off: { color: 'var(--color-text-muted)' },
}
const COLS = [
  ['heat', '近期猛涨'], ['bias', '离10日线'], ['runup', '20日涨幅'], ['redline', '异动红线'], ['spike', '孤立急拉'],
  ['press', '均价线下'], ['fade', '高开低走'], ['breakma', '破10日线'], ['vol', '波动放大'], ['price', '低价/ST'],
]
const yi = v => (v >= 1e8 ? `${(v / 1e8).toFixed(1)}亿` : `${Math.round(v / 1e4)}万`)
const p0 = v => `${Math.round(v * 100)}%`
const p2 = v => `${v > 0 ? '+' : ''}${(v * 100).toFixed(2)}%`
const md = d => (d || '').slice(5)
const dirTone = c => (c == null ? 'text-text-dim' : c > 0.001 ? 'text-bear-bright' : c < -0.001 ? 'text-bull-bright' : 'text-text-dim')
const arrow = c => (c == null ? '' : c > 0.001 ? '↑' : c < -0.001 ? '↓' : '→')

function Card({ title, sub, note, wide, children }) {
  return (
    <section className={`bg-surface-2 border border-border rounded-lg px-3 py-3 min-w-0 ${wide ? 'lg:col-span-2' : ''}`}>
      <div className="flex items-baseline gap-2 mb-2 flex-wrap">
        <h3 className="text-[13px] font-semibold text-text-bright">{title}</h3>
        {sub && <span className="text-[10.5px] text-text-muted">{sub}</span>}
        {note?.no && <span className="ml-auto text-[10px] text-text-muted" title={(note.lines || []).join('\n')}>第 {note.no} 条</span>}
      </div>
      {children}
      {note?.short && <div className="mt-2 text-[10.5px] text-text-dim">{note.short}</div>}
    </section>
  )
}

function Etf({ etf, tail }) {
  const T = Object.fromEntries((tail?.rows || []).map(r => [r.index, r]))
  return (
    <div className="overflow-x-auto">
      <table className="w-full text-[11px] whitespace-nowrap">
        <thead><tr className="text-[10px] text-text-muted text-left">
          <th className="font-normal pb-1">{md(etf.date)} 最大放量</th><th /><th className="font-normal">时段</th>
          {etf.past.map(d => <th key={d.date} className="font-normal text-center px-1">{md(d.date)}</th>)}
          <th className="font-normal text-right pl-3">尾盘竞价</th><th className="font-normal text-right pl-3">收盘溢价</th>
        </tr></thead>
        <tbody>{etf.groups.map(g => {
          const hit = g.ratio >= g.line, t = T[g.index]
          return (
            <tr key={g.index} className="border-t border-border-subtle">
              <td className="py-1.5 pr-2 text-text">{g.index}</td>
              <td className="pr-3"><Meter value={g.ratio} max={g.line * 1.5} mark={g.line} tone={hit ? 'warn' : 'muted'} w={110} />
                <span className={`ml-1.5 font-mono ${hit ? 'text-warn' : 'text-text-dim'}`}>{g.ratio.toFixed(1)}倍</span></td>
              <td className="pr-3 font-mono text-text-dim">{g.time} <span className={dirTone(g.chg)}>{arrow(g.chg)}</span> {yi(g.amount)}</td>
              {etf.past.map(d => {
                const hs = d.hits.filter(h => h.index === g.index)
                const m = hs.length ? hs.reduce((a, b) => (b.ratio > a.ratio ? b : a)) : null
                return <td key={d.date} className="text-center px-1">
                  {m ? <span className="inline-block rounded px-1 font-mono text-[10px]" style={LV.on} title={hs.map(h => `${h.time} ${h.ratio}倍 ${yi(h.amount)} ${h.dir}`).join('\n')}>{m.ratio.toFixed(0)}倍</span>
                    : <span className="text-text-muted">·</span>}
                </td>
              })}
              <td className={`text-right pl-3 font-mono ${t && t.share >= t.avg * 2 ? 'text-warn' : 'text-text-dim'}`} title={t ? `占全天 ${(t.share * 100).toFixed(2)}%, 前 10 日平均 ${(t.avg * 100).toFixed(2)}%` : ''}>{t ? `${(t.share / t.avg).toFixed(1)}倍` : '—'}</td>
              <td className={`text-right pl-3 font-mono ${dirTone(t?.premium == null ? null : t.premium * 2)}`}>{t?.premium == null ? '—' : p2(t.premium)}</td>
            </tr>
          )
        })}</tbody>
      </table>
    </div>
  )
}

function Style({ s }) {
  const max = Math.max(...s.series.map(Math.abs), 0.01)
  return (
    <div className="py-1.5">
      <div className="flex items-center gap-2 flex-wrap">
        <span className="text-[12px] text-text-bright font-medium">{s.lead}占优</span>
        <span className="text-[10.5px] text-text-muted">第 {s.days} 天</span>
        <span className="ml-auto"><Diverge value={-s.diff} span={s.span} tone={s.diff > 0 ? 'accent' : 'info'} left={s.a} right={s.b} w={150} /></span>
        <span className="font-mono text-[11px] text-text w-[52px] text-right">差{(Math.abs(s.diff) * 100).toFixed(1)}点</span>
      </div>
      <div className="flex items-center h-9 gap-px mt-1" title="最近 40 个交易日的 10 日强弱差">
        {s.series.map((v, i) => (
          <span key={i} className="flex-1 h-full relative">
            <span className="absolute inset-x-0" style={{ background: v > 0 ? 'var(--color-accent)' : 'var(--color-info)', opacity: i === s.series.length - 1 ? 1 : 0.5,
              height: `${Math.abs(v) / max * 50}%`, [v > 0 ? 'bottom' : 'top']: '50%' }} />
          </span>
        ))}
      </div>
      <div className="flex justify-between text-[9.5px] text-text-muted"><span>上 = {s.a}强, 下 = {s.b}强</span><span>近 40 日</span></div>
    </div>
  )
}

const G = ({ name, children, text }) => (
  <div className="flex items-center gap-2 py-1 text-[11px]">
    <span className="w-[86px] shrink-0 text-text-dim truncate">{name}</span>{children}
    <span className="ml-auto font-mono text-text whitespace-nowrap">{text}</span>
  </div>
)

function Matrix({ rows, notes, onPick, held }) {
  const cols = held ? [['loss', '浮亏走弱'], ...COLS] : COLS
  const hasV = rows.some(r => r.verdict)
  return (
    <div className="overflow-x-auto">
      <table className="w-full text-[11px] whitespace-nowrap border-separate" style={{ borderSpacing: '3px 3px' }}>
        <thead><tr className="text-[10px] text-text-muted">
          <th />{hasV && <th className="font-normal text-left px-1">综合(插件)</th>}{cols.map(([id, label]) => <th key={id} className="font-normal px-1" title={(notes[id]?.lines || []).join('\n')}>{label}
            {notes[id]?.short && <div className="text-[9px] opacity-80">{notes[id].short}</div>}</th>)}
        </tr></thead>
        <tbody>{rows.map(r => {
          const L = Object.fromEntries(r.lights.map(x => [x.id, x]))
          return (
            <tr key={r.code}>
              <td className="pr-2">
                <button onClick={() => onPick(r)} className="text-text hover:text-text-bright cursor-pointer">{r.name}</button>
                {r.scope !== '人气' && <span className="ml-1 text-[9.5px] px-1 rounded border border-border text-text-muted">{r.scope}</span>}
              </td>
              {hasV && <td className="px-1"><VerdictChip v={r.verdict} /></td>}
              {cols.map(([id]) => {
                const x = L[id]
                return <td key={id} className="text-center rounded px-1.5 py-1 text-[10.5px]" style={LV[!x ? 'off' : x.level !== 'off' && notes[id]?.weak ? 'weak' : x.level]} title={x ? `${x.label}: ${x.text}` : '没取到数据'}>
                  {!x ? '—' : x.level === 'off' ? '·' : x.text.replace(/^最猛 5 天日均 |^今天跌破, 量是前 5 日 |^5 天 /, '').replace(/ 起 .*/, '')}
                </td>
              })}
            </tr>
          )
        })}</tbody>
      </table>
    </div>
  )
}

const Names = ({ rows, onPick, right }) => rows.length ? (
  <div className="grid gap-x-4 sm:grid-cols-2">{rows.map(r => (
    <button key={r.code} onClick={() => onPick(r)} className="flex items-center gap-2 py-1 text-[11px] text-left cursor-pointer hover:bg-surface-3 rounded px-1">
      <span className="w-[64px] truncate text-text">{r.name}</span>{right(r)}
    </button>
  ))}</div>
) : <div className="text-[11px] text-text-muted py-1">今天没有</div>

export default function RuleBoard() {
  const [d, setD] = useState(null)
  const [err, setErr] = useState('')
  const [pick, setPick] = useState(null)
  useEffect(() => {
    let alive = true
    const load = () => fetchJSON('/api/watch/rules').then(x => { if (alive) { setD(x); setErr('') } }).catch(e => alive && setErr(e.message))
    load()
    const t = setInterval(() => document.visibilityState === 'visible' && load(), 60000)
    return () => { alive = false; clearInterval(t) }
  }, [])
  if (!d) return err ? <div className="text-[12px] text-text-muted p-4">规则监控没取到: {err}</div> : <SkeletonCard />
  const N = d.notes || {}
  const mine = d.stocks.filter(r => r.scope !== '人气'), hot = d.stocks.filter(r => r.scope === '人气')
  const missed = d.gaps.filter(g => g.share < 0.9)
  const sc = d.scan, ah = d.after_hours
  const open = r => setPick({ stock_code: r.code, stock_name: r.name, cost_price: 0, shares: 0, current_price: r.price, price_change_pct: r.pct })
  return (
    <div className="space-y-3">
      <div className="flex items-center gap-3 flex-wrap text-[10.5px] text-text-muted">
        <span className="inline-flex items-center gap-1"><span className="inline-block w-3 h-3 rounded" style={LV.on} />达到</span>
        <span className="inline-flex items-center gap-1"><span className="inline-block w-3 h-3 rounded" style={LV.near} />接近</span>
        <span>· 正常</span>
        {missed.length > 0 && <span className="text-warn">没盯全的日子: {missed.map(g => `${md(g.date)}(${p0(g.share)})`).join('、')}</span>}
        {d.errors.length > 0 && <span className="text-warn">没取到: {d.errors.join('、')}</span>}
      </div>
      <div className="grid gap-3 lg:grid-cols-2">
        {d.etf && <Card wide title="宽基 ETF 放量" sub="5 分钟成交额 ÷ 平时同一时段, 竖线是提醒线" note={N.etf}><Etf etf={d.etf} tail={d.tail} /></Card>}
        {d.styles.length > 0 && <Card title="风格" sub="最近 10 天谁涨得多" note={N.style}>{d.styles.map(s => <Style key={s.id} s={s} />)}</Card>}
        <Card title="市场水位" note={N.market}>
          {d.limits && <G name="跌停" text={`${d.limits.dt} 家`}><Meter value={d.limits.dt} max={d.limits.dt_line * 1.5} mark={d.limits.dt_line} tone={d.limits.dt >= d.limits.dt_line ? 'warn' : 'muted'} w={150} /></G>}
          {d.limits?.zbl != null && <G name="炸板率" text={`${d.limits.zbl}%`}><Meter value={d.limits.zbl} max={100} mark={d.limits.zbl_line} tone={d.limits.zbl >= d.limits.zbl_line ? 'warn' : 'muted'} w={150} /></G>}
          {d.basis.map(b => <G key={b.name} name={`${b.name}期货`} text={`${b.value < 0 ? '贴水' : '升水'} ${Math.abs(b.value * 100).toFixed(1)}%`}>
            <Track pos={(b.value - b.lo) / (b.hi - b.lo || 1)} left="贴水最深" right="最浅" tone={b.pct <= 0.1 ? 'warn' : undefined} w={86} /></G>)}
          {d.year_end && <G name="年末结账窗口" text={`剩 ${d.year_end.left} 天`}><Track pos={d.year_end.pos} left="11-15" right="12-31" tone="warn" w={86} /></G>}
          {d.crowd?.top.length > 0 && <div className="mt-2 pt-2 border-t border-border-subtle">
            <div className="text-[10.5px] text-text-muted mb-1">成交占比处在自己高位的行业({md(d.crowd.date)}, 历史 {d.crowd.days} 天)</div>
            {d.crowd.top.map(c => <G key={c.board} name={c.board} text={`占 ${c.share.toFixed(1)}%`}><Meter value={c.pct - 0.8} max={0.2} mark={0.15} tone={c.pct >= 0.95 ? 'warn' : 'muted'} w={150} /></G>)}
          </div>}
        </Card>
        <Card wide title="我的票" sub="持仓、观察池、交易计划">{mine.length ? <Matrix held rows={mine} notes={N} onPick={open} /> : <div className="text-[11px] text-text-muted">还没有</div>}</Card>
        {hot.length > 0 && <Card wide title="人气榜前 20" sub="同样的灯, 亮得越多说明越热" note={N.hot}><Matrix rows={hot} notes={N} onPick={open} /></Card>}
        {sc && <Card title="离严重异动线不到 15%" sub={`${md(sc.date)} 收盘, 扫 ${sc.got} 只`} note={N.redline}>
          <Names rows={sc.redline} onPick={open} right={r => <><Meter value={0.15 - Math.max(0, r.room)} max={0.15} tone="warn" w={80} />
            <span className="ml-auto font-mono text-warn">{r.hit ? '已触发' : `还差${(r.room * 100).toFixed(0)}%`}{r.huge ? ' 天量' : ''}</span></>} /></Card>}
        {sc && <Card title="涨得快但很少封板" sub="20 日涨超 60%, 多次冲高没封住" note={N.stuck}>
          <Names rows={sc.stuck} onPick={open} right={r => <><Meter value={r.run20} max={1.5} mark={0.6} tone="warn" w={80} />
            <span className="ml-auto font-mono text-text-dim">{p0(r.run20)} 冲{r.touch}次</span></>} /></Card>}
        {ah && <Card wide title="盘后大单" sub={`${md(ah.date)} 15:05~15:30 按收盘价成交, 占全天比例高的, 分不出买卖方向`} note={N.after_hours}>
          <Names rows={ah.top} onPick={open} right={r => <><Meter value={r.ratio} max={0.15} mark={ah.line} tone="accent" w={70} />
            <span className="font-mono text-text">{(r.ratio * 100).toFixed(1)}%</span><span className="font-mono text-text-dim">{yi(r.amount)}</span>
            {r.pos60 != null && <span className="ml-auto"><Track pos={r.pos60} left="60日低" right="高" w={44} /></span>}</>} /></Card>}
      </div>
      {pick && <StockKlineModal holding={pick} onClose={() => setPick(null)} />}
    </div>
  )
}
