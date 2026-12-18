import { useState, useEffect, useCallback } from 'react'
import { fetchJSON } from '../hooks/useApi'

// 交易纪律账单: 自己定的纪律清单, 逐条对照这段时间的成交(程序核对的事实), 下面挂复盘模型按规则编号写的点评。

const SRC = { library: '规则库', handbook: '手册', mine: '我的规则' }

function fmtParams(rule, checks) {
  const meta = checks?.[rule.type]
  if (!meta) return ''
  return meta.params.map(p => {
    const v = rule.params?.[p.key]
    if (v == null) return null
    const val = Array.isArray(v) ? v.join('、') : (Number.isInteger(v) ? v : +v.toFixed(2))
    return `${p.label} ${val}${p.unit}`
  }).filter(Boolean).join(' · ')
}

function Refs({ refs }) {
  if (!refs?.length) return null
  return (
    <span className="text-[10px] text-text-muted"
      title={refs.map(r => `${SRC[r.src] || r.src}${r.id ? ' ' + r.id : ''}: ${r.title}`).join('\n')}>
      出处 {refs.length}
    </span>
  )
}

function pct(v) {
  return v == null ? '–' : `${v > 0 ? '+' : ''}${v.toFixed(1)}%`
}

// 两边都有 20 日结果时比 20 日; 本期买入还没满 20 个交易日(日/周/月常见)时退到 5 日
function Outcome({ o }) {
  const b = o?.bad, k = o?.ok
  if (!b || !k) return null
  const use20 = b.n20 > 0 && k.n20 > 0
  const [nb, nk] = use20 ? [b.n20, k.n20] : [b.n5, k.n5]
  if (!nb || !nk) return null
  const [mb, mk] = use20 ? [b.mean20, k.mean20] : [b.mean5, k.mean5]
  const thin = nb < 10 || nk < 10
  const tip = use20 ? `买入后第 20 个交易日的涨跌(相对中证1000: 违反 ${pct(b.ex20)} / 遵守 ${pct(k.ex20)})。` : '买入后第 5 个交易日的涨跌, 20 日结果还没出来。'
  return (
    <div className={`text-[10.5px] tabular-nums mt-1 ${thin ? 'text-text-muted' : 'text-text-dim'}`}
      title={tip + (thin ? '有一边不到 10 次, 只当参考。' : '')}>
      之后 {use20 ? 20 : 5} 日 违反的平均 {pct(mb)}（{nb} 次）· 遵守的 {pct(mk)}（{nk} 次）
    </div>
  )
}

