import os,json,gzip,re,time,urllib.request,xml.etree.ElementTree as ET
UA="Lotbook stock tracker "+os.environ.get("SEC_CONTACT","").strip()
def get(u):
    time.sleep(.15)
    try:
        with urllib.request.urlopen(urllib.request.Request(u,headers={"User-Agent":UA,"Accept-Encoding":"gzip"}),timeout=40) as f:
            b=f.read(); return gzip.decompress(b) if b[:2]==b"\x1f\x8b" else b
    except Exception as e: print("ERR",u,type(e).__name__,getattr(e,"code","")); return b""
print("contact set",bool(os.environ.get("SEC_CONTACT","").strip()))
b=get("https://www.sec.gov/files/company_tickers.json")
if not b: raise SystemExit
cik={v["ticker"]:v["cik_str"] for v in json.loads(b).values()}
for s in "AAPL ASX TSM JPM AMD KO MNSO NVDA CRS MU BRK-B AMZN MSFT NKE CCJ ADBE HWM".split():
    c=cik.get(s)
    r=json.loads(get(f"https://data.sec.gov/submissions/CIK{c:010d}.json") or "{}").get("filings",{}).get("recent",{})
    i=next((i for i,f in enumerate(r.get("form",[])) if f in("10-K","20-F","40-F")),None)
    if i is None: print("==",s,"none"); continue
    p=r["primaryDocument"][i]; base=f"https://www.sec.gov/Archives/edgar/data/{c}/{r['accessionNumber'][i].replace('-','')}/"
    x=get(base+p.replace(".htm","_htm.xml")); print("==",s,c,r["form"][i],p,r["reportDate"][i],len(x))
    if not x:
        print([q["name"] for q in json.loads(get(base+"index.json") or '{"directory":{"item":[]}}')["directory"]["item"]][:25]); continue
    root=ET.fromstring(x); X="{http://www.xbrl.org/2003/instance}"; D="{http://xbrl.org/2006/xbrldi}"; ctx={}
    for e in root.iter(X+"context"):
        a,z=e.find(f"{X}period/{X}startDate"),e.find(f"{X}period/{X}endDate")
        if a is None: continue
        ctx[e.get("id")]=(a.text.strip()[:10],z.text.strip()[:10],tuple(sorted((m.get("dimension"),m.text.strip()) for m in e.iter(D+"explicitMember"))))
    rows={}
    for e in root:
        n=e.tag.split("}")[-1]; k=ctx.get(e.get("contextRef"))
        if k and k[1]==r["reportDate"][i] and int(k[1][:4])-int(k[0][:4])<=1 and (k[1][5:7]==k[0][5:7] or k[0][5:]<"01-05" or abs(int(k[1][5:7])-int(k[0][5:7])) in(1,11)) and re.search(r"Revenue|SalesRevenue",n) and not re.search(r"Cost|Percent|Deferred|Tax(es)?Paid|Unbilled",n) and len(k[2])<=2 and e.text:
            if len(k[2])==0 or re.search("Segment|Geograph|Product|Consolidation",str(k[2])): rows[(n,k[2])]=e.text
    for (n,d),v in list(rows.items())[:70]: print(n,[f"{a.split(':')[-1]}={m}" for a,m in d],v)
