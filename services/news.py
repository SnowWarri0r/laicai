"""新闻: 个股新闻与公告(东财)、持仓新闻聚合(港美股走 Yahoo)、全市场要闻、正文抽取。"""
from __future__ import annotations
import asyncio
import re
import time
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime

import requests as _requests

# In-memory cache: {stock_code: (news_list, ts)}
_news_cache: dict[str, tuple[list, float]] = {}
_NEWS_TTL = 600  # 10 minutes


def _market_prefix(stock_code: str) -> str:
    """East Money uses 0.xxxxxx (Shenzhen) or 1.xxxxxx (Shanghai)."""
    return "1" if stock_code.startswith("6") else "0"


def _fetch_stock_news(stock_code: str, limit: int = 10) -> list[dict]:
    """Fetch recent news for a stock from East Money."""
    market = _market_prefix(stock_code)
    url = (
        f"https://np-listapi.eastmoney.com/comm/wap/getListInfo"
        f"?cb=&client=wap&type=1&mTypeAndCode={market}.{stock_code}"
        f"&pageSize={limit}&pageIndex=1"
    )
    resp = _requests.get(url, timeout=10)
    resp.raise_for_status()
    data = resp.json()
    items = data.get("data", {}).get("list", [])

    result = []
    for item in items:
        result.append({
            "title": item.get("Art_Title", ""),
            "source": item.get("Art_MediaName", ""),
            "time": item.get("Art_ShowTime", ""),
            "url": item.get("Art_Url", ""),
        })
    return result


async def get_stock_news(stock_code: str, limit: int = 10) -> list[dict]:
    """Get cached or fresh stock news."""
    cached = _news_cache.get(stock_code)
    if cached and time.time() - cached[1] < _NEWS_TTL:
        return cached[0][:limit]

    try:
        news = await asyncio.to_thread(_fetch_stock_news, stock_code, limit)
        if news:
            _news_cache[stock_code] = (news, time.time())
        return news
    except Exception as e:
        print(f"[news] Error fetching {stock_code}: {e}")
        return cached[0] if cached else []


def _fetch_sector_news(sector: str = "有色金属", limit: int = 10) -> list[dict]:
    """Fetch sector news from East Money. Uses board code lookup."""
    # 有色金属板块代码: BK0478
    sector_codes = {
        "有色金属": "BK0478",
        "黄金": "BK0892",
        "工业金属": "BK1015",
    }
    code = sector_codes.get(sector, "BK0478")
    url = (
        f"https://np-listapi.eastmoney.com/comm/wap/getListInfo"
        f"?cb=&client=wap&type=1&mTypeAndCode=90.{code}"
        f"&pageSize={limit}&pageIndex=1"
    )
    try:
        resp = _requests.get(url, timeout=10)
        data = resp.json()
        items = data.get("data", {}).get("list", [])
        return [{
            "title": i.get("Art_Title", ""),
            "source": i.get("Art_MediaName", ""),
            "time": i.get("Art_ShowTime", ""),
        } for i in items]
    except Exception:
        return []


async def get_sector_news(sector: str = "有色金属", limit: int = 5) -> list[dict]:
    cache_key = f"sector_{sector}"
    cached = _news_cache.get(cache_key)
    if cached and time.time() - cached[1] < _NEWS_TTL:
        return cached[0][:limit]

    news = await asyncio.to_thread(_fetch_sector_news, sector, limit)
    if news:
        _news_cache[cache_key] = (news, time.time())
    return news


# --- Company announcements (交易所公告) ---

_ann_cache: dict[str, tuple[list, float]] = {}
_ANN_TTL = 1800  # 30 minutes


def _fetch_stock_announcements(stock_code: str, limit: int = 15) -> list[dict]:
    """Fetch recent official announcements from East Money."""
    url = (
        "https://np-anotice-stock.eastmoney.com/api/security/ann"
        f"?sr=-1&page_size={limit}&page_index=1"
        "&ann_type=SHA,CYB,SZA,BJA&client_source=web"
        f"&stock_list={stock_code}&f_node=0&s_node=0"
    )
    resp = _requests.get(url, timeout=10, headers={"User-Agent": "Mozilla/5.0"})
    resp.raise_for_status()
    data = resp.json()
    items = data.get("data", {}).get("list", [])
    result = []
    for item in items:
        title = item.get("title", "")
        # Strip leading "股票名:" prefix for readability
        if ":" in title:
            title = title.split(":", 1)[1].strip()
        result.append({
            "title": title,
            "date": item.get("notice_date", "")[:10],
            "type": (item.get("columns") or [{}])[0].get("column_name", "") if item.get("columns") else "",
        })
    return result


