import { useState, useEffect } from 'react'
import { fetchJSON } from '../hooks/useApi'
import { MiniMarkdown } from './askShared'
import { priceColor } from '../helpers'

// 盯盘员(services/watcher.py): 顶栏一个按钮, 点开是盖在内容上的面板, 不占内容区。
// 按钮上的数字 = 没看过的发现; 有需留意(warn)的没看过就高亮; 自检有异常(services/watch_health.py)加红点。
// 每条发现只显示标题和一句结论(summary), 明细(body)与查到的原因(services/watch_dig.py)点开才展开。
const TAG = {
  fresh_buy: '新买入', risk_hits: '排雷', tail_pull: '尾盘', sealed_close: '封板', unlock_soon: '解禁',
  fund_est_miss: '基金估值', fund_drop: '基金跌幅', books_drift: '对账', jgd_review: '交割单', redline: '异动红线', etf_burst: 'ETF爆量', market_ebb: '盘面情绪', note_check: '结论核对', key_monitor: '重点监控', scheduled: '预约', notice: '公告', vwap_break: '均价线', spike: '孤立急拉', rule_hot: '涨幅过大', loss_weak: '浮亏走弱', style: '风格', after_hours: '盘后大单',
}
const HZ = [['30', '30 分钟'], ['close', '当天收盘'], ['d1', '次日'], ['d5', '5 日']]
const STAT_HZ = HZ.slice(1)        // 统计表不列 30 分钟: 只有盘中几类提醒有, 样本太少
const pct = (v) => (v == null ? '—' : `${v > 0 ? '+' : ''}${v.toFixed(2)}%`)
const SEEN_KEY = 'watch_seen_ids'
const digging = (f) => f.dig_status === 'queued' || f.dig_status === 'running'
const canDig = (f) => f.diggable && ['', 'skipped', 'failed', 'interrupted'].includes(f.dig_status || '')
// 提醒上可执行的操作(services/watcher.act); 点了才写账本
const ACTION = { import_trades: '导入这几笔', sync_cash: '按券商同步现金', apply_jgd: '按交割单写入' }
const firstLine = (s) => (s || '').split('\n').find(l => l.trim()) || ''
const plain = (s) => s.replace(/\*\*|__|`|^#+\s*/g, '').replace(/^结论[:：]\s*/, '').replace(/\[(实测|联网)[^\]]*\]/g, '')

function readSeen() {
  try { return new Set(JSON.parse(localStorage.getItem(SEEN_KEY) || '[]')) } catch { return new Set() }
}

function Finding({ f, onDig, onDismiss, onRestore, onDone }) {
  const [detail, setDetail] = useState(false)
  const [acting, setActing] = useState(false)
  const action = !f.dismissed && ACTION[f.evidence?.action]
  const runAction = () => {
    setActing(true)
    fetchJSON(`/api/watch/findings/${f.id}/act`, { method: 'POST' })
      .then(d => onDone(d.message || '完成'))
      .catch(e => onDone(`没做成: ${e.message}`))
      .finally(() => setActing(false))
  }
  const [why, setWhy] = useState(false)
  const watch = f.title.startsWith('观察池 ')
  const title = watch ? f.title.slice(4) : f.title
  const summary = f.summary || firstLine(f.body)
  const rest = f.summary ? f.body : (f.body || '').split('\n').slice(1).join('\n')
  return (
    <div className={`px-3 py-2.5 border-b border-border-subtle last:border-b-0 ${f.dismissed ? 'opacity-60' : ''}`}>
      <div className="flex items-center gap-1.5">
        <span className={`w-1.5 h-1.5 rounded-full shrink-0 ${f.level === 'warn' ? 'bg-accent' : 'bg-text-muted'}`} />
        <span className="text-[10px] px-1.5 rounded border border-border text-text-muted shrink-0">{TAG[f.detector] || f.detector}</span>
        {watch && <span className="text-[10px] px-1.5 rounded border border-border text-text-muted shrink-0">观察池</span>}
        <span className="text-[12.5px] font-medium text-text-bright truncate">{title}</span>
        <span className="flex-1" />
        {!f.dismissed && canDig(f) && (
          <button onClick={() => onDig(f.id)} title="派一个子 agent 查这条提醒背后的原因, 查不出就不显示"
            className="text-[10.5px] text-text-muted hover:text-text cursor-pointer shrink-0">查原因</button>
        )}
        {f.dismissed
          ? <button onClick={() => onRestore(f.id)} className="text-[10.5px] text-text-muted hover:text-text cursor-pointer shrink-0 ml-2">放回</button>
          : <button onClick={() => onDismiss(f.id)} className="text-[10.5px] text-text-muted hover:text-text cursor-pointer shrink-0 ml-2">收起</button>}
      </div>
      {summary && <div className="text-[12px] text-text mt-1 pl-3">{summary}</div>}
      <div className="pl-3 mt-1 flex items-center gap-3 text-[10.5px] text-text-muted">
        {rest && <button onClick={() => setDetail(v => !v)} className="hover:text-text cursor-pointer">{detail ? '收起明细' : '明细'}</button>}
        {action && (
          <button onClick={runAction} disabled={acting}
            className="text-accent hover:underline cursor-pointer disabled:text-text-muted disabled:no-underline disabled:cursor-default">
            {acting ? '处理中' : action}
          </button>
        )}
        {digging(f) && <span className="flex items-center gap-1"><span className="w-1.5 h-1.5 rounded-full bg-accent animate-pulse" />正在查原因</span>}
      </div>
      {detail && rest && <div className="pl-3 mt-1 text-[11.5px] text-text-dim whitespace-pre-line">{rest}</div>}
      <AfterLine o={f.outcome} />
      {f.dig_status === 'done' && f.dig_result && (
        <div className="ml-3 mt-1.5 pl-2 border-l-2 border-accent/40">
          <button onClick={() => setWhy(v => !v)} className="text-left text-[11.5px] text-text-dim hover:text-text cursor-pointer">
            <span className="text-accent mr-1">查到的原因</span>
            {!why && <span className="line-clamp-2">{plain(firstLine(f.dig_result))}</span>}
          </button>
          {why && <div className="text-[11.5px] mt-0.5"><MiniMarkdown text={f.dig_result} /></div>}
        </div>
      )}
    </div>
  )
}

// 这条提醒之后的涨跌(services/watch_outcome.py, 收盘后补); 悬停看相对大盘
function AfterLine({ o }) {
  const hs = HZ.filter(([k]) => o?.returns?.[k])
  if (!hs.length) return null
  return (
    <div className="pl-3 mt-1 text-[10.5px] text-text-muted flex flex-wrap gap-x-2.5">
      <span>{o.target === 'MKT' ? '之后大盘' : '之后'}</span>
      {hs.map(([k, lab]) => {
        const r = o.returns[k]
        return (
          <span key={k} title={r.excess != null ? `同期相对大盘 ${pct(r.excess)}` : undefined}>
            {lab} <span className={`font-mono ${priceColor(r.ret)}`}>{pct(r.ret)}</span>
          </span>
        )
      })}
    </div>
  )
}

// 各类提醒之后, 个股比同期大盘多涨或少涨多少(平均); 盘面情绪这类本身就是大盘, 列大盘自己的涨跌
function OutcomeStats({ d }) {
  if (!d) return <div className="mt-1 text-[11px] text-text-muted">加载中</div>
  if (!d.detectors.length) return <div className="mt-1 text-[11px] text-text-muted">还没有记下的提醒走势, 收盘后补</div>
  const cell = (h, market) => {
    const v = h && (market ? h.mean : h.excess_mean)
    if (v == null) return <span className="text-text-muted">—</span>
    return (
      <span className={`font-mono ${priceColor(v)}`}
        title={`${h.n} 条 · 自身涨跌均值 ${pct(h.mean)} · 中位 ${pct(h.median)} · 上涨占比 ${h.up}%`}>{pct(v)}</span>
    )
  }
  const b = d.baseline || {}
  return (
    <div className="mt-1.5">
      <table className="w-full text-[11px] text-text-dim">
        <thead><tr className="text-text-muted text-left">
          <th className="font-normal py-0.5 pr-2">提醒</th><th className="font-normal pr-2 text-right">条数</th>
          {STAT_HZ.map(([k, lab]) => <th key={k} className="font-normal pr-2 text-right">{lab}</th>)}
        </tr></thead>
        <tbody>
          {d.detectors.map(x => (
            <tr key={x.detector} className={x.n < 10 ? 'text-text-muted' : ''}>
              <td className="py-0.5 pr-2 whitespace-nowrap">{TAG[x.detector] || x.label}{x.market && ' (大盘)'}</td>
              <td className="pr-2 font-mono text-right">{x.n}</td>
              {STAT_HZ.map(([k]) => <td key={k} className="pr-2 text-right">{cell(x.horizons[k], x.market)}</td>)}
            </tr>
          ))}
        </tbody>
      </table>
      <div className="mt-1 text-[10.5px] text-text-muted">
        数字是比同期大盘多涨(+)或少涨(−)的平均; 不足 10 条的灰显。同期大盘本身: 次日 {pct(b.d1?.mean)}, 5 日 {pct(b.d5?.mean)}。
      </div>
    </div>
  )
}

export default function WatchFindings() {
  const [items, setItems] = useState([])
  const [health, setHealth] = useState(null)
  const [open, setOpen] = useState(false)
  const [showFolded, setShowFolded] = useState(false)
  const [flash, setFlash] = useState('')          // 最近一次操作的结果; 原提醒可能随之收起, 所以放在面板顶部
  const [rerun, setRerun] = useState({})          // detector -> 'running' | 结果说明
  const [showStats, setShowStats] = useState(false)
  const [stats, setStats] = useState(null)
  const [seen, setSeen] = useState(readSeen)

  const load = () => {
    fetchJSON('/api/watch/findings?include_dismissed=true').then(d => setItems(d.items || [])).catch(() => {})
    fetchJSON('/api/watch/health').then(setHealth).catch(() => {})
  }
  const active = items.filter(x => !x.dismissed)
  const folded = items.filter(x => x.dismissed)
  const busy = active.some(digging)
  useEffect(() => {
    load()
    const t = setInterval(load, (busy ? 15 : 5 * 60) * 1000)   // 有在查的就勤一点拉
    return () => clearInterval(t)
  }, [busy])

  // 打开面板 = 当前这些都看过了
  useEffect(() => {
    if (!open || !items.length) return
    const s = new Set([...seen, ...active.map(x => x.id)])
    setSeen(s)
    try { localStorage.setItem(SEEN_KEY, JSON.stringify([...s].slice(-300))) } catch { /* 存不下就算了 */ }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open, items])

  useEffect(() => {
    if (!open) return
    const onKey = (e) => { if (e.key === 'Escape') setOpen(false) }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [open])

  const dismiss = (id) => {
    setItems(xs => xs.map(x => x.id === id ? { ...x, dismissed: true } : x))
    fetchJSON(`/api/watch/findings/${id}/dismiss`, { method: 'POST' }).catch(load)
  }
  const restore = (id) => {
    setItems(xs => xs.map(x => x.id === id ? { ...x, dismissed: false } : x))
    fetchJSON(`/api/watch/findings/${id}/undismiss`, { method: 'POST' }).catch(load)
  }
  const runAgain = (det) => {
    setRerun(r => ({ ...r, [det]: 'running' }))
    fetchJSON(`/api/watch/run/${det}`, { method: 'POST' })
      .then(d => setRerun(r => ({ ...r, [det]: d.outcome === 'ok' ? '重跑成功' : `重跑仍未成功: ${d.note || d.outcome}` })))
      .catch(e => setRerun(r => ({ ...r, [det]: `重跑请求失败: ${e.message}` })))
      .finally(load)
  }
  const dig = (id) => {
    setItems(xs => xs.map(x => x.id === id ? { ...x, dig_status: 'queued' } : x))
    fetchJSON(`/api/watch/findings/${id}/dig`, { method: 'POST' }).then(load).catch(load)
  }

  const problems = health?.problems || []
  const unseen = active.filter(x => !seen.has(x.id))
  const hot = unseen.some(x => x.level === 'warn')

  return (
    <>
      <button onClick={() => setOpen(v => !v)} title="盯盘员: 持仓与观察池的提醒"
        className={`relative px-3 py-1 rounded-md border transition-colors cursor-pointer ${
          hot ? 'border-accent/50 text-accent bg-accent/10' : 'border-border text-text-dim hover:text-text hover:border-text-muted'}`}>
        盯盘员{active.length > 0 && <span className="ml-1 font-mono">{unseen.length || active.length}</span>}
        {problems.length > 0 && <span className="absolute -top-1 -right-1 w-2 h-2 rounded-full bg-bear" />}
      </button>
      {open && (
        <>
          <div className="fixed inset-0 z-[140]" onClick={() => setOpen(false)} />
          <div className="fixed right-3 top-12 z-[150] w-[min(580px,94vw)] max-h-[75vh] overflow-y-auto rounded-xl border border-border bg-surface-2 shadow-2xl"
            style={{ animation: 'fade-up 0.2s ease-out' }}>
            <div className="sticky top-0 bg-surface-2 px-3 py-2 border-b border-border flex items-baseline gap-2">
              <span className="text-[13px] font-semibold text-text-bright">盯盘员</span>
              <span className="text-[10.5px] text-text-muted">今天 {active.length} 条 · 只陈述事实与历史同类, 买卖你定</span>
              <span className="flex-1" />
              <button onClick={() => setOpen(false)} className="text-text-dim hover:text-text text-[16px] leading-none">×</button>
            </div>
            {flash && (
              <div className="px-3 py-1.5 border-b border-border-subtle text-[11.5px] text-text flex items-baseline gap-2">
                <span className="flex-1">{flash}</span>
                <button onClick={() => setFlash('')} className="text-[10.5px] text-text-muted hover:text-text cursor-pointer">知道了</button>
              </div>
            )}
            {problems.length > 0 && (
              <div className="px-3 py-2 bg-bear/8 border-b border-bear/30">
                <div className="text-[11.5px] text-text">自检: {problems.length} 项检查今天没正常运行, 结果不可信</div>
                {problems.map((p, i) => (
                  <div key={i} className="text-[11px] text-text-dim mt-0.5 flex items-baseline gap-2">
                    <span className="flex-1"><span className="text-text-muted">{p.who}: </span>{p.text}
                      {p.detector && rerun[p.detector] && rerun[p.detector] !== 'running' && <span className="block text-text-muted">{rerun[p.detector]}</span>}
                    </span>
                    {p.detector && (
                      <button onClick={() => runAgain(p.detector)} disabled={rerun[p.detector] === 'running'}
                        className="text-[10.5px] text-accent hover:underline cursor-pointer shrink-0 disabled:text-text-muted disabled:no-underline disabled:cursor-default">
                        {rerun[p.detector] === 'running' ? '重跑中' : '重跑'}
                      </button>
                    )}
                  </div>
                ))}
              </div>
            )}
            {active.length === 0
              ? <div className="px-3 py-4 text-[11.5px] text-text-muted">{folded.length ? '今天的提醒都收起了' : '今天还没有提醒'}</div>
              : active.map(f => <Finding key={f.id} f={f} onDig={dig} onDismiss={dismiss} onDone={(m) => { setFlash(m); load() }} />)}
            {folded.length > 0 && (
              <>
                <button onClick={() => setShowFolded(v => !v)}
                  className="w-full text-left px-3 py-1.5 text-[10.5px] text-text-muted hover:text-text cursor-pointer border-t border-border-subtle">
                  已收起 {folded.length} 条 · {showFolded ? '隐藏' : '显示'}
                </button>
                {showFolded && folded.map(f => <Finding key={f.id} f={f} onDig={dig} onRestore={restore} />)}
              </>
            )}
            <div className="px-3 py-2 border-t border-border">
              <button onClick={() => {
                if (!showStats) fetchJSON('/api/watch/outcomes').then(setStats).catch(() => setStats({ detectors: [] }))
                setShowStats(v => !v)
              }} className="text-[10.5px] text-text-muted hover:text-text cursor-pointer">
                各类提醒之后相对大盘 {showStats ? '收起' : '展开'}
              </button>
              {showStats && <OutcomeStats d={stats} />}
            </div>
          </div>
        </>
      )}
    </>
  )
}
