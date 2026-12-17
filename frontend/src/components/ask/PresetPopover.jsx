import { useEffect, useRef, useState } from 'react'
import { SCENES } from './presets'

// 「常用」浮层: 我的收藏 + 按场景分组的预设问题。点一条填进输入框, 星标加入或移出收藏。
export function PresetPopover({ favorites, onToggleFav, onPick, current, onClose }) {
  const [tab, setTab] = useState(favorites.length ? 'fav' : SCENES[0].key)
  const ref = useRef(null)
  useEffect(() => {
    const off = (e) => { if (ref.current && !ref.current.contains(e.target)) onClose() }
    const esc = (e) => { if (e.key === 'Escape') onClose() }
    document.addEventListener('mousedown', off)
    document.addEventListener('keydown', esc)
    return () => { document.removeEventListener('mousedown', off); document.removeEventListener('keydown', esc) }
  }, [onClose])
  const items = tab === 'fav' ? favorites : (SCENES.find(s => s.key === tab)?.items || [])
  const cur = (current || '').trim()
  const tabs = [{ key: 'fav', label: `收藏 ${favorites.length}` }, ...SCENES]
  return (
    <div ref={ref} className="absolute bottom-full left-0 mb-2 w-[min(520px,90vw)] rounded-lg border border-border-med bg-surface-2 shadow-lg z-20">
      <div className="flex gap-3 px-3 pt-2 border-b border-border-subtle">
        {tabs.map(t => (
          <button key={t.key} onClick={() => setTab(t.key)}
            className={`text-[11px] pb-1.5 -mb-px border-b ${tab === t.key ? 'text-accent border-accent' : 'text-text-dim border-transparent hover:text-text'}`}>
            {t.label}
          </button>
        ))}
      </div>
      <ul className="max-h-64 overflow-y-auto py-1">
        {items.length === 0 && (
          <li className="px-3 py-2 text-[11px] text-text-muted">还没有收藏。点问题右边的星标收藏, 或者把输入框里的问题收藏起来。</li>
        )}
        {items.map((text, i) => {
          const fav = favorites.includes(text)
          return (
            <li key={i} className="group flex items-center gap-2 px-3 py-1.5 hover:bg-surface-3">
              <button onClick={() => onPick(text)} className="flex-1 min-w-0 text-left text-[12px] text-text-dim group-hover:text-text truncate">{text}</button>
              <button onClick={() => onToggleFav(text)} title={fav ? '移出收藏' : '加入收藏'}
                className={`shrink-0 text-[13px] leading-none ${fav ? 'text-accent' : 'text-text-muted opacity-0 group-hover:opacity-100 hover:text-accent'}`}>
                {fav ? '★' : '☆'}
              </button>
            </li>
          )
        })}
      </ul>
      {tab === 'fav' && cur && !favorites.includes(cur) && (
        <div className="px-3 py-2 border-t border-border-subtle">
          <button onClick={() => onToggleFav(cur)} className="text-[11px] text-accent hover:underline truncate max-w-full">
            收藏输入框里的问题: {cur.length > 30 ? cur.slice(0, 30) + '…' : cur}
          </button>
        </div>
      )}
      <div className="px-3 py-1.5 border-t border-border-subtle text-[10px] text-text-muted">输入框里打 / 可快速调出 · 「票名」会被选中, 直接输入替换</div>
    </div>
  )
}

// 斜杠指令菜单: 输入 /关键词 时浮在输入框上方, 上下键选择, Enter 或 Tab 填入, Esc 关闭
export function SlashMenu({ items, active, onPick }) {
  if (!items || items.length === 0) {
    return (
      <div className="absolute bottom-full left-0 mb-2 w-[min(520px,90vw)] rounded-lg border border-border-med bg-surface-2 shadow-lg z-20 px-3 py-2 text-[11px] text-text-muted">
        没有匹配的指令
      </div>
    )
  }
  return (
    <ul className="absolute bottom-full left-0 mb-2 w-[min(520px,90vw)] rounded-lg border border-border-med bg-surface-2 shadow-lg z-20 py-1 max-h-72 overflow-y-auto">
      {items.map((s, i) => (
        <li key={i}>
          <button onMouseDown={e => { e.preventDefault(); onPick(s.text) }}
            className={`w-full flex items-baseline gap-2 px-3 py-1.5 text-left ${i === active ? 'bg-surface-3' : 'hover:bg-surface-3'}`}>
            <span className={`shrink-0 font-mono text-[11px] ${s.cmd === '收藏' ? 'text-accent' : 'text-text'}`}>/{s.cmd}</span>
            <span className="min-w-0 truncate text-[11.5px] text-text-dim">{s.text}</span>
          </button>
        </li>
      ))}
    </ul>
  )
}
