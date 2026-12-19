"""Analyst ratings, price targets and per-firm targets for tracked tickers -> data/analyst.json."""
import json, os, sys, time
from tickers import all_symbols
from analyst_lib import analyst_for

OUT = "data/analyst.json"


def main():
    syms = [s for s in all_symbols() if not s.startswith("^")]
    a, two = {}, 0
    for n, s in enumerate(syms):
        try:
            an = analyst_for(s)
            if an:
                a[s] = an
                if len(an.get("firms", [])) >= 2:
                    two += 1
        except Exception as e:  # noqa
            print("FAILED", s, type(e).__name__, file=sys.stderr)
        time.sleep(0.4)
    print(f"analyst: {len(a)}/{len(syms)} tickers ok, {two} with >=2 firm targets")
    if not a:
        print("no analyst data; keeping existing file", file=sys.stderr)
        return
    os.makedirs("data", exist_ok=True)
    json.dump({"at": int(time.time()), "a": a}, open(OUT, "w"), separators=(",", ":"), allow_nan=False)


if __name__ == "__main__":
    main()