async def get_stock_announcements(stock_code: str, limit: int = 15) -> list[dict]:
    """Get cached or fresh company announcements."""
    cached = _ann_cache.get(stock_code)
    if cached and time.time() - cached[1] < _ANN_TTL:
        return cached[0][:limit]
    try:
        anns = await asyncio.to_thread(_fetch_stock_announcements, stock_code, limit)
        if anns:
            _ann_cache[stock_code] = (anns, time.time())
        return anns
    except Exception as e:
        print(f"[announce] Error fetching {stock_code}: {e}")
        return cached[0] if cached else []


# ---------------------------------------------------------------------------
# DOM 级正文提取 (readability-lite): 按 <p> 文本密度找正文容器
# ---------------------------------------------------------------------------

_ARTICLE_UA = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
               "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36")


def _host_is_public(host: str) -> bool:
    """SSRF 防护: 解析后必须全是公网地址,
    挡环回/内网/链路本地(含云元数据 169.254.x)/组播/保留段。"""
    import socket
    import ipaddress
    try:
        for info in socket.getaddrinfo(host, None):
            ip = ipaddress.ip_address(info[4][0])
            if (ip.is_private or ip.is_loopback or ip.is_link_local
                    or ip.is_multicast or ip.is_reserved or ip.is_unspecified):
                return False
        return True
    except Exception:
        return False


def extract_article_text(url: str, timeout: int = 10) -> dict | None:
    """直连抓 HTML, 用 BeautifulSoup 按 <p> 文本密度定位正文容器并抽正文。
    导航/面包屑/分享条/APP推广都在正文容器之外, 整块天然剔除 —— 比对整页
    markdown 做行级启发式清洗稳得多。服务端渲染的中文新闻站(东财/界面/新浪/
    财联社等)都适用; JS 渲染页抽不到会返回 None, 由上层回退 Firecrawl。"""
    try:
        from bs4 import BeautifulSoup
        from urllib.parse import urlparse, urljoin
        s = _requests.Session()
        s.trust_env = False          # 中文新闻站直连; 海外站交给上层的 Firecrawl 兜底
        # 重定向手动跟随, 每一跳都做 SSRF 校验(入口校验只覆盖首跳, 302 跳内网就绕过了)
        cur, r = url, None
        for _ in range(5):
            pu = urlparse(cur)
            if pu.scheme not in ("http", "https") or not pu.hostname or not _host_is_public(pu.hostname):
                return None
            r = s.get(cur, timeout=timeout, headers={"User-Agent": _ARTICLE_UA},
                      allow_redirects=False)
            if r.is_redirect or r.is_permanent_redirect:
                loc = r.headers.get("Location")
                if not loc:
                    return None
                cur = urljoin(cur, loc)
                continue
            break
        else:
            return None              # 重定向超过 5 跳
        if r is None or r.status_code != 200 or not r.text:
            return None
        if not r.encoding or r.encoding.lower() == "iso-8859-1":   # 未声明字符集时按内容猜(gbk 站常见)
            r.encoding = r.apparent_encoding
        soup = BeautifulSoup(r.text, "html.parser")
        for tag in soup(["script", "style", "nav", "header", "footer", "aside", "form", "iframe", "figure"]):
            tag.decompose()
        # 聚合 <p> 文本量: 按父容器与祖父容器两个粒度记分(有的站每段各包一层 div),
        # 得分最高的容器即正文
        cand: dict[int, list] = {}
        for p in soup.find_all("p"):
            t = p.get_text(" ", strip=True)
            if len(t) < 10:
                continue
            for anc in (p.parent, p.parent.parent if p.parent is not None else None):
                if anc is None or anc.name in ("html", "body", None):
                    continue
                e = cand.setdefault(id(anc), [anc, 0])
                e[1] += len(t)
        if not cand:
            return None
        best, score = max(cand.values(), key=lambda e: e[1])
        if score < 200:              # 正文体量不足: 可能是 JS 渲染页/占位页
            return None
        paras = [p.get_text(" ", strip=True) for p in best.find_all("p")]
        body = "\n\n".join(t for t in paras if len(t) >= 2)
        h1 = soup.find("h1")
        title = (h1.get_text(strip=True) if h1 else "") or (soup.title.get_text(strip=True) if soup.title else "")
        # 死链保护: 有的站 404 也返回 200 + '页面不存在' 推广页, p 密度照样能凑够分
        if any(k in (title + body[:120]) for k in ("页面不存在", "页面未找到", "404")):
            return None
        return {"title": title, "text": body.strip(), "via": "dom"}
    except Exception:
        return None


