"""Fetch recent headlines for the tracked tickers into data/news.json (read by the Lotbook page).

Sources per ticker: Finnhub company news (if FINNHUB_KEY is set), Yahoo Finance RSS, and Google News RSS
as a fallback when the first two give fewer than 3 items. Stdlib only. A failing source never fails the run.
"""
import concurrent.futures, datetime, email.utils, html, json, os, re, sys, time
import urllib.error, urllib.parse, urllib.request
import xml.etree.ElementTree as ET
from tickers import all_symbols

DAYS = 7
PER_TICKER = 25
MARKET_CAP = 160
MARKET_PER_PUB = 12
TOTAL = 700
NASDAQ_FAILS_MAX = 3
TEST_MAX = 16
TEST_GAP = 3.5
OK_TTL = 7 * 86400
BAD_TTL = 2 * 86400
DOMAINS_OUT = "data/news_domains.json"
GENERAL_FEEDS = [
    ("cnbc-top", "https://www.cnbc.com/id/100003114/device/rss/rss.html"),
    ("cnbc-markets", "https://www.cnbc.com/id/15839069/device/rss/rss.html"),
    ("cnbc-tech", "https://www.cnbc.com/id/19854910/device/rss/rss.html"),
    ("mw-top", "https://feeds.content.dowjones.io/public/rss/mw_topstories"),
    ("mw-pulse", "https://feeds.content.dowjones.io/public/rss/mw_marketpulse"),
    ("axios", "https://api.axios.com/feed/"),
    ("techcrunch", "https://techcrunch.com/feed/"),
    ("npr-business", "https://feeds.npr.org/1006/rss.xml"),
    ("npr-economy", "https://feeds.npr.org/1017/rss.xml"),
    ("bbc-business", "https://feeds.bbci.co.uk/news/business/rss.xml"),
    ("guardian-business", "https://www.theguardian.com/business/rss"),
    ("cnn-money", "http://rss.cnn.com/rss/money_latest.rss"),
    ("fortune", "https://fortune.com/feed/"),
    ("bi-main", "https://www.businessinsider.com/rss"),
    ("bi-markets", "https://markets.businessinsider.com/rss/news"),
    ("arstechnica", "https://feeds.arstechnica.com/arstechnica/index"),
    ("verge", "https://www.theverge.com/rss/index.xml"),
    ("investopedia", "https://www.investopedia.com/feedbuilder/feed/getfeed?feedName=rss_headline"),
    ("foxbusiness", "https://moxie.foxbusiness.com/google-publisher/markets.xml"),
    ("fed-press", "https://www.federalreserve.gov/feeds/press_all.xml"),
    ("investopedia-alt", "https://www.investopedia.com/feedbuilder/feed/getfeed/?feedName=rss_headline"),
    ("sec-press", "https://www.sec.gov/news/pressreleases.rss"),
    ("cnbc-earnings", "https://www.cnbc.com/id/15839135/device/rss/rss.html"),
    ("cnbc-finance", "https://www.cnbc.com/id/10000664/device/rss/rss.html"),
    ("cnbc-economy", "https://www.cnbc.com/id/20910258/device/rss/rss.html"),
    ("cnbc-investing", "https://www.cnbc.com/id/15839069/device/rss/rss.html"),
    ("yahoo-top", "https://finance.yahoo.com/news/rssindex"),
    ("bloomberg-markets", "https://feeds.bloomberg.com/markets/news.rss"),
    ("bloomberg-tech", "https://feeds.bloomberg.com/technology/news.rss"),
    ("bloomberg-economics", "https://feeds.bloomberg.com/economics/news.rss"),
    ("ft-markets", "https://www.ft.com/markets?format=rss"),
    ("ft-companies", "https://www.ft.com/companies?format=rss"),
    ("economist-finance", "https://www.economist.com/finance-and-economics/rss.xml"),
    ("economist-business", "https://www.economist.com/business/rss.xml"),
    ("pbs-economy", "https://www.pbs.org/newshour/feeds/rss/economy"),
    ("cbs-moneywatch", "https://www.cbsnews.com/latest/rss/moneywatch"),
    ("abc-business", "https://abcnews.go.com/abcnews/businessheadlines"),
    ("nbc-business", "https://feeds.nbcnews.com/nbcnews/public/business"),
    ("wapo-business", "https://feeds.washingtonpost.com/rss/business"),
    ("latimes-business", "https://www.latimes.com/business/rss2.0.xml"),
    ("politico-economy", "https://rss.politico.com/economy.xml"),
    ("thehill-business", "https://thehill.com/business/feed/"),
    ("wired-business", "https://www.wired.com/feed/category/business/latest/rss"),
    ("semafor", "https://www.semafor.com/rss.xml"),
    ("qz", "https://qz.com/rss"),
    ("forbes-business", "https://www.forbes.com/business/feed/"),
    ("forbes-money", "https://www.forbes.com/money/feed/"),
    ("kiplinger", "https://www.kiplinger.com/feeds/all"),
    ("cnn-business", "http://rss.cnn.com/rss/money_news_companies.rss"),
    ("guardian-tech", "https://www.theguardian.com/technology/rss"),
    ("bbc-tech", "https://feeds.bbci.co.uk/news/technology/rss.xml"),
    ("npr-tech", "https://feeds.npr.org/1019/rss.xml"),
    ("mw-bulletins", "https://feeds.content.dowjones.io/public/rss/mw_bulletins"),
    ("mw-realtime", "https://feeds.content.dowjones.io/public/rss/mw_realtimeheadlines"),
]
# Subscription publishers: opened in the publisher's own app/site, never readability-tested, flagged x:1.
EXT_DOMAINS = ["wsj.com", "nytimes.com", "law360.com", "spglobal.com"]
EXT_FEEDS = [
    ("wsj-markets", "https://feeds.content.dowjones.io/public/rss/RSSMarketsMain"),
    ("wsj-business", "https://feeds.content.dowjones.io/public/rss/WSJcomUSBusiness"),
    ("wsj-tech", "https://feeds.content.dowjones.io/public/rss/RSSWSJD"),
    ("nyt-business", "https://rss.nytimes.com/services/xml/rss/nyt/Business.xml"),
    ("nyt-economy", "https://rss.nytimes.com/services/xml/rss/nyt/Economy.xml"),
    ("nyt-tech", "https://rss.nytimes.com/services/xml/rss/nyt/Technology.xml"),
    ("nyt-dealbook", "https://rss.nytimes.com/services/xml/rss/nyt/Dealbook.xml"),
    ("law360-all", "https://www.law360.com/rss/articles"),
    ("law360-securities", "https://www.law360.com/securities/rss"),
    ("law360-corporate", "https://www.law360.com/corporate/rss"),
    ("law360-technology", "https://www.law360.com/technology/rss"),
    ("law360-alt", "https://www.law360.com/articles/rss"),
    ("law360-markets", "https://www.law360.com/rss"),
    ("spglobal-ratings-alt", "https://www.spglobal.com/ratings/en/rss-feed"),
    ("spglobal-commodity-alt", "https://www.spglobal.com/commodityinsights/en/rss-feed"),
    ("spglobal-mi", "https://www.spglobal.com/marketintelligence/en/news-insights/rss"),
    ("spglobal-ratings", "https://www.spglobal.com/ratings/en/rss"),
    ("spglobal-commodity", "https://www.spglobal.com/commodityinsights/en/rss"),
    ("spglobal-press", "https://press.spglobal.com/index.php?s=2429&pagetemplate=rss"),
]
PUBLISHERS = {
    "reuters.com": "Reuters", "cnbc.com": "CNBC", "axios.com": "Axios", "apnews.com": "AP",
    "marketwatch.com": "MarketWatch", "barrons.com": "Barron's", "wsj.com": "WSJ", "law360.com": "Law360", "spglobal.com": "S&P Global", "federalreserve.gov": "Federal Reserve", "sec.gov": "SEC", "npr.org": "NPR", "bbci.co.uk": "BBC", "bloomberg.com": "Bloomberg",
    "fool.com": "Motley Fool", "bbc.co.uk": "BBC", "bbc.com": "BBC", "foxbusiness.com": "Fox Business", "npr.org": "NPR", "theguardian.com": "The Guardian", "arstechnica.com": "Ars Technica", "federalreserve.gov": "Federal Reserve", "sec.gov": "SEC", "money.cnn.com": "CNN", "cnn.com": "CNN", "investors.com": "Investor's Business Daily", "benzinga.com": "Benzinga",
    "seekingalpha.com": "Seeking Alpha", "247wallst.com": "24/7 Wall St.", "finance.yahoo.com": "Yahoo Finance",
    "yahoo.com": "Yahoo", "tikr.com": "TIKR", "zacks.com": "Zacks", "thestreet.com": "TheStreet",
    "businessinsider.com": "Business Insider", "fortune.com": "Fortune", "forbes.com": "Forbes",
    "ft.com": "Financial Times", "nytimes.com": "NYT", "techcrunch.com": "TechCrunch", "theverge.com": "The Verge",
    "investopedia.com": "Investopedia", "economist.com": "The Economist", "pbs.org": "PBS NewsHour", "cbsnews.com": "CBS News", "go.com": "ABC News", "abcnews.com": "ABC News", "nbcnews.com": "NBC News", "latimes.com": "LA Times", "politico.com": "Politico", "thehill.com": "The Hill", "semafor.com": "Semafor", "qz.com": "Quartz", "morningstar.com": "Morningstar", "washingtonpost.com": "Washington Post",
    "theguardian.com": "The Guardian", "bbc.com": "BBC", "cnn.com": "CNN", "wired.com": "Wired",
    "arstechnica.com": "Ars Technica", "engadget.com": "Engadget", "gurufocus.com": "GuruFocus",
    "insidermonkey.com": "Insider Monkey", "simplywall.st": "Simply Wall St", "prnewswire.com": "PR Newswire",
    "businesswire.com": "Business Wire", "globenewswire.com": "GlobeNewswire", "tipranks.com": "TipRanks",
    "investing.com": "Investing.com", "nasdaq.com": "Nasdaq", "kiplinger.com": "Kiplinger",
}
MIN_PRIMARY = 3
# Stock-tip mills, auto-generated pieces and message boards: never listed.
BLOCK = ["tikr.com", "247wallst.com", "trefis.com", "stocktwits.com", "marketbeat.com", "barchart.com", "advfn.com",
         "insidermonkey.com", "gurufocus.com", "simplywall.st", "zacks.com", "benzinga.com", "investing.com", "tipranks.com",
         "seekingalpha.com", "videonest.co", "investorplace.com", "stockstory.org", "fxstreet.com", "moneycheck.com",
         "prnewswire.com", "businesswire.com", "globenewswire.com", "accesswire.com", "newsfilecorp.com"]