function RuleRow({ r, note, checks }) {
  const [open, setOpen] = useState(false)
  const hit = r.n_bad > 0
  return (
    <div className="py-2 border-b border-border-subtle last:border-b-0">
      <div className="flex items-baseline gap-2">
        <span className="text-[10px] text-text-muted tabular-nums shrink-0 w-7">{r.id}</span>
        <span className="text-[12.5px] text-text-bright">{r.title}</span>
        <Refs refs={r.refs} />
        <span className="ml-auto shrink-0 text-[11.5px] tabular-nums">
          {r.waiting ? <span className="text-text-muted">买点数据计算中</span>
            : <>
                <span className={hit ? 'text-warn' : 'text-text-dim'}>违反 {r.n_bad}</span>
                <span className="text-text-muted"> / {r.n} {r.unit}</span>
              </>}
        </span>
      </div>
      <div className="pl-9">
        <div className="text-[10.5px] text-text-muted">{fmtParams(r, checks)}</div>
        <Outcome o={r.outcome} />
        {note && <div className="text-[11.5px] text-text-dim mt-1 leading-relaxed">{note}</div>}
        {hit && (
          <button onClick={() => setOpen(!open)} className="text-[10.5px] text-accent/80 hover:text-accent mt-1">
            {open ? '收起' : r.rows.length < r.n_bad ? `看最近 ${r.rows.length} 条` : `看这 ${r.rows.length} 条`}
          </button>
        )}
        {open && (
          <div className="mt-1 space-y-0.5">
            {r.rows.map((x, i) => (
              <div key={i} className="text-[11px] text-text-dim tabular-nums flex gap-2">
                <span className="text-text-muted shrink-0">{x.date}</span>
                {x.name && <span className="shrink-0">{x.name}</span>}
                <span className="text-text-muted">{x.detail}</span>
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  )
}

export default function DisciplineLedger({ period, notes, onRulesSaved }) {
  const [rep, setRep] = useState(null)
  const [err, setErr] = useState('')
  const [editing, setEditing] = useState(false)
  const [checks, setChecks] = useState(null)

  const load = useCallback(() => {
    setErr('')
    fetchJSON(`/api/discipline/report?period=${period}`).then(setRep).catch(e => setErr(e.message))
  }, [period])
  useEffect(() => { setRep(null); load() }, [load])
  // 买点数据首次计算要一会儿, 还在算的几条过几秒再取一次
  useEffect(() => {
    if (!rep?.rules?.some(r => r.waiting)) return
    const t = setTimeout(load, 8000)
    return () => clearTimeout(t)
  }, [rep, load])
  useEffect(() => { fetchJSON('/api/discipline/rules').then(d => setChecks(d.checks)).catch(() => {}) }, [])

  const noteOf = id => (notes || []).filter(n => n.id === id).map(n => n.note).join(' ')

  if (editing) {
    return <DisciplineEditor onClose={saved => { setEditing(false); if (saved) { load(); onRulesSaved?.() } }} />
  }

  return (
    <div className="mb-3">
      <div className="flex items-baseline justify-between mb-1">
        <div className="text-[11px] text-text-muted tracking-wider">纪律账单{rep ? ` · ${rep.period_label} ${rep.n_decisions} 次决策` : ''}</div>
        <button onClick={() => setEditing(true)} className="text-[10.5px] px-2 py-0.5 rounded border border-border text-text-dim hover:text-text">编辑清单</button>
      </div>
      {err && <div className="text-[12px] text-text-dim py-2">纪律核对暂不可用: {err}</div>}
      {!err && !rep && <div className="text-[12px] text-text-muted py-2">核对中…</div>}
      {rep && rep.n_enabled === 0 && (
        <div className="text-[12px] text-text-dim py-3">
          还没有启用的纪律。点「编辑清单」从候选里勾选要遵守的几条, 数值类的(仓位上限、几板不追等)由你来填。
        </div>
      )}
      {rep && rep.rules.length > 0 && (() => {
        const hit = rep.rules.filter(r => r.n > 0 || r.waiting)
        const idle = rep.rules.filter(r => r.n === 0 && !r.waiting)
        return (
          <div className="rounded-lg border border-border-subtle px-3">
            {hit.map(r => <RuleRow key={r.id} r={r} note={noteOf(r.id)} checks={checks} />)}
            {idle.length > 0 && (
              <div className="py-2 text-[11px] text-text-muted" title={idle.map(r => `${r.id} ${r.title}`).join('\n')}>
                {rep.period_label}没有涉及: {idle.map(r => r.title).join('、')}
              </div>
            )}
          </div>
        )
      })()}
      {rep && rep.manual.length > 0 && (
        <div className="mt-2 rounded-lg border border-border-subtle px-3 py-1.5">
          <div className="text-[10px] text-text-muted tracking-wider mb-0.5">成交里核对不了的 · 由复盘点评对照</div>
          {rep.manual.map(r => (
            <div key={r.id} className="py-1 flex gap-2 items-baseline">
              <span className="text-[10px] text-text-muted tabular-nums shrink-0 w-7">{r.id}</span>
              <div className="min-w-0">
                <span className="text-[12px] text-text">{r.title}</span> <Refs refs={r.refs} />
                {noteOf(r.id) && <div className="text-[11.5px] text-text-dim leading-relaxed">{noteOf(r.id)}</div>}
              </div>
            </div>
          ))}
        </div>
      )}
      {rep && rep.pending.length > 0 && (
        <div className="text-[11px] text-warn/90 mt-2">
          {rep.pending.map(p => `${p.id} ${p.title}`).join('、')} 还没填数值, 填了才核对
        </div>
      )}
    </div>
  )
}

function DisciplineEditor({ onClose }) {
  const [data, setData] = useState(null)
  const [rules, setRules] = useState([])
  const [saving, setSaving] = useState(false)
  const [err, setErr] = useState('')

  useEffect(() => {
    fetchJSON('/api/discipline/rules').then(d => { setData(d); setRules(d.rules) }).catch(e => setErr(e.message))
  }, [])

  const patch = (i, fn) => setRules(rs => rs.map((r, j) => (j === i ? fn(r) : r)))
  const setParam = (i, key, v) => patch(i, r => ({ ...r, check: { ...r.check, params: { ...(r.check.params || {}), [key]: v } } }))

  const save = () => {
    setSaving(true); setErr('')
    const clean = rules.map(r => r.check ? {
      ...r, check: { ...r.check, params: Object.fromEntries(Object.entries(r.check.params || {})
        .filter(([, v]) => v !== '' && v != null && !(Array.isArray(v) && !v.length))
        .map(([k, v]) => [k, Array.isArray(v) ? v : Number(v)])) },
    } : r)
    fetchJSON('/api/discipline/rules', { method: 'PUT', body: JSON.stringify({ rules: clean }) })
      .then(() => onClose(true)).catch(e => setErr(e.message)).finally(() => setSaving(false))
  }

  if (!data) return <div className="text-[12px] text-text-muted py-3">{err || '读取清单…'}</div>
  const n = rules.filter(r => r.enabled).length

  return (
    <div className="mb-3">
      <div className="flex items-baseline justify-between mb-2">
        <div className="text-[11px] text-text-muted tracking-wider">纪律清单 · 已启用 {n} 条</div>
        <div className="flex gap-1.5">
          <button onClick={() => onClose(false)} className="text-[11px] px-2 py-0.5 rounded border border-border text-text-dim hover:text-text">取消</button>
          <button onClick={save} disabled={saving} className="text-[11px] px-2 py-0.5 rounded border border-accent/40 bg-accent/15 text-accent hover:bg-accent/25 disabled:opacity-50">{saving ? '保存中' : '保存'}</button>
        </div>
      </div>
      {data.source === 'default' && (
        <div className="text-[11px] text-text-muted mb-2">本机还没有纪律清单, 下面是按可核对项列的通用条目, 保存后写到本机私有目录。</div>
      )}
      {err && <div className="text-[11.5px] text-bear-bright mb-2">{err}</div>}
      <div className="rounded-lg border border-border-subtle divide-y divide-border-subtle">
        {rules.map((r, i) => {
          const meta = r.check ? data.checks[r.check.type] : null
          return (
            <div key={r.id} className={`px-3 py-2 ${r.enabled ? '' : 'opacity-60'}`}>
              <label className="flex items-baseline gap-2 cursor-pointer">
                <input type="checkbox" checked={!!r.enabled} onChange={e => patch(i, x => ({ ...x, enabled: e.target.checked }))}
                  className="accent-[var(--color-accent)] translate-y-[1px]" />
                <span className="text-[10px] text-text-muted tabular-nums w-7 shrink-0">{r.id}</span>
                <span className="text-[12.5px] text-text-bright">{r.title}</span>
                <span className="text-[10px] text-text-muted ml-auto shrink-0">{meta ? `核对: ${meta.label}` : '由复盘点评对照'}</span>
              </label>
              <div className="pl-[52px] mt-0.5">
                {r.text && <div className="text-[11px] text-text-dim leading-relaxed">{r.text}</div>}
                {meta && meta.params.length > 0 && (
                  <div className="flex flex-wrap gap-x-4 gap-y-1 mt-1.5">
                    {meta.params.map(p => p.key === 'labels' ? (
                      <div key={p.key} className="flex items-center gap-1 flex-wrap text-[11px] text-text-dim">
                        <span>{p.label}</span>
                        {data.labels.map(l => {
                          const cur = r.check.params?.labels || []
                          const on = cur.includes(l)
                          return (
                            <button key={l} onClick={() => setParam(i, 'labels', on ? cur.filter(x => x !== l) : [...cur, l])}
                              className={`px-1.5 rounded border text-[10.5px] ${on ? 'border-accent/50 bg-accent/15 text-accent' : 'border-border text-text-muted hover:text-text'}`}>{l}</button>
                          )
                        })}
                      </div>
                    ) : (
                      <label key={p.key} className="flex items-center gap-1 text-[11px] text-text-dim">
                        <span>{p.label}</span>
                        <input type="number" step="any" value={r.check.params?.[p.key] ?? ''}
                          onChange={e => setParam(i, p.key, e.target.value)}
                          className="w-14 bg-surface-3 border border-border rounded px-1 py-0.5 text-[11px] text-text-bright tabular-nums" />
                        <span>{p.unit}</span>
                      </label>
                    ))}
                  </div>
                )}
                {r.hint && <div className="text-[10.5px] text-text-muted mt-1">参考: {r.hint}</div>}
                {r.refs?.length > 0 && (
                  <div className="text-[10px] text-text-muted mt-0.5">
                    {r.refs.map((x, j) => <span key={j} className="mr-2">{SRC[x.src] || x.src}{x.id ? ` ${x.id}` : ''} {x.title}</span>)}
                  </div>
                )}
              </div>
            </div>
          )
        })}
      </div>
    </div>
  )
}
