import { useState } from 'react'
import { Viz } from './Gauges'

// 分析插件(licai.analyzers)的通用渲染 —— 只认 services/analyzers.py 约定的展示结构:
// headline / items / timeline / state_text / pending_note / footnote。没装插件时 results 为空, 什么也不画。

const TONE = {
  pos: 'var(--color-bear-bright)',     // A 股口径: 正 = 红
  neg: 'var(--color-bull-bright)',     // 负 = 绿
  accent: 'var(--color-accent)',
  warn: 'var(--color-warn)',
  muted: 'var(--color-text-muted)',
}
const toneColor = (t) => TONE[t] || 'var(--color-text)'

// 头部小标签(与恐慌/机构并列)
export function AnalyzerChips({ results }) {
  return (results || []).filter(r => r.available && (r.chips || r.headline)).flatMap(r =>
    (r.chips || [r.headline]).map((h, i) => (
      <span key={`${r.analyzer}-${i}`} className="text-[10.5px] font-mono px-1.5 py-0.5 rounded"
        style={{ border: '1px solid var(--color-border-med)' }} title={h.title}>
        {h.label} <span style={{ color: toneColor(h.tone) }}>{h.value}</span>
      </span>
    )))
}

// 结论区: 一句话 + 几个数, 每个数写清楚平时是多少
function Lead({ d }) {
  return (
    <div className="mt-1.5">
      <div className="flex items-center gap-x-3 gap-y-1 flex-wrap">
        <span className="text-[14px] font-semibold px-2 py-0.5 rounded" style={{ border: `1px solid ${toneColor(d.tone)}`, color: toneColor(d.tone) }}>{d.label}</span>
        <span className="text-[13px] text-text-bright">{d.text}</span>
        {d.why && <span className="text-text-dim">{d.why}</span>}
      </div>
      {d.facts?.length > 0 && <>
        {d.facts_title && <div className="mt-2 text-text-dim">{d.facts_title}</div>}
        <div className="mt-1 grid gap-2 sm:grid-cols-3">
          {d.facts.map(f => (
            <div key={f.name} className="bg-surface-2 rounded px-2.5 py-2 min-w-0">
              <div className="text-text-dim">{f.name}</div>
              <div className="text-[15px] font-semibold mt-0.5" style={{ color: f.tone === 'warn' ? toneColor('warn') : 'var(--color-text-bright)' }}>{f.text}</div>
              {f.value != null && (
                <div className="relative h-1.5 rounded mt-1.5" style={{ background: 'var(--color-surface-raise)' }}>
                  <span className="absolute inset-y-0 left-0 rounded" style={{ width: `${Math.min(100, f.value / f.max * 100)}%`, background: f.tone === 'warn' ? toneColor('warn') : 'var(--color-text-dim)' }} />
                  {f.base != null && <span className="absolute -inset-y-0.5 w-0.5" title="平时" style={{ left: `${Math.min(100, f.base / f.max * 100)}%`, background: 'var(--color-text-bright)' }} />}
                </div>
              )}
              {f.sub && <div className="text-[10.5px] text-text-dim mt-1">{f.sub}</div>}
            </div>
          ))}
        </div>
      </>}
    </div>
  )
}