# Promotional but sometimes useful: a small number at most.
DOMAIN_CAP = {"fool.com": 8, "thestreet.com": 6, "nypost.com": 4, "foxbusiness.com": 8}


def blocked(domain):
    return any(domain == b or domain.endswith("." + b) for b in BLOCK)
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"
OUT = "data/news.json"


def http_get(url, timeout=10, retries=1):
    last = None
    for attempt in range(retries + 1):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "*/*"})
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.read()
        except Exception as e:  # noqa
            last = e
            time.sleep(1.5)
    raise last


def clean(text):
    text = html.unescape(str(text or ""))
    text = re.sub(r"<[^>]*>", " ", text)
    text = html.unescape(text)  # double-encoded entities
    return re.sub(r"\s+", " ", text).strip()


def summary(text, title="", limit=420):
    """Short feed summary for the in-app reader: cleaned, capped, and dropped when it only repeats the title."""
    d = clean(text)
    if len(d) < 40 or norm_title(d) == norm_title(title):
        return ""
    if len(d) > limit:
        d = d[:limit].rsplit(" ", 1)[0].rstrip(".,;:") + "…"
    return d


def norm_title(t):
    return re.sub(r"[^a-z0-9]+", " ", t.lower()).strip()


TRACK_PARAMS = {"partner", "emc", "smid", "smtyp", "mod", "cid", "ncid", "ocid", "taid", "mc_cid", "mc_eid", "fbclid",
                "gclid", "ref", "rss", "referringSource", "campaign_id", "cmpid", "ito", "xrs", "sref", "taxonomy"}


