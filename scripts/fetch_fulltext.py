"""Reader vault: pull article text for the news list and save it ENCRYPTED.

Same method as the owner's other app: the text is extracted here on the runner
(reader-mode extraction, then the JSON-LD articleBody publishers embed), then
sealed with the owner's passphrase (repo secret READER_KEY; AES-256-GCM, key
from PBKDF2-SHA256). Only the ciphertext is published; the app decrypts it on
the device. Subscription outlets (x:1) are never fetched. Nothing is written
without READER_KEY, and article text is never printed.

  python scripts/fetch_fulltext.py OUT_DIR
"""
import base64, gzip, json, os, re, sys, time, urllib.request
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urlparse

NEWS = "data/news.json"
NAME = "news_full.enc.json"
ITER = 250_000
MAX_NEW = int(os.environ.get("FULLTEXT_MAX", "90"))
BUDGET = 150          # seconds for fetching
RETRY_MISS = 12 * 3600
UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.4 Safari/605.1.15"
JUNK = re.compile(r"^(see more|read more|related|advertisement|subscribe|sign up|sign in|follow us|click here|getty images|photo:|credit:|share this|copyright|©|by clicking|we use cookies)", re.I)


def get(url, timeout=12):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "text/html,application/xhtml+xml,*/*;q=0.8", "Accept-Language": "en-US,en;q=0.9"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read(3_000_000).decode(r.headers.get_content_charset() or "utf-8", "replace")


def tidy(paras):
    out = []
    for p in paras:
        p = re.sub(r"\s+", " ", p or "").strip()
        if len(p) < 2 or JUNK.match(p):
            continue
        if len(p) <= 40 and not re.search(r"[.!?”\"’)]$", p):
            continue
        out.append(p[:4000])
    return out[:150]


def enough(paras):
    return bool(paras) and len(" ".join(paras).split()) > 120


def from_page(html, url):
    import trafilatura
    text = trafilatura.extract(html, url=url, include_comments=False, include_tables=False, favor_precision=True)
    return tidy(text.split("\n")) if text else None


def from_jsonld(html):
    def walk(n):
        if isinstance(n, dict):
            b = n.get("articleBody")
            if isinstance(b, str) and len(b) > 600:
                return b
            n = list(n.values())
        if isinstance(n, list):
            for v in n:
                r = walk(v)
                if r:
                    return r
        return None
    for m in re.finditer(r"<script[^>]+application/ld\+json[^>]*>(.*?)</script>", html, re.S | re.I):
        try:
            b = walk(json.loads(m.group(1)))
        except Exception:
            continue
        if b:
            return tidy(re.split(r"\n+|(?<=[.!?”\"])\s{2,}", b))
    return None


def extract(url):
    try:
        html = get(url)
    except Exception:
        return None
    for fn in (lambda: from_page(html, url), lambda: from_jsonld(html)):
        try:
            p = fn()
            if enough(p):
                return p
        except Exception:
            pass
    return None


def _key(passphrase, salt):
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC
    return PBKDF2HMAC(algorithm=hashes.SHA256(), length=32, salt=salt, iterations=ITER).derive(passphrase.encode())


def seal(passphrase, obj):
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    salt, iv = os.urandom(16), os.urandom(12)
    raw = gzip.compress(json.dumps(obj, separators=(",", ":"), ensure_ascii=False).encode(), 9)
    data = AESGCM(_key(passphrase, salt)).encrypt(iv, raw, None)
    b = lambda x: base64.b64encode(x).decode()
    return {"v": 1, "gz": 1, "salt": b(salt), "iv": b(iv), "data": b(data)}


def unseal(passphrase, v):
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    d = base64.b64decode
    raw = AESGCM(_key(passphrase, d(v["salt"]))).decrypt(d(v["iv"]), d(v["data"]), None)
    return json.loads(gzip.decompress(raw) if v.get("gz") else raw)


def previous(passphrase):
    repo = os.environ.get("GITHUB_REPOSITORY")
    if not repo:
        return {}
    try:
        v = json.loads(get(f"https://raw.githubusercontent.com/{repo}/reader/{NAME}?t={int(time.time())}", 20))
        return unseal(passphrase, v)
    except Exception as e:
        print("no previous vault reused:", type(e).__name__)
        return {}


def main():
    out_dir = sys.argv[1] if len(sys.argv) > 1 else "reader_out"
    key = (os.environ.get("READER_KEY") or "").strip()
    now = int(time.time())
    items = [i for i in json.load(open(NEWS)).get("items", []) if not i.get("x") and str(i.get("u", "")).startswith("http")]
    urls = list(dict.fromkeys(i["u"] for i in items))
    old = previous(key) if key else {}
    text = {u: p for u, p in (old.get("t") or {}).items() if u in urls}
    miss = {u: t for u, t in (old.get("miss") or {}).items() if u in urls and now - t < RETRY_MISS}
    # stories about tracked stocks first, then newest
    rank = {i["u"]: (0 if i.get("s") else 1, -i.get("ts", 0)) for i in reversed(items)}
    todo = sorted((u for u in urls if u not in text and u not in miss), key=lambda u: rank[u])[: MAX_NEW if key else 12]
    t0, got, per = time.time(), 0, {}
    def work(u):
        return (u, extract(u)) if time.time() - t0 < BUDGET else (u, "skip")
    with ThreadPoolExecutor(6) as ex:
        for u, p in ex.map(work, todo):
            if p == "skip":
                continue
            d = urlparse(u).hostname or "?"
            a = per.setdefault(d.removeprefix("www."), [0, 0])
            if p:
                text[u] = p; got += 1; a[0] += 1
            else:
                miss[u] = now; a[1] += 1
    print(f"reader: tried {len(todo)}, got {got}, kept {len(text)} of {len(urls)} articles, {time.time() - t0:.0f}s")
    print("by publisher (ok/failed):", ", ".join(f"{d} {a}/{b}" for d, (a, b) in sorted(per.items())))
    if not key:
        print("READER_KEY is not set: dry run only, nothing saved")
        return
    os.makedirs(out_dir, exist_ok=True)
    v = seal(key, {"at": now, "t": text, "miss": miss})
    v.update(at=now, n=len(text))
    json.dump(v, open(os.path.join(out_dir, NAME), "w"), separators=(",", ":"))
    print(f"vault: {len(text)} articles, {os.path.getsize(os.path.join(out_dir, NAME)) // 1024} KB encrypted")


if __name__ == "__main__":
    main()