// 图下方的说明条: 每个条目默认一行(标题 + 徽标 + 一句话 summary; 没给 summary 就显示前 3 个数), 点开看说明与全部统计; 脚注收在「说明」里
export function AnalyzerPanel({ results }) {
  const [openTl, setOpenTl] = useState(false)
  const [open, setOpen] = useState({})           // `${analyzer}-${i}` → 展开
  const [openNote, setOpenNote] = useState(false)
  const [openMore, setOpenMore] = useState({})
  const list = (results || []).filter(r => r.available)
  if (!list.length) return null
  const toggle = (k) => setOpen(o => ({ ...o, [k]: !o[k] }))
  return list.map(r => {
    const full = !r.lead || !!openMore[r.analyzer]      // 有结论时, 其余收进「更多依据」
    return (
    <div key={r.analyzer} className="mt-2 bg-surface-3 rounded-md px-3 py-2 text-[11px]">
      <div className="flex items-center gap-x-4 gap-y-1 flex-wrap">
        <span className="text-text-bright font-semibold text-[11.5px]">{r.display_name}</span>
        {full && r.state_viz?.length > 0 && <span className="flex gap-x-4 gap-y-1 flex-wrap items-center" title={r.state_text}><Viz list={r.state_viz} /></span>}
        {full && !r.state_viz?.length && r.state_text && <span className="text-text-dim text-[10.5px]">{r.state_text}</span>}
        {full && r.footnote && (
          <button onClick={() => setOpenNote(v => !v)} className="ml-auto text-text-muted hover:text-text text-[10px] cursor-pointer">
            {openNote ? '收起说明' : '说明'}
          </button>
        )}
      </div>
      {r.pending_note && <div className="text-text-muted text-[10.5px] mt-0.5">{r.pending_note}</div>}

      {r.lead && <Lead d={r.lead} />}
      {r.lead && (
        <button onClick={() => setOpenMore(o => ({ ...o, [r.analyzer]: !o[r.analyzer] }))} className="mt-2 text-text-dim hover:text-text cursor-pointer">
          {full ? '▾ 收起依据' : `▸ 更多依据 ${(r.items || []).length} 项`}
        </button>
      )}
      {!full ? null : (r.items || []).length === 0
        ? <div className="text-text-dim mt-1">未命中已校准的形态</div>
        : r.items.map((it, i) => {
          const k = `${r.analyzer}-${i}`
          const on = !!open[k]
          const stats = it.stats || []
          const viz = it.viz?.length > 0
          return (
            <div key={i} className="mt-1">
              <button onClick={() => toggle(k)} className="w-full text-left flex items-center gap-2 cursor-pointer min-w-0" title={on ? '' : (it.summary || it.desc)}>
                <span className="text-text-muted text-[9px] shrink-0">{on ? '▾' : '▸'}</span>
                <span className={`text-text-bright shrink-0 ${viz ? 'w-[88px]' : ''}`}>{it.title}</span>
                {it.badge && (
                  <span className={`text-[10px] px-1 rounded shrink-0 text-center ${viz ? 'w-[76px]' : ''}`}
                    style={{ border: `1px solid ${toneColor(it.badge_tone)}`, color: toneColor(it.badge_tone) }}>{it.badge}</span>
                )}
                {viz && <span className="flex gap-x-5 gap-y-1 flex-wrap items-center min-w-0"><Viz list={it.viz} /></span>}
                {!viz && it.summary && <span className="text-text min-w-0 leading-snug">{it.summary}</span>}
                {!on && !viz && !it.summary && (
                  <span className="font-mono text-[10.5px] text-text-dim truncate min-w-0">
                    {stats.slice(0, 3).map(([sk, v, t], j) => (
                      <span key={sk} className={j ? 'ml-3' : ''}>{sk} <span style={{ color: toneColor(t) }}>{v}</span></span>
                    ))}
                  </span>
                )}
              </button>
              {on && (
                <div className="pl-4">
                  {viz && it.summary && <div className="text-text mt-0.5 leading-snug">{it.summary}</div>}
                  {it.desc && <div className="text-text-muted text-[10.5px] mt-0.5 leading-snug">{it.desc}</div>}
                  <div className="flex gap-x-3 gap-y-0.5 flex-wrap font-mono text-[10.5px] mt-0.5">
                    {stats.map(([sk, v, t]) => (
                      <span key={sk} className="text-text-dim">{sk} <span style={{ color: toneColor(t) }}>{v}</span></span>
                    ))}
                  </div>
                </div>
              )}
            </div>
          )
        })}

      {full && (r.timeline || []).length > 0 && (
        <div className="mt-1">
          <button onClick={() => setOpenTl(o => !o)} className="text-text-dim hover:text-text text-[10.5px] cursor-pointer">
            {openTl ? '▾' : '▸'} 近期出现过 {r.timeline.length} 次
          </button>
          {openTl && (
            <div className="flex gap-1.5 flex-wrap mt-1 font-mono text-[10.5px]">
              {[...r.timeline].reverse().map(e => (
                <span key={e.date} className="px-1.5 rounded bg-surface-2">
                  <span className="text-text-muted">{e.date.slice(5)}</span>{' '}
                  {e.labels.map((l, j) => <span key={j} style={{ color: toneColor(e.tones?.[j]) }}>{l}{j < e.labels.length - 1 ? '·' : ''}</span>)}
                </span>
              ))}
            </div>
          )}
        </div>
      )}
      {full && r.footnote && openNote && <div className="text-text-muted text-[10px] mt-1.5 leading-snug">{r.footnote}</div>}
    </div>
    )
  })
}