def clean_link(u):
    """Drop the fragment and tracking query params (utm_*, partner, emc, ...); keep the canonical article URL."""
    try:
        p = urllib.parse.urlsplit(u)
        q = [(k, v) for k, v in urllib.parse.parse_qsl(p.query, keep_blank_values=True)
             if k.lower() not in {x.lower() for x in TRACK_PARAMS} and not k.lower().startswith("utm_")]
        return urllib.parse.urlunsplit((p.scheme, p.netloc, p.path, urllib.parse.urlencode(q), ""))
    except Exception:
        return u


def is_ext(domain):
    return any(domain == e or domain.endswith("." + e) for e in EXT_DOMAINS)


def safe_url(u):
    u = (u or "").strip()
    return clean_link(u) if re.match(r"^https?://", u, re.I) else ""


def parse_date(s):
    try:
        d = email.utils.parsedate_to_datetime(s)
        if d.tzinfo is None:
            d = d.replace(tzinfo=datetime.timezone.utc)
        return int(d.timestamp())
    except Exception:
        return 0


def parse_iso(s):
    try:
        d = datetime.datetime.fromisoformat((s or "").strip().replace("Z", "+00:00"))
        if d.tzinfo is None:
            d = d.replace(tzinfo=datetime.timezone.utc)
        return int(d.timestamp())
    except Exception:
        return 0


