"""Build per-ticker financials for the charts on each stock page.

usage: build_financials.py <outdir> [SYM ...]   (writes <outdir>/fin/<SYM>.json and <outdir>/index.json)

Statements only change when a company reports, so each stock is re-read after its earnings date, and otherwise
weekly (analyst forecasts drift) or monthly for stocks outside the synced lists and the Discover lists.
"""
import json, os, re, subprocess, sys, tempfile, time, traceback
from build_cache import PAT, collect, save
from fin_lib import due, financials_for
from tickers import all_symbols

DAY = 86400
WEEKLY, MONTHLY, EMPTY_AGE = 7 * DAY, 30 * DAY, 60 * DAY
NOT_COMPANY = re.compile(r"\b(ETF|ETN|Fund|Warrants?|Rights?|Units?|Notes?|Preferred|Debentures?|Bonds?|Acquisition Corp\w*)\b", re.I)


def universe():
    """[(symbol, refresh age)] in priority order: synced lists, Discover lists, then other listed companies."""
    disc = [s for s, _ in collect(json.load(open("data/discover.json")))]
    out = {s: WEEKLY for s in all_symbols() + disc if PAT.match(s)}
    for s, name in json.load(open("data/symbols.json"))["s"]:
        if PAT.match(s) and not NOT_COMPANY.search(name or ""):
            out.setdefault(s, MONTHLY)
    return list(out.items())


def previous():
    """(sym -> saved fin, sym -> time Yahoo had nothing) from the published `financials` branch."""
    repo = os.environ.get("GITHUB_REPOSITORY")
    if not repo:
        return {}, {}
    url = f"https://github.com/{repo}.git"
    if not subprocess.run(["git", "ls-remote", "--heads", url, "financials"], check=True, capture_output=True,
                          timeout=60).stdout.strip():
        return {}, {}  # first run
    # Any failure past this point stops the job: publishing without the old files would erase them.
    tmp = tempfile.mkdtemp(prefix="prevfin")
    subprocess.run(["git", "clone", "-q", "--depth", "1", "-b", "financials", url, tmp], check=True, timeout=300)
    fd = os.path.join(tmp, "fin")
    fins = {f[:-5]: json.load(open(os.path.join(fd, f))) for f in os.listdir(fd)}
    return fins, json.load(open(os.path.join(tmp, "index.json"))).get("empty", {})


def main():
    outdir, only = sys.argv[1], [s.upper() for s in sys.argv[2:]]
    os.makedirs(os.path.join(outdir, "fin"), exist_ok=True)
    fins, empty = previous()
    t0, now = time.time(), int(time.time())
    todo = [(s, 0) for s in only] or [(s, age) for s, age in universe()
                                      if now - empty.get(s, 0) >= EMPTY_AGE and due(fins.get(s), now, age)]
    budget = float(os.environ.get("FIN_SECONDS", "1500"))
    print(f"saved={len(fins)} due={len(todo)}")
    ok = none = fails = 0
    paused = False
    for s, _ in todo:
        if time.time() - t0 > budget:
            print("time budget reached; the rest continue tomorrow")
            break
        try:
            fin = financials_for(s, fins.get(s))
        except Exception as e:  # noqa
            at = traceback.extract_tb(e.__traceback__)[-1]
            print("failed", s, type(e).__name__, str(e)[:80], f"{os.path.basename(at.filename)}:{at.lineno}", file=sys.stderr)
            fails += 1
            if fails >= 6:
                if paused:
                    print("stopped: Yahoo keeps refusing", file=sys.stderr)
                    break
                time.sleep(60)
                paused, fails = True, 0
            continue
        fails = 0
        if fin:
            fins[s] = fin
            empty.pop(s, None)
            ok += 1
        elif s not in fins:
            empty[s] = now
            none += 1
        time.sleep(0.2)
    for s, fin in fins.items():
        save(os.path.join(outdir, "fin", s + ".json"), fin)
    save(os.path.join(outdir, "index.json"), {"at": now, "n": len(fins), "empty": empty})
    print(f"refreshed={ok} nothing={none} files={len(fins)} seconds={time.time() - t0:.0f}")


if __name__ == "__main__":
    main()
