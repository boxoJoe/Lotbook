"""Fetch recent headlines for the tracked tickers into data/news.json (read by the Lotbook page).

Sources per ticker: Finnhub company news (if FINNHUB_KEY is set), Yahoo Finance RSS, and Google News RSS
as a fallback when the first two give fewer than 3 items. Stdlib only. A failing source never fails the run.
"""
import datetime, email.utils, html, json, os, re, sys, time
import urllib.parse, urllib.request
import xml.etree.ElementTree as ET
from tickers import all_symbols

DAYS = 7
PER_TICKER = 25
TOTAL = 400
MIN_PRIMARY = 3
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


def safe_url(u):
    u = (u or "").strip()
    return u if re.match(r"^https?://", u, re.I) else ""


def parse_date(s):
    try:
        d = email.utils.parsedate_to_datetime(s)
        if d.tzinfo is None:
            d = d.replace(tzinfo=datetime.timezone.utc)
        return int(d.timestamp())
    except Exception:
        return 0


def parse_rss(xml_bytes, google=False):
    """RSS bytes -> list of {t,u,src,ts}."""
    out = []
    root = ET.fromstring(xml_bytes)
    for it in root.iter("item"):
        title = clean(it.findtext("title"))
        url = safe_url(it.findtext("link"))
        ts = parse_date(it.findtext("pubDate") or "")
        src = clean(it.findtext("source"))
        if google and not src and " - " in title:
            title, src = title.rsplit(" - ", 1)
        elif google and src and title.endswith(" - " + src):
            title = title[: -len(src) - 3]
        if not src:
            src = "Yahoo Finance" if not google else ""
        if title and url and ts:
            item = {"t": title.strip(), "u": url, "src": src.strip(), "ts": ts}
            desc = summary(it.findtext("description"), item["t"])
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
            item = {"t": title, "u": url, "src": clean(a.get("source")), "ts": ts}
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


def src_google(sym):
    q = urllib.parse.urlencode({"q": f"{sym} stock when:7d", "hl": "en-US", "gl": "US", "ceid": "US:en"})
    return parse_rss(http_get("https://news.google.com/rss/search?" + q), google=True)


def merge(per_ticker, now):
    """per_ticker: {sym: [items]} -> final newest-first list with merged ticker lists, caps applied."""
    cutoff = now - DAYS * 86400
    by_url, by_title, items = {}, {}, []
    for sym, lst in per_ticker.items():
        # cap per ticker: newest 25 recent items
        recent = sorted((i for i in lst if cutoff <= i["ts"] <= now + 3600), key=lambda i: -i["ts"])
        kept = 0
        for i in recent:
            if kept >= PER_TICKER:
                break
            nt = norm_title(i["t"])
            ex = by_url.get(i["u"]) or by_title.get(nt)
            if ex:
                if sym not in ex["s"]:
                    ex["s"].append(sym)
                    kept += 1
                continue
            item = {"s": [sym], "t": i["t"], "u": i["u"], "src": i["src"], "ts": i["ts"]}
            if i.get("d"):
                item["d"] = i["d"]
            by_url[i["u"]] = item
            by_title[nt] = item
            items.append(item)
            kept += 1
    items.sort(key=lambda i: -i["ts"])
    for i in items:
        i["s"].sort()
    return items[:TOTAL]


def keep_old_or_write(items, now, path=OUT):
    """Write news.json, unless nothing was fetched and an old file exists (then leave it alone). Returns True if written."""
    if not items and os.path.exists(path):
        print("WARNING: no news from any source; keeping existing", path, file=sys.stderr)
        return False
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    json.dump({"at": now, "items": items}, open(path, "w"), separators=(",", ":"), ensure_ascii=False)
    return True


def main():
    now = int(time.time())
    syms = [s for s in all_symbols() if not s.startswith("^")]
    key = os.environ.get("FINNHUB_KEY", "").strip()
    counts = {"finnhub": 0, "yahoo": 0, "google": 0}
    errors = {"finnhub": 0, "yahoo": 0, "google": 0}
    per = {}

    def run(name, fn, *a):
        try:
            r = fn(*a)
            counts[name] += len(r)
            return r
        except Exception as e:  # noqa
            errors[name] += 1
            print(f"{name} failed:", type(e).__name__, file=sys.stderr)
            return []

    for n, s in enumerate(syms):
        got = []
        if key:
            got += run("finnhub", src_finnhub, s, key, now)
        got += run("yahoo", src_yahoo, s)
        if len(got) < MIN_PRIMARY:
            got += run("google", src_google, s)
        per[s] = got
        if n < len(syms) - 1:
            time.sleep(0.7)

    items = merge(per, now)
    wrote = keep_old_or_write(items, now)
    print(f"tickers: {len(syms)}; raw items finnhub={counts['finnhub']} yahoo={counts['yahoo']} google={counts['google']}; "
          f"source errors finnhub={errors['finnhub']} yahoo={errors['yahoo']} google={errors['google']}; "
          f"kept {len(items)}; {'written' if wrote else 'not written'}")


if __name__ == "__main__":
    main()