def domain_of(url):
    try:
        h = (urllib.parse.urlparse(url).hostname or "").lower()
    except Exception:
        return ""
    return h[4:] if h.startswith("www.") else h


def publisher_for(url):
    d = domain_of(url)
    if d in PUBLISHERS:
        return PUBLISHERS[d]
    parts = d.split(".")
    for i in range(1, len(parts) - 1):
        if ".".join(parts[i:]) in PUBLISHERS:
            return PUBLISHERS[".".join(parts[i:])]
    return d


def parse_rss(xml_bytes, google=False):
    """RSS or Atom bytes -> list of {t,u,src,ts}. Missing source is derived from the link domain."""
    out = []
    root = ET.fromstring(xml_bytes)
    nodes = list(root.iter("item")) + [e for e in root.iter() if e.tag.endswith("}entry")]
    for it in nodes:
        def tx(name):
            v = it.findtext(name)
            if v is None:
                v = it.findtext("{http://www.w3.org/2005/Atom}" + name)
            return v
        title = clean(tx("title"))
        link = tx("link")
        if not (link or "").strip():
            for e in it:
                if e.tag.endswith("}link") and e.get("href") and e.get("rel", "alternate") == "alternate":
                    link = e.get("href")
                    break
        url = safe_url(link)
        ts = parse_date(tx("pubDate") or "") or parse_iso(tx("published") or tx("updated") or "")
        src = clean(it.findtext("source"))
        if google and not src and " - " in title:
            title, src = title.rsplit(" - ", 1)
        elif google and src and title.endswith(" - " + src):
            title = title[: -len(src) - 3]
        if not src and not google:
            src = publisher_for(url)
        if title and url and ts:
            item = {"t": title.strip(), "u": url, "src": src.strip(), "ts": ts}
            desc = summary(tx("description") or tx("summary"), item["t"])
            if desc:
                item["d"] = desc
            out.append(item)
    return out


def parse_finnhub(data):
    out = []
    for a in data if isinstance(data, list) else []:
        if not isinstance(a, dict):
            continue
        title, url = clean(a.get("headline")), safe_url(a.get("url"))
        try:
            ts = int(a.get("datetime") or 0)
        except (TypeError, ValueError):
            ts = 0
        if title and url and ts:
            item = {"t": title, "u": url, "src": clean(a.get("source")) or publisher_for(url), "ts": ts}
            desc = summary(a.get("summary"), title)
            if desc:
                item["d"] = desc
            out.append(item)
    return out


