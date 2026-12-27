// 小图形件: 分档尺 / 区间条 / 正负条 / 位置轨 / 进度条。插件条目的 viz 与 K 线弹窗的面板共用, 不认业务含义。
const TONE = {
  pos: 'var(--color-bear-bright)',     // A 股口径: 正 = 红
  neg: 'var(--color-bull-bright)',
  accent: 'var(--color-accent)',
  warn: 'var(--color-warn)',
  info: 'var(--color-info)',
  muted: 'var(--color-text-dim)',
}
const color = t => TONE[t] || TONE.muted
const clamp = x => Math.max(0, Math.min(1, x))
const BG = 'var(--color-surface-raise)'
const End = ({ children }) => children ? <span className="text-[10px] text-text-muted shrink-0">{children}</span> : null
const Row = ({ children }) => <span className="inline-flex items-center gap-1.5 whitespace-nowrap">{children}</span>

// 分成 n 格, 点亮第 at 格(1 起)
export function Scale({ n, at, left, right, tone, w = 120 }) {
  return (
    <Row>
      <End>{left}</End>
      <span className="inline-flex gap-[2px] items-center" style={{ width: w }}>
        {Array.from({ length: n }, (_, i) => (
          <span key={i} className="flex-1 rounded-[1px]"
            style={i + 1 === at ? { height: 12, background: color(tone) } : { height: 6, background: BG }} />
        ))}
      </span>
      <End>{right}</End>
    </Row>
  )
}

// 以 0 为中线的区间: 深色 = 常见范围 lo~hi, 浅色 = 极端范围 lo2~hi2; span = 半幅
export function Range({ label, lo, hi, lo2, hi2, span, w = 120 }) {
  const x = v => clamp((v + span) / (2 * span)) * 100
  const f = v => `${v > 0 ? '+' : ''}${Math.round(v)}%`
  return (
    <Row>
      <End>{label}</End>
      <span className="font-mono text-[10px]" style={{ color: TONE.neg }}>{f(lo)}</span>
      <span className="relative inline-block h-3" style={{ width: w }}>
        <span className="absolute inset-x-0 top-[5px] h-[2px]" style={{ background: BG }} />
        {lo2 != null && <span className="absolute top-[3px] h-[6px] rounded-sm" style={{ left: `${x(lo2)}%`, width: `${x(hi2) - x(lo2)}%`, background: 'var(--color-text-muted)', opacity: 0.35 }} />}
        <span className="absolute top-[2px] h-2 rounded-l-sm" style={{ left: `${x(lo)}%`, width: `${x(0) - x(lo)}%`, background: 'var(--color-bull)' }} />
        <span className="absolute top-[2px] h-2 rounded-r-sm" style={{ left: '50%', width: `${x(hi) - 50}%`, background: 'var(--color-bear)' }} />
        <span className="absolute top-0 h-3 w-px left-1/2" style={{ background: 'var(--color-text-bright)' }} />
      </span>
      <span className="font-mono text-[10px]" style={{ color: TONE.pos }}>{f(hi)}</span>
    </Row>
  )
}

// 从中线往左(负)或往右(正)伸的条; 默认按涨跌着色, 两端不是涨跌时传 tone
export function Diverge({ value, span, left, right, tone, w = 120 }) {
  const p = clamp(Math.abs(value) / span) * 50
  return (
    <Row>
      <End>{left}</End>
      <span className="relative inline-block h-3" style={{ width: w }}>
        <span className="absolute inset-x-0 top-[5px] h-[2px]" style={{ background: BG }} />
        <span className="absolute top-[2px] h-2 rounded-sm" style={{ left: `${value < 0 ? 50 - p : 50}%`, width: `${p}%`, background: color(tone || (value < 0 ? 'neg' : 'pos')) }} />
        <span className="absolute top-0 h-3 w-px left-1/2" style={{ background: 'var(--color-text-bright)' }} />
      </span>
      <End>{right}</End>
    </Row>
  )
}

// 轨道上的一个点: pos 0~1; zones = [低线, 高线] 时两端着色
export function Track({ pos, left, right, tone, zones, w = 90 }) {
  return (
    <Row>
      <End>{left}</End>
      <span className="relative inline-block h-3" style={{ width: w }}>
        <span className="absolute inset-x-0 top-[4px] h-1 rounded-sm" style={{ background: BG }} />
        {zones && <span className="absolute left-0 top-[4px] h-1 rounded-l-sm" style={{ width: `${zones[0] * 100}%`, background: TONE.info, opacity: 0.45 }} />}
        {zones && <span className="absolute right-0 top-[4px] h-1 rounded-r-sm" style={{ width: `${(1 - zones[1]) * 100}%`, background: TONE.warn, opacity: 0.45 }} />}
        <span className="absolute top-[2px] w-2 h-2 rounded-full" style={{ left: `calc(${clamp(pos) * 100}% - 4px)`, background: tone ? color(tone) : 'var(--color-text-bright)' }} />
      </span>
      <End>{right}</End>
    </Row>
  )
}

// 从 0 起的进度条; mark = 参照刻度(与 value 同单位)
export function Meter({ value, max, mark, tone, w = 70 }) {
  return (
    <span className="relative inline-block h-3 align-middle" style={{ width: w }}>
      <span className="absolute inset-x-0 top-[3px] h-[6px] rounded-sm" style={{ background: BG }} />
      <span className="absolute left-0 top-[3px] h-[6px] rounded-sm" style={{ width: `${clamp(value / max) * 100}%`, background: color(tone) }} />
      {mark != null && <span className="absolute top-0 h-3 w-px" style={{ left: `${clamp(mark / max) * 100}%`, background: 'var(--color-text-bright)' }} />}
    </span>
  )
}

const KIND = { scale: Scale, range: Range, diverge: Diverge, track: Track, meter: Meter }

// 插件给的 [{type, ...参数, name?, text?}]; 不认识的类型跳过
export function Viz({ list }) {
  return (list || []).map((g, i) => {
    const { type, name, text, ...p } = g
    const G = KIND[type]
    return G ? (
      <span key={i} className="inline-flex items-center gap-1.5 whitespace-nowrap">
        {name && <span className="text-[10.5px] text-text-muted">{name}</span>}
        <G {...p} />
        {text && <span className="text-[10.5px] font-mono text-text">{text}</span>}
      </span>
    ) : null
  })
}
