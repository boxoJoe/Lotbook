"""Latest quote for every ticker in data/symbols.json, for people whose tickers the price job does not follow.

usage: fetch_quotes.py <outdir>   (writes <outdir>/quotes/<first letter>.json and <outdir>/index.json)

Each file is {"at": unix time, "f": [field names], "q": {"SYM": [values in that order]}}. The page downloads
only the letters it needs. No holdings are read here: the list is the public US ticker directory.
"""
import json, os, re, sys, time
from yfinance.data import YfData

URL = "https://query1.finance.yahoo.com/v7/finance/quote"
FIELDS = {
    "price": "regularMarketPrice", "prev": "regularMarketPreviousClose", "open": "regularMarketOpen",
    "hi": "regularMarketDayHigh", "lo": "regularMarketDayLow", "hi52": "fiftyTwoWeekHigh", "lo52": "fiftyTwoWeekLow",
}
CHUNK = 500
MIN_SHARE = 0.8  # publish nothing if fewer than this share of tickers came back


def yahoo_alias(sym):
    """Yahoo's spelling of a unit, warrant, right or preferred share (AAC-U -> AAC-UN, BAC-M -> BAC-PM)."""
    m = re.match(r"^([A-Z]+)-([A-Z])$", sym)
    if not m:
        return None
    base, c = m.groups()
    return f"{base}-" + {"U": "UN", "W": "WT", "R": "RT"}.get(c, "P" + c)


def fetch(client, syms):
    """Yahoo symbol -> row, for the symbols that have a price."""
    out = {}
    for i in range(0, len(syms), CHUNK):
        chunk = syms[i:i + CHUNK]
        for attempt in range(3):
            try:
                r = client.get(URL, params={"symbols": ",".join(chunk), "fields": ",".join(FIELDS.values())})
                for q in r.json()["quoteResponse"]["result"]:
                    if q.get("regularMarketPrice"):
                        out[q["symbol"]] = [None if q.get(f) is None else round(float(q[f]), 4) for f in FIELDS.values()]
                break
            except Exception as e:  # noqa
                print("chunk failed", i, type(e).__name__, file=sys.stderr)
                time.sleep(5 + attempt * 10)
        time.sleep(0.3)
    return out


def main():
    outdir = sys.argv[1]
    syms = [s for s, _ in json.load(open("data/symbols.json"))["s"]]
    client = YfData()
    rows = fetch(client, syms)
    aliases = {s: yahoo_alias(s) for s in syms if s not in rows and yahoo_alias(s)}
    second = fetch(client, sorted(set(aliases.values()))) if aliases else {}
    rows.update({s: second[a] for s, a in aliases.items() if a in second})
    missing = [s for s in syms if s not in rows]
    print(f"priced {len(syms) - len(missing)}/{len(syms)}; missing: {' '.join(missing[:60])}")
    if len(rows) < MIN_SHARE * len(syms):
        print("too few quotes, not publishing", file=sys.stderr)
        sys.exit(1)

    at = int(time.time())
    shards = {}
    for s in syms:
        if s in rows:
            shards.setdefault(s[0], {})[s] = rows[s]
    os.makedirs(os.path.join(outdir, "quotes"), exist_ok=True)
    for letter, q in shards.items():
        with open(os.path.join(outdir, "quotes", letter + ".json"), "w") as f:
            json.dump({"at": at, "f": list(FIELDS), "q": q}, f, separators=(",", ":"), allow_nan=False)
    with open(os.path.join(outdir, "index.json"), "w") as f:
        json.dump({"at": at, "n": len(syms) - len(missing)}, f)


if __name__ == "__main__":
    main()