def src_finnhub(sym, key, now):
    to = datetime.datetime.fromtimestamp(now, datetime.timezone.utc).date()
    frm = to - datetime.timedelta(days=DAYS)
    q = urllib.parse.urlencode({"symbol": sym, "from": frm.isoformat(), "to": to.isoformat(), "token": key})
    return parse_finnhub(json.loads(http_get("https://finnhub.io/api/v1/company-news?" + q)))


def src_yahoo(sym):
    q = urllib.parse.urlencode({"s": sym, "region": "US", "lang": "en-US"})
    return parse_rss(http_get("https://feeds.finance.yahoo.com/rss/2.0/headline?" + q))


def src_nasdaq(sym):
    return parse_rss(http_get("https://www.nasdaq.com/feed/rssoutbound?symbol=" + urllib.parse.quote(sym), timeout=8, retries=0))


def src_google(sym):
    q = urllib.parse.urlencode({"q": f"{sym} stock when:7d", "hl": "en-US", "gl": "US", "ceid": "US:en"})
    return parse_rss(http_get("https://news.google.com/rss/search?" + q), google=True)




# ---------- ticker tagging for general feeds ----------
STOP_TICKERS = {"NOW", "KO", "MU", "HWM", "ALL", "ARE", "CAN", "FOR", "BEST", "LOVE", "TRUE", "REAL", "FAST", "FREE",
                "OPEN", "HOME", "CASH", "GOOD", "WELL", "ONE", "SAFE", "PEAK", "LIFE", "LINE", "NEXT", "TECH", "GAIN",
                "COST", "BANK", "FUND", "PLAY", "BIG", "LOW", "HIGH", "SEE", "TWO", "NEW", "TOP", "WIN", "CEO", "IPO",
                "ETF", "GDP", "CPI", "FED", "SEC", "USA", "AI", "EV", "IT", "ON", "A", "UP", "SO", "GO", "AM", "ARM",
                "BILL", "FAST", "GOLD", "HOPE", "LIVE", "MAIN", "MORE", "PLUS", "RARE", "RISE", "SAVE", "SPOT", "STAR",
                "TRUE", "UNIT", "VIEW", "WAVE", "WORK", "YEAR", "NEWS", "DATA", "CORE", "FUN", "DAY"}
GENERIC_FIRST = {"advanced", "taiwan", "quantum", "nano", "global", "united", "american", "national", "first",
                 "general", "digital", "energy", "carpenter", "international", "western", "southern", "northern",
                 "applied", "pacific", "atlantic", "central", "capital", "financial", "bank", "royal", "great"}
NAME_DROP = re.compile(r"\b(Inc|Incorporated|Corporation|Corp|Company|Co|Ltd|Limited|plc|Holdings?|Group|N\.V|S\.A|The|"
                       r"Class [A-C]|ADR|ADS)\b\.?", re.I)
ALIASES = {"AMD": ["AMD"], "TSM": ["TSMC", "Taiwan Semiconductor"], "NVDA": ["Nvidia"], "GOOGL": ["Google", "Alphabet"],
           "GOOG": ["Google", "Alphabet"], "META": ["Meta Platforms"], "AAPL": ["Apple"], "TSLA": ["Tesla"]}


def clean_name(name):
    n = (name or "").replace(".com", "")
    n = NAME_DROP.sub(" ", n)
    n = re.sub(r"[,.]", " ", n)
    return re.sub(r"\s+", " ", n).strip()


