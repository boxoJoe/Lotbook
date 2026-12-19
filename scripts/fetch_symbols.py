"""US-listed ticker directory for in-app search -> data/symbols.json."""
import json, os, re, sys, time
import urllib.request

OUT = "data/symbols.json"
UA = "Mozilla/5.0 (compatible; lotbook-symbols)"
NASDAQ = "https://www.nasdaqtrader.com/dynamic/symdir/nasdaqlisted.txt"
OTHER = "https://www.nasdaqtrader.com/dynamic/symdir/otherlisted.txt"
SEC = "https://www.sec.gov/files/company_tickers.json"
OK = re.compile(r"^[A-Z][A-Z.\-]{0,9}$")
NOISE = [
    r"\s+-\s+(Class\s+\w+\s+)?(Common|Ordinary)\s+(Stock|Shares)\b.*$", r"\s+-\s+American Depositary.*$",
    r"\s+-\s+Depositary Shares.*$", r"\s+-\s+Units?\b.*$", r"\s+-\s+Warrants?\b.*$",
    r"\s+Common Stock$", r"\s+Class\s+[A-Z]\s+Ordinary Shares$", r"\s+Ordinary Shares$", r"\s+Common Shares$",
    r"\s+American Depositary Shares?.*$",
]


def get(url):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.read().decode("utf-8", "replace")


def clean(n):
    n = n.strip()
    for p in NOISE:
        n = re.sub(p, "", n, flags=re.I).strip()
    n = re.sub(r"\s+", " ", n)
    return n[:48].rstrip()


def parse(text, sym_col, name_col, test_col, etf_col=None):
    rows = text.splitlines()
    head = rows[0].split("|")
    ix = {h: i for i, h in enumerate(head)}
    out = []
    for line in rows[1:]:
        if line.startswith("File Creation Time"):
            continue
        f = line.split("|")
        if len(f) < len(head):
            continue
        if f[ix[test_col]].strip() == "Y":
            continue
        sym = f[ix[sym_col]].strip().upper().replace("$", ".").replace(".", "-")
        if not OK.match(sym.replace("-", ".")) or sym.endswith("-"):
            continue
        out.append((sym, clean(f[ix[name_col]])))
    return out


def from_nasdaqtrader():
    a = parse(get(NASDAQ), "Symbol", "Security Name", "Test Issue")
    b = parse(get(OTHER), "ACT Symbol", "Security Name", "Test Issue")
    return a + b


def from_sec():
    d = json.loads(get(SEC))
    out = []
    for v in d.values():
        s = str(v.get("ticker", "")).upper().replace(".", "-")
        if OK.match(s.replace("-", ".")):
            out.append((s, clean(str(v.get("title", "")).title())))
    return out


def main():
    rows = []
    for name, fn in (("nasdaqtrader", from_nasdaqtrader), ("sec", from_sec)):
        try:
            rows = fn()
            if len(rows) > 1000:
                print("source:", name)
                break
        except Exception as e:  # noqa
            print(name, "failed:", type(e).__name__, e, file=sys.stderr)
            rows = []
    if len(rows) < 1000:
        print("no usable symbol list; keeping existing file", file=sys.stderr)
        return
    d = {}
    for s, n in rows:
        d.setdefault(s, n)
    s = [[k, d[k]] for k in sorted(d)]
    os.makedirs("data", exist_ok=True)
    json.dump({"at": int(time.time()), "s": s}, open(OUT, "w"), separators=(",", ":"), ensure_ascii=False)
    print("symbols:", len(s))


if __name__ == "__main__":
    main()
