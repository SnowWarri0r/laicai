// 问问市场的常用问题: 按场景分组的预设词, 以及输入 / 唤出的快捷指令。
// 「票名」是占位, 选中后输入框里会把它选中, 直接打字替换。
export const SLOT = '「票名」'

export const SCENES = [
  { key: 'pre', label: '盘前', items: [
    '隔夜外盘和期货怎么走的, 对今天 A 股开盘有什么映射',
    '今天有哪些财报、解禁、除权和重要数据涉及我的持仓',
    '早盘竞价有哪些板块和个股异动',
  ] },
  { key: 'intra', label: '盘中', items: [
    '现在市场情绪怎么样, 涨跌停和炸板率跟昨天比',
    '现在资金主线在哪, 哪些题材在扎堆涨停',
    '量能是放还是缩, 跟昨天同一时间比',
    '盯盘员今天记了哪些提醒',
  ] },
  { key: 'review', label: '复盘', items: [
    '复盘一下今天的市场: 情绪、主线、量能',
    '今天涨停的票封单结实吗, 在炒什么主线',
    '复盘我今天的成交和持仓表现',
    '这周市场什么风格, 资金主线在哪',
  ] },
  { key: 'stock', label: '个股', items: [
    `${SLOT}今天为什么这么走`,
    `${SLOT}最近的量价结构和关键支撑压力`,
    `${SLOT}的主营、产业链位置和同行对比`,
    `${SLOT}有没有异动偏离、重点监控和解禁风险`,
    `${SLOT}档案里之前的结论现在还成立吗`,
  ] },
  { key: 'hold', label: '持仓', items: [
    '我的持仓今天表现怎么样, 主要拖累和贡献来自哪',
    '我的持仓里有没有临近解禁、重点监控或公告风险',
    '我的持仓行业和风格集中在哪',
  ] },
]

// 快捷指令: 输入 /关键词 匹配, 选中后把对应问题填进输入框
export const SLASH = [
  { cmd: '情绪', text: SCENES[1].items[0] },
  { cmd: '主线', text: SCENES[1].items[1] },
  { cmd: '量能', text: SCENES[1].items[2] },
  { cmd: '盯盘员', text: SCENES[1].items[3] },
  { cmd: '外盘', text: SCENES[0].items[0] },
  { cmd: '竞价', text: SCENES[0].items[2] },
  { cmd: '复盘', text: SCENES[2].items[0] },
  { cmd: '涨停', text: SCENES[2].items[1] },
  { cmd: '成交', text: SCENES[2].items[2] },
  { cmd: '个股', text: SCENES[3].items[0] },
  { cmd: '结构', text: SCENES[3].items[1] },
  { cmd: '档案', text: SCENES[3].items[4] },
  { cmd: '持仓', text: SCENES[4].items[0] },
  { cmd: '风险', text: SCENES[4].items[1] },
]

// 输入是 /xxx(还没有空格)时返回匹配的指令与收藏; 否则返回 null
export function slashMatches(q, favorites = []) {
  const m = /^[/／](\S*)$/.exec(q || '')
  if (!m) return null
  const k = m[1]
  const cmds = SLASH.filter(s => !k || s.cmd.includes(k) || s.text.includes(k))
  const favs = favorites.filter(f => !k || f.includes(k)).map(f => ({ cmd: '收藏', text: f }))
  return [...cmds, ...favs].slice(0, 12)
}

// 把文字放进输入框后要选中的范围: 有占位就选中它, 方便直接改成票名; 否则光标放到末尾。
// 选区要等输入框按新值渲染完再设(受控输入框重渲染会把光标复位), 由调用方在 effect 里应用。
export function selectionFor(text) {
  const i = text.indexOf(SLOT)
  return i >= 0 ? [i, i + SLOT.length] : [text.length, text.length]
}