def build_matchers(syms, names):
    """sym -> compiled list of (regex, flags) for tagging general feed text. Case-sensitive for ticker forms."""
    ms = {}
    for sym in syms:
        pats = [re.compile(r"\$" + re.escape(sym) + r"\b"),
                re.compile(r"\((?:[A-Za-z.]+\s*:\s*)?" + re.escape(sym) + r"\)")]
        if len(sym) >= 4 and sym not in STOP_TICKERS and sym.isalpha():
            pats.append(re.compile(r"(?<![A-Za-z0-9$])" + re.escape(sym) + r"(?![A-Za-z0-9])"))
        for al in ALIASES.get(sym, []):
            if al.isupper():
                pats.append(re.compile(r"(?<![A-Za-z0-9$])" + re.escape(al) + r"(?![A-Za-z0-9])"))
            else:
                pats.append(re.compile(r"\b" + re.escape(al) + r"\b", re.I))
        nm = clean_name(names.get(sym))
        words = nm.split()
        if nm and len(nm) >= 4:
            pats.append(re.compile(r"\b" + re.escape(nm) + r"\b", re.I))
            if len(words) > 1 and len(words[0]) >= 5 and words[0].lower() not in GENERIC_FIRST:
                pats.append(re.compile(r"\b" + re.escape(words[0]) + r"\b", re.I))
        ms[sym] = pats
    return ms


def tag_tickers(text, matchers):
    return sorted(sym for sym, pats in matchers.items() if any(p.search(text) for p in pats))


def load_names(path="data/prices.json"):
    try:
        q = json.load(open(path)).get("q", {})
        return {k: v.get("name") for k, v in q.items() if isinstance(v, dict) and v.get("name")}
    except Exception:
        return {}


# ---------- readability testing by domain ----------
BOILER = re.compile(r"sign in|sign up|subscribe|subscription|cookie|advertisement|newsletter|all rights reserved|"
                    r"privacy policy|terms of (use|service)|log in|create an account|javascript", re.I)


def readable_stats(text):
    """Same idea as the app: text after 'Markdown Content:', strip markup, count real paragraphs. Returns (ok, chars)."""
    i = text.find("Markdown Content:")
    if i >= 0:
        text = text[i + len("Markdown Content:"):]
    text = re.sub(r"!\[[^\]]*\]\([^)]*\)", " ", text)
    text = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", text)
    text = re.sub(r"<[^>]*>", " ", text)
    kept = 0
    paras = 0
    for line in text.splitlines():
        line = line.strip().lstrip("#>*- ").strip()
        if len(line) >= 60 and re.search(r"[.!?\"”’)]$", line) and not BOILER.search(line):
            paras += 1
            kept += len(line)
    return paras >= 2 and kept >= 500, kept, paras


def test_domain(url):
    """Returns the domain record. Article text is never stored or printed."""
    now = int(time.time())
    try:
        req = urllib.request.Request("https://r.jina.ai/" + url, headers={"User-Agent": UA, "Accept": "text/plain"})
        with urllib.request.urlopen(req, timeout=25) as r:
            body = r.read(400000).decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        return {"ok": 0, "t": now, "why": f"http {e.code}"}
    except Exception as e:  # noqa
        why = "timeout" if "timed out" in str(e).lower() or type(e).__name__ == "TimeoutError" else type(e).__name__
        return {"ok": 0, "t": now, "why": why}
    ok, n, paras = readable_stats(body)
    return {"ok": 1, "t": now, "n": n} if ok else {"ok": 0, "t": now, "why": "short"}


def load_domains(path=DOMAINS_OUT):
    try:
        d = json.load(open(path)).get("d", {})
        return d if isinstance(d, dict) else {}
    except Exception:
        return {}


def run_tests(cands, doms, now, tester=test_domain, sleep=time.sleep, limit=TEST_MAX):
    """cands: candidate items. Test up to `limit` stale/untested domains, most frequent first. Mutates doms."""
    freq, sample = {}, {}
    for i in cands:
        d = domain_of(i["u"])
        if not d or d == "news.google.com" or is_ext(d):
            continue
        freq[d] = freq.get(d, 0) + 1
        if d not in sample or i["ts"] > sample[d]["ts"]:
            sample[d] = i
    due = []
    for d in freq:
        rec = doms.get(d)
        if rec is None or now - rec.get("t", 0) > (OK_TTL if rec.get("ok") else BAD_TTL):
            due.append(d)
    due.sort(key=lambda d: (-freq[d], d))
    for n, d in enumerate(due[:limit]):
        if n:
            sleep(TEST_GAP)
        try:
            rec = tester(sample[d]["u"])
        except Exception as e:  # noqa
            rec = {"ok": 0, "t": now, "why": type(e).__name__}
        doms[d] = rec
        print(f"readable {d}: {'ok n=%s' % rec.get('n') if rec['ok'] else 'no (%s)' % rec.get('why')}")
    return len(due), min(len(due), limit)


