import { Meter } from './Gauges'

// 分析插件给这只票的合并读数(services/analyzers.py verdicts)。没装插件或不在范围里就什么都不画。
const TONE = { pos: 'text-bear-bright border-bear/50', neg: 'text-bull-bright border-bull/50', warn: 'text-warn border-warn/50', accent: 'text-accent border-accent/50' }

export default function VerdictChip({ v, risk = true }) {
  if (!v) return null
  const r = v.risk
  return (
    <span className="inline-flex items-center gap-1.5 whitespace-nowrap align-middle" title={`${v.source ? `${v.source}: ` : ''}${v.detail || ''}`}>
      <span className={`text-[10.5px] border rounded px-1 ${TONE[v.tone] || 'text-text-dim border-border'}`}>{v.label}</span>
      {risk && r && <span className="inline-flex items-center gap-1 text-[10.5px] text-text-dim">{r.label}
        <Meter value={r.value} max={0.3} mark={r.base} tone={r.tone === 'neg' ? 'warn' : 'muted'} w={44} />
        <span className={`font-mono ${r.tone === 'neg' ? 'text-warn' : ''}`}>{r.text}</span></span>}
    </span>
  )
}
