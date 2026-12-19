"""Fetch quotes and price history for symbols.txt into data/prices.json (used by the Lotbook page)."""
import json, time, urllib.request, urllib.parse, datetime, sys, os

INDICES = ["^GSPC", "^IXIC", "^DJI", "^RUT"]
HOSTS = ["https://query1.finance.yahoo.com", "https://query2.finance.yahoo.com"]
UA = {"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"}


def chart(sym, rng, iv):
    q = urllib.parse.urlencode({"range": rng, "interval": iv, "includePrePost": "false"})
    last = None
    for attempt in range(3):
        for h in HOSTS:
            url = f"{h}/v8/finance/chart/{urllib.parse.quote(sym)}?{q}"
            try:
                with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=20) as r:
                    j = json.load(r)
                res = j["chart"]["result"][0]
                return res
            except Exception as e:  # noqa
                last = e
        time.sleep(2 + attempt * 3)
    raise RuntimeError(f"{sym} {rng}: {last}")


def series(res):
    off = res["meta"].get("gmtoffset", 0) or 0
    q = res["indicators"]["quote"][0]
    t, c, h, l, o = [], [], [], [], []
    for i, ts in enumerate(res.get("timestamp") or []):
        cl = q["close"][i]
        if cl is None:
            continue
        t.append(datetime.datetime.utcfromtimestamp(ts + off).strftime("%Y-%m-%d"))
        c.append(round(cl, 4))
        h.append(q["high"][i] if q["high"][i] is not None else cl)
        l.append(q["low"][i] if q["low"][i] is not None else cl)
        o.append(q["open"][i] if q["open"][i] is not None else cl)
    return t, c, h, l, o


def main():
    syms = [s.strip().upper() for s in open("symbols.txt") if s.strip() and not s.startswith("#")]
    syms = list(dict.fromkeys(syms + INDICES))
    path = "data/prices.json"
    old = {}
    if os.path.exists(path):
        try:
            old = json.load(open(path))
        except Exception:
            old = {}
    out = {"at": int(time.time()), "q": {}, "d": {}, "i": {}, "w": {}}
    now = datetime.datetime.utcnow()
    need_weekly = not old.get("w") or now.hour == 22 or os.environ.get("FULL") == "1"
    fails = 0
    for s in syms:
        try:
            r1 = chart(s, "1d", "5m")
            m = r1["meta"]
            _, c1, h1, l1, o1 = series(r1)
            q = {
                "name": m.get("longName") or m.get("shortName") or s,
                "price": m.get("regularMarketPrice"),
                "prev": m.get("chartPreviousClose") or m.get("previousClose"),
                "open": o1[0] if o1 else None,
                "hi": m.get("regularMarketDayHigh") or (max(h1) if h1 else None),
                "lo": m.get("regularMarketDayLow") or (min(l1) if l1 else None),
                "hi52": m.get("fiftyTwoWeekHigh"),
                "lo52": m.get("fiftyTwoWeekLow"),
                "mstate": m.get("marketState", ""),
                "mtime": m.get("regularMarketTime"),
            }
            out["i"][s] = [round(x, 4) for x in c1]
            rd = chart(s, "1y", "1d")
            t, c, h, l, _ = series(rd)
            out["d"][s] = {"t": t, "c": c}
            if h:
                q["hi52"] = q["hi52"] or max(h)
                q["lo52"] = q["lo52"] or min(l)
            out["q"][s] = q
            if need_weekly:
                rw = chart(s, "5y", "1wk")
                tw, cw, *_ = series(rw)
                out["w"][s] = {"t": tw, "c": cw}
            elif s in old.get("w", {}):
                out["w"][s] = old["w"][s]
        except Exception as e:
            fails += 1
            print("FAILED", s, e, file=sys.stderr)
            for k in ("q", "d", "i", "w"):
                if s in old.get(k, {}):
                    out[k][s] = old[k][s]
        time.sleep(0.4)
    if fails == len(syms):
        print("All symbols failed; keeping old file", file=sys.stderr)
        sys.exit(1)
    os.makedirs("data", exist_ok=True)
    json.dump(out, open(path, "w"), separators=(",", ":"))
    print(f"ok: {len(syms) - fails}/{len(syms)} symbols")


main()
