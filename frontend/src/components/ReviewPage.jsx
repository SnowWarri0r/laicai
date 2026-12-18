import TabPage from './TabPage'

// 复盘页: 两个标签。收盘后先看盘面、定明天(盘面 → 明日), 再回头看自己的操作(我的交易)。
// deep-link: #review?t=market / #review?t=trades; 旧链接 #review?p=week 等(交易复盘的周期)落到「我的交易」。
const TABS = [
  { key: 'market', label: '盘面 → 明日' },
  { key: 'trades', label: '我的交易' },
]

export default function ReviewPage({ market, trades }) {
  return (
    <TabPage view="review" tabs={TABS} pickInitial={(q) => (q.get('p') ? 'trades' : null)}
      render={(tab) => (tab === 'market' ? market() : trades())} />
  )
}
