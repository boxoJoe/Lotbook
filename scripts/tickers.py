"""Shared ticker gathering for the Lotbook fetch scripts (symbols.txt + synced Gist lots/watchlist)."""
import json, os, sys


def file_symbols(path="symbols.txt"):
    try:
        return [s.strip().upper() for s in open(path) if s.strip() and not s.startswith("#")]
    except OSError:
        return []


def symbols_from_doc(doc):
    """Ticker symbols from a synced Gist document: every lot, plus non-deleted watchlist entries."""
    if not isinstance(doc, dict):
        return []
    found = set()
    for l in doc.get("lots") or []:
        if isinstance(l, dict) and l.get("sym"):
            found.add(str(l["sym"]).upper())
    for w in doc.get("watch") or []:
        if isinstance(w, dict) and w.get("sym") and not w.get("deleted"):
            found.add(str(w["sym"]).upper())
    return sorted(found)


def gist_symbols():
    """Tickers from the app's synced Gist (ID kept in the LOTBOOK_GIST repository secret)."""
    gid = os.environ.get("LOTBOOK_GIST", "").strip()
    if not gid:
        return []
    import urllib.request
    try:
        url = f"https://gist.githubusercontent.com/{os.environ.get('GITHUB_REPOSITORY_OWNER','')}/{gid}/raw/lotbook.json"
        with urllib.request.urlopen(url, timeout=20) as r:
            doc = json.load(r)
        found = symbols_from_doc(doc)
        print(f"tickers from synced lots and watchlist: {len(found)}")
        return found
    except Exception as e:
        print("could not read synced lots:", type(e).__name__, file=sys.stderr)
        return []


def all_symbols():
    """symbols.txt plus Gist tickers, de-duplicated, order preserved (no index symbols)."""
    return list(dict.fromkeys(file_symbols() + gist_symbols()))
