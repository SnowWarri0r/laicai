import { useState, useEffect, useCallback, useRef } from 'react'
import { useWebSocket } from './hooks/useWebSocket'
import { api } from './hooks/useApi'
import Header from './components/Header'
import Sidebar, { NAV } from './components/Sidebar'
import Dashboard from './components/Dashboard'
import RiskBanner from './components/RiskBanner'
import StaleBundleNotice from './components/StaleBundleNotice'
import UnifiedPortfolio from './components/UnifiedPortfolio'
import Rankings from './components/Rankings'
import StockAsk from './components/StockAsk'
import MemoryPage from './components/memory/MemoryPage'
import { useMemoryBadge } from './components/memory/memoryEvents'
import { GlobalStockModal } from './components/ask/stockOpener'
import TradePlans, { PlanToast, PLAN_EVENT } from './components/TradePlans'
import Settings from './components/Settings'
import EditModal from './components/EditModal'
import TransactionHistory from './components/TransactionHistory'
// 盘面
import SentimentThermometer from './components/SentimentThermometer'
// 我的·配置建议
import EtfXray from './components/EtfXray'
import MarketPools from './components/MarketPools'
// 我的·资金现金流
import Cashflow from './components/Cashflow'
// 我的·绩效基准
import BenchmarkCompare from './components/BenchmarkCompare'
import SectorRadar from './components/SectorRadar'
import PortfolioCurve from './components/PortfolioCurve'
import PortfolioCorrelation from './components/PortfolioCorrelation'
// 我的·配置建议
import AllocationAdvisor from './components/AllocationAdvisor'
import AShareSectorGap from './components/AShareSectorGap'
// 我的·复盘
import AITradeReview from './components/AITradeReview'
import EntryReview from './components/EntryReview'
import PeriodReview from './components/PeriodReview'
import ReviewPanorama from './components/panorama/ReviewPanorama'
import ReviewPage from './components/ReviewPage'
import TabPage from './components/TabPage'
import { HolidayContext, MarketPanorama } from './components/MarketPanorama'

// 合法 view key。setView 与 hash 初始化共用 —— 只在初始化校验的话,
// 运行时传入非法 key(历史上有已删视图的残留调用)会让内容区渲染成空白。
// 直接从侧栏 NAV 派生, 不再手抄一份: 两份列表漂移时两个方向都是静默失败
// (NAV 多一个 → 点了跳回持仓; 这边多一个 → 一个谁也点不到的页), 都不报错。
const VIEWS = NAV.flatMap(s => s.items.map(i => i.key))
const normalizeView = (v) => (VIEWS.includes(v) ? v : 'portfolio')

const MARKET_TABS = [
  { key: 'mood', label: '情绪·涨停' },
  { key: 'rank', label: '榜单' },
]
const RETIRED_MARKET = ['open', 'sector', 'rankings', 'pools', 'capital', 'macro', 'news']

// hash → view。初始化和 hashchange(前进/后退键) 共用这一份, 两处各写一份必然漂移。
// 支持 #view?k=v 形式的 deep-link(子参数由各组件自行读取)。
function resolveHash() {
  const raw = (window.location.hash || '').slice(1)
  const h = raw.split('?')[0]
  // 退役的市场页(开盘·情绪 / 板块 / 榜单 / 大盘·股池 / 资金·机构 / 宏观 / 资讯)并成了一页「盘面」。
  // 旧链接改派过去: 榜单带着原来的查询参数(t / s 由榜单自己读)落到榜单页签, 其余落到情绪·涨停页签。
  if (RETIRED_MARKET.includes(h)) {
    const q = new URLSearchParams(raw.split('?')[1] || '')
    const rank = h === 'rankings' && q.get('t') !== 'pools'
    q.set('tab', rank ? 'rank' : 'mood')
    if (!rank) q.delete('t')
    try { window.location.hash = `market?${q}` } catch { /* 忽略, 视图已经切对了 */ }
    return normalizeView('market')
  }
  // 退役 #panorama: 复盘全景并进了复盘页的「盘面 → 明日」标签
  if (h === 'panorama') {
    try { window.location.hash = 'review?t=market' } catch { /* 忽略 */ }
    return normalizeView('review')
  }
  return normalizeView(h)
}