# ── 持仓个股新闻(A 股东财 / 港美股 Yahoo)与全市场要闻(东财 + 财联社 + 同花顺 + 金十), 供问答工具与复盘全景取用 ──
_cache: dict[str, tuple[list, float]] = {}
_TTL = 300


def _is_a_share(code: str) -> bool:
    code = (code or "").upper()
    if code.startswith(("HK.", "US.")):
        return False
    return code.isdigit() and len(code) == 6


def _is_stock(code: str) -> bool:
    """个股持仓: A 股 6 位 + 港股/美股(HK./US. 前缀)。"""
    up = (code or "").upper()
    return _is_a_share(code) or up.startswith(("HK.", "US."))


def _fetch_holding_news_sync(code: str) -> list[dict]:
    """一只个股持仓的新闻, 按市场选源: A 股/港股走东财(港股用 5 位裸码, 中文且当天), 美股走 Yahoo
    (东财对美股是关键词搜中文稿, 时效与相关性都差), Yahoo 不通再退回东财。返回条目的 code 统一成完整代码。"""
    from services.market_data import normalize_stock_code, split_stock_code
    full = normalize_stock_code(code)
    mkt, bare = split_stock_code(full)
    if mkt == "US":
        items = _fetch_overseas_news_yahoo_sync(full) or _fetch_stock_news_em_sync(bare)
    else:
        items = _fetch_stock_news_em_sync(bare)
    for it in items:
        it["code"] = full
    return items


def _fetch_stock_news_em_sync(code: str) -> list[dict]:
    """同步拉一只票的最近 10 条新闻 (akshare EastMoney)."""
    import os
    for k in list(os.environ):
        if "proxy" in k.lower():
            os.environ.pop(k, None)
    try:
        import akshare as ak
        df = ak.stock_news_em(symbol=code)
        if df is None or df.empty:
            return []
        out = []
        for _, r in df.iterrows():
            out.append({
                "kind": "news",
                "code": code,
                "title": str(r.get("新闻标题") or ""),
                "content": str(r.get("新闻内容") or "")[:200],
                "time": str(r.get("发布时间") or ""),
                "source": str(r.get("文章来源") or ""),
                "url": str(r.get("新闻链接") or ""),
            })
        return out
    except Exception:
        return []


_YAHOO_NEWS_SEARCH = "https://query1.finance.yahoo.com/v1/finance/search"
_YAHOO_NEWS_RSS = "https://feeds.finance.yahoo.com/rss/2.0/headline"
_CST = timezone(timedelta(hours=8))          # 时间一律折成北京时间, 与 A 股新闻同口径


def _yahoo_symbol(code: str) -> str:
    """内部代码 → Yahoo 符号。US.MRVL → MRVL; HK.00700 → 0700.HK。"""
    up = (code or "").upper()
    bare = up.split(".")[-1]
    if up.startswith("HK."):
        try:
            return f"{int(bare):04d}.HK"     # Yahoo 港股是 4 位, 00700 要写成 0700.HK
        except ValueError:
            return f"{bare}.HK"
    return bare