# ---------- merge ----------
def merge(per_ticker, now, general=None, doms=None):
    """per_ticker: {sym: [items]}; general: [(items, tickers)] tagged. Returns newest-first capped list."""
    doms = doms or {}
    cutoff = now - DAYS * 86400
    by_url, by_title, items = {}, {}, []

    def add(i, syms, market):
        if not (cutoff <= i["ts"] <= now + 3600) or blocked(domain_of(i["u"])):
            return
        nt = norm_title(i["t"])
        ex = by_url.get(i["u"]) or by_title.get(nt)
        if ex is None:
            ex = {"s": [], "t": i["t"], "u": i["u"], "src": i["src"], "ts": i["ts"]}
            by_url[i["u"]] = ex
            by_title[nt] = ex
            items.append(ex)
        for s in syms:
            if s not in ex["s"]:
                ex["s"].append(s)
        if market:
            ex["m"] = 1
        if i.get("d") and not ex.get("d"):
            ex["d"] = i["d"]
        if ex["src"] in ("", "news.google.com") and i["src"]:
            ex["src"] = i["src"]

    for sym, lst in per_ticker.items():
        for i in lst:
            add(i, [sym], False)
    for i, syms in general or []:
        add(i, syms, True)

    def rank(i):
        return (1 if doms.get(domain_of(i["u"]), {}).get("ok") else 0, i["ts"])

    for i in items:
        if is_ext(domain_of(i["u"])):
            i["x"] = 1
        elif rank(i)[0]:
            i["r"] = 1

    def rank(i):  # readable or external first, then newest
        return (1 if (i.get("r") or i.get("x")) else 0, i["ts"])

    # per-ticker cap, preferring readable then newest
    by_sym = {}
    for i in items:
        for s in i["s"]:
            by_sym.setdefault(s, []).append(i)
    keep = {id(i): set() for i in items}
    for s, lst in by_sym.items():
        for i in sorted(lst, key=rank, reverse=True)[:PER_TICKER]:
            keep[id(i)].add(s)
    out = []
    for i in items:
        i["s"] = sorted(keep[id(i)])
        if i["s"] or i.get("m"):
            out.append(i)
    drop, per_pub = set(), {}
    for i in sorted((i for i in out if not i["s"]), key=rank, reverse=True):
        n = per_pub.get(i["src"], 0)
        per_pub[i["src"]] = n + 1
        if n >= MARKET_PER_PUB:
            drop.add(id(i))
    kept_market = [i for i in sorted((i for i in out if not i["s"]), key=rank, reverse=True) if id(i) not in drop]
    drop |= {id(i) for i in kept_market[MARKET_CAP:]}
    out = [i for i in out if id(i) not in drop]
    seen_dom, capped = {}, []
    for i in sorted(out, key=lambda i: -i["ts"]):
        d = domain_of(i["u"])
        cap = next((v for k, v in DOMAIN_CAP.items() if d == k or d.endswith("." + k)), None)
        seen_dom[d] = seen_dom.get(d, 0) + 1
        if cap is None or seen_dom[d] <= cap:
            capped.append(i)
    out = capped
    if len(out) > TOTAL:
        out = sorted(out, key=rank, reverse=True)[:TOTAL]
    out.sort(key=lambda i: -i["ts"])
    return out


def keep_old_or_write(items, now, path=OUT, dom=None):
    """Write news.json, unless nothing was fetched and an old file exists (then leave it alone). Returns True if written."""
    if not items and os.path.exists(path):
        print("WARNING: no news from any source; keeping existing", path, file=sys.stderr)
        return False
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    doc = {"at": now, "dom": dom or {}, "ext": EXT_DOMAINS, "items": items}
    json.dump(doc, open(path, "w"), separators=(",", ":"), ensure_ascii=False)
    return True