// 与 BenchmarkCompare/SectorRadar 同款的 section 外壳 + 标题带。给"自身没有卡壳"的
// 组件用: 那类组件原先住在别的卡内部(根节点只是 mb-3), 单独上页会浮在背景上。
// [&>div]:mb-0 抹掉组件自带的 mb-3, 否则会和页面 space-y-3 叠成双份间距。
function CardShell({ title, sub, children }) {
  return (
    <section className="rounded-xl border border-border bg-surface/60 overflow-hidden"
      style={{ animation: 'fade-up 0.4s ease-out' }}>
      <div className="px-3 md:px-5 py-3 border-b border-border flex items-baseline gap-2 flex-wrap"
        style={{ background: 'linear-gradient(180deg, var(--color-surface-2), var(--color-surface))' }}>
        <h3 className="text-[13px] font-semibold text-text-bright m-0">{title}</h3>
        <span className="text-[11px] text-text-dim">{sub}</span>
      </div>
      <div className="px-3 md:px-5 py-3 [&>div]:mb-0">
        {children}
      </div>
    </section>
  )
}

export default function App() {
  const [holdings, setHoldings] = useState([])
  const memoryBadge = useMemoryBadge()
  const [marketOpen, setMarketOpen] = useState(false)
  const [editTarget, setEditTarget] = useState(null)
  const [historyTarget, setHistoryTarget] = useState(null)
  const [lastUpdate, setLastUpdate] = useState(null)
  const [view, _setView] = useState(resolveHash)
  const setView = (v) => {
    const next = normalizeView(v)
    _setView(next)
    try { window.location.hash = next } catch {}
  }
  // 前进/后退键。缺了它, hash 变了但 view state 不动 —— 地址栏和页面对不上,
  // 看着像后退键坏了。setView 自己写 hash 也会触发这里, 但算出来是同一个值,
  // React 对相同 state 直接跳过重渲染, 不会来回打转。
  // ⚠️ 只管到"哪一页"。榜单页签那类页内子参数(#rankings?t=inst)由组件在挂载时
  // 各读一次, 单纯改子参数的前进/后退仍然不会切 —— 那要各组件自己听, 不在这里。
  useEffect(() => {
    const onHashChange = () => _setView(resolveHash())
    window.addEventListener('hashchange', onHashChange)
    return () => window.removeEventListener('hashchange', onHashChange)
  }, [])
  // 侧栏(NAV) 与页面映射(PAGES) 必须一一对应。两边都手写, 漂了各有一种静默失败:
  // NAV 多一项 → 点了是空内容区(现在会显示兜底文案); PAGES 多一项 → 一页谁也点不到。
  // 生产构建里 import.meta.env.DEV 是常量 false, 整块被摇掉。
  useEffect(() => {
    if (!import.meta.env.DEV) return
    const pageKeys = Object.keys(PAGES)
    const noPage = VIEWS.filter(k => !pageKeys.includes(k))
    const noNav = pageKeys.filter(k => !VIEWS.includes(k))
    if (noPage.length) console.error(`App: 这些 NAV 项没有对应页面: ${noPage.join(', ')}`)
    if (noNav.length) console.error(`App: 这些页面点不到(不在 NAV 里): ${noNav.join(', ')}`)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])
  const [sidebarOpen, setSidebarOpen] = useState(true)
  const [dataVersion, setDataVersion] = useState(0)
  const quotesRef = useRef({})

  const loadPortfolio = useCallback(async () => {
    try { setHoldings(await api.getPortfolio()) } catch {}
  }, [])
  useEffect(() => { loadPortfolio() }, [loadPortfolio])
  // 港美股的 today_valid(今日涨跌算不算今天)只在 /api/portfolio 里按「港交所交易日 / 美股那场收盘距今」
  // 判, WebSocket 推价不带它(带了就直接用, 见下)。它只在开收盘/跨日这类时段边界翻转, 所以有港美股
  // 持仓时每 10 分钟整体重拉一次就够, 不在前端复刻两地交易日历。
  const hasForeign = holdings.some(h => /^(HK|US)\./i.test(String(h.stock_code || '')))
  useEffect(() => {
    if (!hasForeign) return
    const t = setInterval(loadPortfolio, 10 * 60 * 1000)
    return () => clearInterval(t)
  }, [hasForeign, loadPortfolio])

  const handleWsMessage = useCallback((msg) => {
    if (msg.type === 'plan_alert') {        // 交易计划触发/失效: 弹提示 + 刷新计划卡
      window.dispatchEvent(new CustomEvent(PLAN_EVENT, { detail: msg }))
      return
    }
    if (msg.type === 'price_update') {
      quotesRef.current = msg.data
      setMarketOpen(msg.market_open || false)
      setLastUpdate(new Date())
      setHoldings(prev => prev.map(h => {
        const q = msg.data[h.stock_code]
        if (!q) return h
        const currentPrice = q.price
        const fxRate = q.fx_rate || h.fx_rate || 1
        const originalCostValue = h.cost_price * h.shares
        const originalMarketValue = currentPrice * h.shares
        const pnl = (originalMarketValue - originalCostValue) * fxRate
        const pnlPct = h.cost_price > 0 ? (currentPrice - h.cost_price) / h.cost_price * 100 : 0
        return {
          ...h,
          current_price: currentPrice,
          fx_rate: fxRate,
          fx_time: q.fx_time || h.fx_time || '',
          fx_source: q.fx_source || h.fx_source || '',
          price_change_pct: q.change_pct,
          today_valid: q.today_valid !== undefined ? q.today_valid : h.today_valid,
          unrealized_pnl: Math.round(pnl * 100) / 100,
          pnl_pct: Math.round(pnlPct * 100) / 100,
          original_cost_value: Math.round(originalCostValue * 100) / 100,
          original_market_value: Math.round(originalMarketValue * 100) / 100,
          cost_value: Math.round(originalCostValue * fxRate * 100) / 100,
          market_value: Math.round(originalMarketValue * fxRate * 100) / 100,
        }
      }))
    }
  }, [])
  useWebSocket(handleWsMessage)

  const handleHoldingChange = () => { loadPortfolio(); setDataVersion(v => v + 1) }

  const PAD = 'max-w-[1440px] mx-auto px-2 md:px-4 py-3 md:py-4'

  // view key → 这一页渲染什么。写成映射而不是一串 `{view === 'x' && ...}`:
  // 那种写法下"侧栏有这一项、但没人渲染它"是个静默失败(内容区一片空白, 不报错),
  // 而映射的键集合是可枚举的 —— 见下面 DEV 里对 NAV 的自检。
  const PAGES = {
    portfolio: () => (
      <div className={`${PAD} space-y-3 md:space-y-4`}>
        <UnifiedPortfolio
          holdings={holdings}
          onEdit={setEditTarget}
          onHistory={setHistoryTarget}
          onAdd={handleHoldingChange}
          dataVersion={dataVersion}
        />
      </div>
    ),

    cashflow: () => (
      <div className={`${PAD} space-y-3 md:space-y-4`}>
        <Cashflow />
      </div>
    ),

    performance: () => (
      <div className={`${PAD} space-y-3 md:space-y-4`}>
        <BenchmarkCompare />
        <SectorRadar />
        {/* 这两张卡原先住在 AI 复盘卡内部, 自身没有卡壳 —— 外壳见上面的 CardShell */}
        <CardShell title="盈亏曲线" sub="时间加权 · 对照沪深300">
          <PortfolioCurve />
        </CardShell>

        <CardShell title="同源风险" sub="在持标的两两相关性 · 分散是否名义">
          <PortfolioCorrelation />
        </CardShell>
      </div>
    ),

    allocation: () => (
      <div className={`${PAD} space-y-3 md:space-y-4`}>
        <AllocationAdvisor />
        <AShareSectorGap />
        <EtfXray />
      </div>
    ),

    review: () => (
      <div className={`${PAD} space-y-3 md:space-y-4`}>
        <ReviewPage
          market={() => (
            <>
              <CardShell title="复盘全景" sub="今日盘面 → 环境 → 情绪 → 主线 → 范围 → 扫描 → 消息 → 选择 → 计划 · 系统标签由你确认">
                <div className="space-y-3">
                  <div className="space-y-2"><HolidayContext /><MarketPanorama /></div>
                  <ReviewPanorama />
                </div>
              </CardShell>
              <TradePlans />
            </>
          )}
          trades={() => (
            <>
              <AITradeReview />
              <PeriodReview />
              <EntryReview />
            </>
          )}
        />
      </div>
    ),

    // 盘面: 情绪·涨停(情绪温度计 + 涨停次日表现与连板梯队)与榜单两个页签。
    // 榜单是"占满一屏"的视图(左列表 + 右 K 线, 面板自己吃掉剩余高度), 外壳只在这个页签撑满滚动区。
    // 页签参数用 tab, 不用 t: t / s 是榜单自己的 deep-link 参数(#market?tab=rank&t=lhb&s=688008)。
    market: () => (
      <TabPage view="market" param="tab" tabs={MARKET_TABS}
        className={(tab) => (tab === 'rank' ? `${PAD} h-full flex flex-col` : `${PAD} space-y-3 md:space-y-4`)}
        render={(tab) => (tab === 'rank'
          ? <div className="flex-1 min-h-0 flex flex-col mt-3"><Rankings /></div>
          : <><SentimentThermometer /><MarketPools /></>)} />
    ),

    ask: () => (
      <div className={`${PAD} max-w-[900px] h-[calc(100vh-8rem)]`}>
        <StockAsk page />
      </div>
    ),

    memory: () => (
      <div className={`${PAD} max-w-[1100px]`}>
        <MemoryPage />
      </div>
    ),

    settings: () => (
      <div className={`${PAD} max-w-[900px]`}>
        <Settings onClose={() => setView('portfolio')} />
      </div>
    ),
  }

  return (
    <div className="h-screen flex flex-col overflow-hidden">
      <Header
        marketOpen={marketOpen}
        lastUpdate={lastUpdate}
        onRefresh={loadPortfolio}
        onSettings={() => setView('settings')}
      />

      <div className="flex flex-1 min-h-0">
        <Sidebar active={view} onNav={setView} open={sidebarOpen} onToggle={() => setSidebarOpen(o => !o)}
          badges={{ memory: memoryBadge }} />

        <main className="flex-1 min-w-0 flex flex-col min-h-0">
          {/* 仪表盘概览条 + 风险条: 固定在内容区顶部, 不随内容滚动 */}
          <div className="shrink-0">
            <Dashboard holdings={holdings} />
            <RiskBanner holdings={holdings} />
          </div>

          {/* 视图内容: 唯一滚动区 — 侧边栏/顶栏/仪表盘全部固定 */}
          <div className="flex-1 min-h-0 overflow-y-auto">
            {PAGES[view]
              ? PAGES[view]()
              /* 侧栏点得到、这里却没有对应页 —— 原来是一片空白内容区, 什么都不说。
                 这个坑真踩过一次(关设置时 setView('dashboard'), 而 dashboard 不是任何一页),
                 所以留一句会说话的兜底, 顺带在开发期抛(见文件末尾的自检)。 */
              : (
                <div className={`${PAD} text-[13px] text-text-dim`}>
                  这一页还没接上内容(view=<code className="text-text">{view}</code>)。
                </div>
              )}
          </div>
        </main>
      </div>

      {editTarget && (
        <EditModal holding={editTarget} onClose={() => setEditTarget(null)} onChange={handleHoldingChange} />
      )}
      {historyTarget && (
        <TransactionHistory
          stockCode={historyTarget.stock_code}
          stockName={historyTarget.stock_name}
          onClose={() => setHistoryTarget(null)}
          onChange={handleHoldingChange}
        />
      )}
      <StaleBundleNotice />
      <GlobalStockModal />
      <PlanToast />
    </div>
  )
}
