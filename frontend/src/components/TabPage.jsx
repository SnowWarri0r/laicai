import { useState, useEffect } from 'react'

// 带页签的整页: 页签写进 hash 的查询参数(#<view>?<param>=<key>), 可收藏、可分享。
// 其余查询参数原样保留, 交给页签里的组件自己读(如榜单的 t / s)。
// pickInitial(q) 处理旧链接等特殊情况, 返回 null 时落到第一个页签。
// className 可以是函数(按当前页签给外壳样式, 如榜单要撑满一屏、其他页签正常滚动); 不给就不包外壳。
export default function TabPage({ view, param = 't', tabs, pickInitial, render, className }) {
  const fromHash = () => {
    const q = new URLSearchParams(window.location.hash.split('?')[1] || '')
    const t = q.get(param)
    if (tabs.some(x => x.key === t)) return t
    return pickInitial?.(q) || tabs[0].key
  }
  const [tab, setTab] = useState(fromHash)
  // 已在本页时点进带页签的链接(或旧链接被改派过来), 视图不变、组件不重挂, 页签要跟着地址走
  useEffect(() => {
    const onHash = () => {
      if (window.location.hash.slice(1).split('?')[0] === view) setTab(fromHash())
    }
    window.addEventListener('hashchange', onHash)
    return () => window.removeEventListener('hashchange', onHash)
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [view])
  const pick = (k) => {
    setTab(k)
    try { window.history.replaceState(null, '', `#${view}?${param}=${k}`) } catch { /* 视图已切, 地址栏不同步无妨 */ }
  }
  const body = (
    <>
      <div className="flex gap-1 border-b border-border shrink-0">
        {tabs.map(t => (
          <button key={t.key} onClick={() => pick(t.key)}
            className={`text-[13px] px-3 py-1.5 -mb-px border-b-2 ${tab === t.key ? 'border-accent text-text-bright font-semibold' : 'border-transparent text-text-dim hover:text-text'}`}>
            {t.label}
          </button>
        ))}
      </div>
      {render(tab)}
    </>
  )
  if (!className) return body
  return <div className={typeof className === 'function' ? className(tab) : className}>{body}</div>
}