def _fetch_overseas_news_yahoo_sync(code: str) -> list[dict]:
    """美股/港股个股新闻。两个 Yahoo 端点合并去重 —— 单用一个都会漏:

      · search 端点: 当天最新的在这里。实测 2026-08-19 盘前 MRVL 的谷歌认股权证那条
        (Reuters, 08-19 08:38 EDT)只有它有
      · 按符号的 RSS: 覆盖稳定(港股 0700.HK 也能取), 但比 search 慢半天 —— 同一时刻
        MRVL 的 RSS 最新只到 08-18 21:45, 正好漏掉当天异动的那条

    美股不走东财的 stock_news_em: 它是按关键词搜中文新闻, 实测 MRVL 十条里最新 8-16,
    且一半与本股无关("段永平持仓""创业板指上涨""央行货币政策")。
    """
    import requests
    sym = _yahoo_symbol(code)
    ua = {"User-Agent": "Mozilla/5.0"}
    s = requests.Session()
    s.trust_env = False
    out: list[dict] = []

    try:
        j = s.get(_YAHOO_NEWS_SEARCH, params={"q": sym, "newsCount": 12, "quotesCount": 0},
                  headers=ua, timeout=8).json()
        base = sym.split(".")[0]
        for it in (j.get("news") or []):
            # search 端点会掺进整片市场的泛新闻: 对港股 0700.HK 实测能返回"Kraft 芝士"
            # "拜仁球员受伤"这种, 且一条都不带本股 ticker。带了 relatedTickers 却不含
            # 本股的一律丢掉, 冷门票才不会被灌满噪音。
            rel = it.get("relatedTickers")
            if rel and base not in rel:
                continue
            ts = it.get("providerPublishTime")
            out.append({
                "kind": "news", "code": code,
                "title": (it.get("title") or "").strip(),
                "content": "",
                "time": datetime.fromtimestamp(ts, _CST).strftime("%Y-%m-%d %H:%M:%S") if ts else "",
                "source": (it.get("publisher") or "Yahoo").strip(),
                "url": it.get("link") or "",
            })
    except Exception as e:
        print(f"[news] yahoo search {sym} failed: {e}")

    try:
        r = s.get(_YAHOO_NEWS_RSS, params={"s": sym, "region": "US", "lang": "en-US"},
                  headers=ua, timeout=8)
        # 用正则抠 <item> 而不是走 XML 解析器: 这是远端 XML, ElementTree 对实体膨胀
        # (billion laughs)没有防护, 而为了一个 RSS 引 defusedxml 不值当。RSS 结构固定,
        # 只取 title/pubDate/link 三个标签, 正则够且没有实体展开这个面。
        for block in re.findall(r"<item>(.*?)</item>", r.text, re.S)[:15]:
            def _tag(name, b=block):
                m = re.search(rf"<{name}>(.*?)</{name}>", b, re.S)
                if not m:
                    return ""
                return re.sub(r"<!\[CDATA\[|\]\]>", "", m.group(1)).strip()
            pub = _tag("pubDate")
            when = ""
            if pub:
                try:
                    when = parsedate_to_datetime(pub).astimezone(_CST).strftime("%Y-%m-%d %H:%M:%S")
                except (TypeError, ValueError):
                    when = ""
            out.append({"kind": "news", "code": code, "title": _tag("title"), "content": "",
                        "time": when, "source": "Yahoo Finance", "url": _tag("link")})
    except Exception as e:
        print(f"[news] yahoo rss {sym} failed: {e}")

    # 去重: 同一条稿子两个端点都会有, 标题归一化后作键; 保留先出现的(search 的带真实来源名)
    seen: set[str] = set()
    uniq = []
    for it in out:
        key = re.sub(r"\W+", "", (it["title"] or "").lower())[:80]
        if not key or key in seen:
            continue
        seen.add(key)
        uniq.append(it)
    uniq.sort(key=lambda x: x["time"] or "", reverse=True)
    return uniq


def _strip_proxy_env():
    """akshare 这几个源走国内直连, 清掉 proxy 环境变量避免被代理拖慢/拦截."""
    import os
    for k in list(os.environ):
        if "proxy" in k.lower():
            os.environ.pop(k, None)


def _item(src: str, title: str, content: str, t: str, url: str = "", image: str = "") -> dict | None:
    title = (title or "").strip()
    if not title:
        return None
    return {
        "kind": "market",
        "source": src,
        "title": title,
        "content": (content or "").strip()[:200],
        "time": (t or "").strip(),
        "url": url,
        "image": (image or "").strip(),
    }


def _fetch_global_em() -> list[dict]:
    """东财全球财经 (量最大 ~200 条)."""
    try:
        import akshare as ak
        df = ak.stock_info_global_em()
    except Exception:
        return []
    out = []
    for _, r in df.iterrows():
        it = _item("东财", str(r.get("标题") or ""), str(r.get("摘要") or ""),
                   str(r.get("发布时间") or ""), str(r.get("链接") or ""))
        if it:
            out.append(it)
    return out


def _fetch_global_cls() -> list[dict]:
    """财联社全球财经."""
    try:
        import akshare as ak
        df = ak.stock_info_global_cls()
    except Exception:
        return []
    out = []
    for _, r in df.iterrows():
        t = (str(r.get("发布日期") or "") + " " + str(r.get("发布时间") or "")).strip()
        it = _item("财联社", str(r.get("标题") or ""), str(r.get("内容") or ""), t)
        if it:
            out.append(it)
    return out


def _fetch_global_ths() -> list[dict]:
    """同花顺全球财经."""
    try:
        import akshare as ak
        df = ak.stock_info_global_ths()
    except Exception:
        return []
    out = []
    for _, r in df.iterrows():
        it = _item("同花顺", str(r.get("标题") or ""), str(r.get("内容") or ""),
                   str(r.get("发布时间") or ""), str(r.get("链接") or ""))
        if it:
            out.append(it)
    return out