def main():
    now = int(time.time())
    t_start = time.time()
    syms = [s for s in all_symbols() if not s.startswith("^")]
    key = os.environ.get("FINNHUB_KEY", "").strip()
    counts = {"finnhub": 0, "yahoo": 0, "google": 0, "nasdaq": 0}
    errors = {"finnhub": 0, "yahoo": 0, "google": 0, "nasdaq": 0}
    nasdaq_streak = 0
    sym_hint = [""]
    per = {}

    def run(name, fn, *a):
        try:
            r = fn(*a)
            counts[name] += len(r)
            return r
        except Exception as e:  # noqa
            errors[name] += 1
            if name == "nasdaq" and errors[name] <= 3:
                print(f"nasdaq failed ({sym_hint[0]}):", type(e).__name__, getattr(e, "code", ""))
            if name != "nasdaq":
                print(f"{name} failed:", type(e).__name__, file=sys.stderr)
            return []

    for n, s in enumerate(syms):
        got = []
        sym_hint[0] = s
        if key:
            got += run("finnhub", src_finnhub, s, key, now)
        got += run("yahoo", src_yahoo, s)
        if nasdaq_streak < NASDAQ_FAILS_MAX:
            before = errors["nasdaq"]
            got += run("nasdaq", src_nasdaq, s)
            nasdaq_streak = nasdaq_streak + 1 if errors["nasdaq"] > before else 0
        if len(got) < MIN_PRIMARY:
            got += run("google", src_google, s)
        per[s] = got
        if n < len(syms) - 1:
            time.sleep(0.7)

    general = []
    try:
        matchers = build_matchers(syms, load_names())

        def pull(feed):
            name, url = feed
            try:
                return name, parse_rss(http_get(url, timeout=8, retries=0)), None
            except Exception as e:  # noqa
                return name, [], type(e).__name__ + (f" {e.code}" if hasattr(e, "code") else "")

        t0 = time.time()
        feeds = GENERAL_FEEDS + EXT_FEEDS
        with concurrent.futures.ThreadPoolExecutor(max_workers=8) as ex:
            results = list(ex.map(pull, feeds))
        for name, lst, err in results:
            if err:
                print(f"general feed {name}: FAILED ({err})")
                continue
            print(f"general feed {name}: {len(lst)} items")
            for i in lst:
                general.append((i, tag_tickers(i["t"] + " " + i.get("d", ""), matchers)))
        print(f"general feeds: {len(feeds)} fetched in {time.time() - t0:.1f}s")
    except Exception as e:  # noqa
        print("general feeds failed:", type(e).__name__, file=sys.stderr)

    doms = load_domains()
    try:
        cands = [i for lst in per.values() for i in lst] + [g[0] for g in general]
        due, tested = run_tests(cands, doms, now)
        print(f"domains: {len(doms)} known, {due} due, {tested} tested")
        if tested:
            os.makedirs("data", exist_ok=True)
            json.dump({"at": now, "d": doms}, open(DOMAINS_OUT, "w"), separators=(",", ":"))
    except Exception as e:  # noqa
        print("domain tests failed:", type(e).__name__, file=sys.stderr)

    items = merge(per, now, general, doms)
    dom = {d: (1 if r.get("ok") else 0) for d, r in sorted(doms.items()) if not is_ext(d)}
    wrote = keep_old_or_write(items, now, dom=dom)
    msg = sum(1 for i in items if i.get("m"))
    print(f"tickers: {len(syms)}; raw items finnhub={counts['finnhub']} yahoo={counts['yahoo']} google={counts['google']} nasdaq={counts['nasdaq']}; "
          f"source errors finnhub={errors['finnhub']} yahoo={errors['yahoo']} google={errors['google']}; "
          f"news step {time.time() - t_start:.0f}s; nasdaq errors={errors['nasdaq']}; kept {len(items)} (r={sum(1 for i in items if i.get('r'))}, x={sum(1 for i in items if i.get('x'))}, market={msg}); {'written' if wrote else 'not written'}")


if __name__ == "__main__":
    main()