def _fetch_global_jin10(pages: int = 6, want: int = 80) -> list[dict]:
    """金十数据全球快讯 (flash-api 直连, 偏全球宏观/地缘/央行/能源)。
    翻页(max_time)多拉几页凑够历史(单页仅 ~20 条 / 约 10 分钟), 按 id 去重,
    保留 important 标记, 正文不截断(此前 text[:60] 导致快讯显示不完整)。"""
    import re
    import requests
    s = requests.Session()
    s.trust_env = False  # 绕开 macOS 系统代理
    H = {"x-app-id": "bVBF4FyRTn5NJF5n", "x-version": "1.0.0",
         "User-Agent": "Mozilla/5.0", "Referer": "https://www.jin10.com/"}

    def _page(max_time=None):
        p = {"channel": "-8200", "vip": "1"}
        if max_time:
            p["max_time"] = max_time
        try:
            return s.get("https://flash-api.jin10.com/get_flash_list",
                         params=p, headers=H, timeout=7).json().get("data") or []
        except Exception:
            return []

    raw, seen, max_time = [], set(), None
    for _ in range(max(1, pages)):
        page = _page(max_time)
        if not page:
            break
        fresh = [x for x in page if x.get("id") not in seen]
        if not fresh:
            break
        for x in fresh:
            seen.add(x.get("id"))
        raw.extend(fresh)
        max_time = page[-1].get("time")
        if len(raw) >= want:
            break

    out = []
    for x in raw:
        typ = x.get("type")
        if typ not in (0, None, 2):   # 文本(0) + 图文分析(2); 跳过视频型
            continue
        d = x.get("data") or {}
        if typ == 2 and (d.get("tag") or "").strip() == "VIP":   # 纯 VIP 原文要会员, 跳过; 保留免费分析(精选分析/热点头条/地缘热点/市场要闻)
            continue
        content = d.get("content") or d.get("title") or ""
        text = re.sub(r"<[^>]+>", " ", content)      # 去 HTML 标签
        text = re.sub(r"\s+", " ", text).strip()
        title = (d.get("title") or "").strip() or text
        if not title:
            continue
        # pic 两种都可能有: type=2 是图文配图; type=0 的"金十图示/持仓报告"图就是正文本身。
        image = (d.get("pic") or "").strip()
        url = (d.get("link") or d.get("source_link") or "") if typ == 2 else (d.get("source_link") or "")
        it = _item("金十", title, text, str(x.get("time") or ""), url, image)
        if it:
            it["important"] = bool(x.get("important"))
            if typ == 2:
                it["tag"] = (d.get("tag") or "").strip()   # VIP / 精选分析 / 市场要闻
            out.append(it)
    return out


# 单源超时: 任一源(如同花顺/财联社)卡死也不拖累整体, 最坏冷启动 ≈ 该超时值
_SOURCE_TIMEOUT = 8.0


async def _fetch_source(fetcher) -> list[dict]:
    try:
        return await asyncio.wait_for(asyncio.to_thread(fetcher), timeout=_SOURCE_TIMEOUT)
    except Exception:
        return []


async def market_news():
    """全市场要闻 (东财 + 财联社 + 同花顺 + 金十). 四源并发 + 单源超时, 5min 缓存."""
    cache_key = "market_news"
    cached = _cache.get(cache_key)
    if cached and time.time() - cached[1] < _TTL:
        return cached[0]
    _strip_proxy_env()
    # 四源并发拉取, 任一源超时/失败只丢自己, 不阻塞其余
    results = await asyncio.gather(
        _fetch_source(_fetch_global_em),
        _fetch_source(_fetch_global_cls),
        _fetch_source(_fetch_global_ths),
        _fetch_source(_fetch_global_jin10),
    )
    # 合并去重 (按 title; 顺序 em→cls→ths→金十 决定保留优先级), 时间倒序
    out, seen = [], set()
    for lst in results:
        for it in lst:
            title = it.get("title")
            if not title or title in seen:
                continue
            seen.add(title)
            out.append(it)
    out.sort(key=lambda x: x.get("time") or "", reverse=True)
    result = {"items": out, "count": len(out)}
    # 三源全空(全超时)不写缓存, 避免把空结果钉死 5 分钟; 有数据才缓存
    if out:
        _cache[cache_key] = (result, time.time())
    return result

