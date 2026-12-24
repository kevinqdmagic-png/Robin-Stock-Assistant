"""Reproducible appendix for the 2026-12-24 independent volume/price study."""
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from pathlib import Path
from collections import Counter
from statistics import mean, median
from urllib.request import Request, urlopen
from urllib.parse import urlencode
from zoneinfo import ZoneInfo
import gzip, json, math, re, sys

ROOT=Path(__file__).resolve().parent
if ROOT.name=="scripts": ROOT=ROOT.parent
sys.path.insert(0,str(ROOT/"scripts"))
import publish_volume_price_20261104 as vp
import build_market_review_20261221 as market

T,D,EXIT="2026-12-24","2026-12-25","2026-12-28"
CN=ZoneInfo("Asia/Shanghai")
def stamp(): return datetime.now(CN).isoformat(timespec="seconds")
START=stamp()
vp.T=T
OUT="docs/research/volume-price-20261224-evidence.json.gz"
RID="volume-price-20261224-close-v1"
HID="volume-price-20261214-followup-20261224-v1"
SNAP="docs/research/market-review-20261224-sina-full-compact.json.gz"
FULL=lambda d:f"backend/data/sina_daily_full/{d}.json"
Q="https://qt.gtimg.cn/q="
K="https://quotes.sina.cn/cn/api/jsonp_v2.php/var%20_vp=/CN_MarketDataService.getKLineData"
IND="https://money.finance.sina.com.cn/corp/go.php/vCI_CorpOtherInfo/stockid/{}/menu_num/2.phtml"
CAL="https://big5.sse.com.cn/site/cht/www.sse.com.cn/disclosure/announcement/general/c/c_20251222_10802507.shtml"
def load(rel):
    p=ROOT/rel
    if p.suffix==".gz": return json.loads(gzip.decompress(p.read_bytes()))
    if p.exists(): return json.loads(p.read_text())
    return json.loads(gzip.decompress(Path(str(p)+".gz").read_bytes()))
def save(rel,obj):
    p=ROOT/rel
    s=json.dumps(obj,ensure_ascii=False,separators=(",",":"))
    if p.suffix==".gz": p.write_bytes(gzip.compress(s.encode(),mtime=0))
    else: p.write_text(s+"\n",encoding="utf-8")
def fetch(url,enc="utf-8"):
    req=Request(url,headers={"User-Agent":"Mozilla/5.0","Referer":"https://finance.sina.com.cn/"})
    with urlopen(req,timeout=12) as r: return r.read().decode(enc,errors="replace")
def symbol(c): return ("sh" if c.startswith("6") else "sz")+c
def code(x): return x["code"].split(".")[-1]
def batch(keys, fn, workers):
    ok,err={},{}
    with ThreadPoolExecutor(max_workers=workers) as a:
        for_id={a.submit(fn,k):k for k in keys}
        for f in as_completed(for_id):
            k=for_id[f]
            try: ok[k]=f.result()
            except Exception as e: err[k]=f"{type(e).__name__}: {str(e)[:180]}"
    return ok,err
def industry(c):
    url=IND.format(c)
    m=re.search(r'<td[^>]*class="ct"[^>]*>([^<]+)</td>\s*<td[^>]*class="ct"[^>]*><a[^>]*>点击查看</a>',fetch(url,"gb18030"),re.S)
    if not m: raise ValueError("sina_industry_missing")
    return m[1].strip()
def validate_bars(xs, key):
    for x in xs:
        if not (all(math.isfinite(x[k]) for k in ("open","high","low","close","volume"))
            and 0<x["low"]<=min(x["open"],x["close"])<=max(x["open"],x["close"])<=x["high"] and x["volume"]>=0):
            raise ValueError("invalid OHLCV")
    if [x[key] for x in xs]!=sorted({x[key] for x in xs}): raise ValueError("unordered or duplicate bars")
def five(c):
    url=f"{K}?symbol={symbol(c)}&scale=5&ma=no&datalen=48"
    raw=fetch(url)
    m=re.search(r"=\((\[.*\])\)\s*;?\s*$",raw,re.S)
    if not m: raise ValueError("sina five-minute JSONP missing")
    xs=[{"time":x["day"],**{k:float(x[k]) for k in ("open","high","low","close","volume")}}
        for x in json.loads(m[1]) if x["day"].startswith(T)]
    validate_bars(xs,"time")
    if len(xs)!=48 or xs[0]["time"][11:16]!="09:35" or xs[-1]["time"][11:16]!="15:00":
        raise ValueError(f"T five-minute coverage {len(xs)}/48")
    return {"url":url,"bars":xs}
def east_probe(c,scale):
    url="https://push2his.eastmoney.com/api/qt/stock/kline/get?"+urlencode(
        {"secid":("1." if c.startswith("6") else "0.")+c,"klt":scale,"fqt":0,
         "beg":T.replace("-",""),"end":T.replace("-",""),"lmt":100,
         "fields1":"f1,f2,f3,f4,f5,f6","fields2":"f51,f52,f53,f54,f55,f56,f57"})
    try:
        obj=json.loads(fetch(url)); data=obj.get("data") or {}
        raw=[row for row in data.get("klines",[]) if row.startswith(T)]
        if len(raw)!=(1 if scale==101 else 48): raise ValueError(f"rc={obj.get('rc')}; same-date bars={len(raw)}")
        rows=[]
        for line in raw:
            day,o,cl,h,l,v,m=line.split(",")[:7]
            rows.append({"time":day,"open":float(o),"high":float(h),"low":float(l),"close":float(cl),"volume":float(v)*100,"amount":float(m)})
        validate_bars(rows,"time")
        return {"ok":True,"url":url,"rows":rows,"scale":scale,"unit":"shares converted from lots; amount yuan"}
    except Exception as e: return {"ok":False,"url":url,"scale":scale,"error":f"{type(e).__name__}: {e}"}
def fmt(x,n=2): return "缺" if x is None else f"{x:.{n}f}"
def head(d,s): return f"研究交易日：{d}｜发布时间：北京时间 {s[:16].replace('T',' ')}（UTC+8）"

def main():
    snap=load(SNAP)
    assert snap["trade_date"]==T
    prev={code(x):x for x in load(FULL("2026-12-23"))["rows"]}
    cur={code(x):x for x in (dict(zip(snap["fields"],v)) for v in snap["rows"])}
    assert len(cur)==snap["coverage"]["verified"] and all(re.fullmatch(r"(?:6\d{5}|00\d{4}|30\d{4})",c) for c in cur)
    for c,x in cur.items(): x["name"]=prev.get(c,{}).get("name",c)
    broad,full=vp.freeze_broad(list(cur.values()),prev,set(cur))
    frozen=stamp()
    keys=[x["code6"] for x in broad]
    print("universe/broad",len(cur),len(full),len(keys),flush=True)
    with ThreadPoolExecutor(max_workers=2) as p:
        hf=p.submit(batch,keys,lambda c:vp.fetch_history(c,2),16)
        sf=p.submit(batch,keys,industry,10)
        hist,herr=hf.result()
        metrics=[]
        for c in keys:
            if c not in hist: continue
            try:
                xs=hist[c]["bars"]; validate_bars(xs,"date")
                if any(abs(xs[-1][k]-cur[c][k])>.011 for k in ("open","high","low","close")):
                    raise ValueError("Sina daily OHLC does not match frozen T close snapshot")
                if abs(xs[-1]["volume"]-cur[c]["volume"])>max(100,.005*cur[c]["volume"]):
                    raise ValueError("Sina daily volume disagrees with frozen T close snapshot")
                m=vp.metrics(hist[c],cur[c]); m["name"]=cur[c]["name"]; m["amount_yuan"]=cur[c]["amount"]
                if len(xs)<120: m["position120"]=None
                if len(xs)<60: m["position60"]=None
                m["failed_breakout"]=m["previous20_high"] is not None and m["high"]>m["previous20_high"]>=m["close"]
                ceiling=m["previous20_high"]
                m["daily_retest_proxy"]=bool(ceiling and xs[-2]["close"]>ceiling*.98 and
                    m["low"]<=ceiling<=m["close"] and xs[-1]["volume"]<xs[-2]["volume"])
                metrics.append(m)
            except ValueError as e: herr[c]=str(e)
        deep=vp.select_deep(metrics)
        deep_frozen=stamp()
        dc=[x["code"] for x in deep]
        print("daily/deep",len(metrics),len(dc),herr,flush=True)
        with ThreadPoolExecutor(max_workers=3) as tasks:
            minute_task=tasks.submit(batch,dc,five,8)
            quote_task=tasks.submit(fetch,Q+",".join(map(symbol,dc)),"gb18030")
            probe_task=tasks.submit(batch,[("603667",101),("688836",5)],lambda k:east_probe(*k),2)
            industries,ierr=sf.result()
            mins,merr=minute_task.result()
            tqerr=None
            try: raw=quote_task.result()
            except Exception as e: raw=""; tqerr=f"{type(e).__name__}: {e}"
            independent,_=probe_task.result()
    quote={}
    for line in raw.split(";"):
        m=re.search(r'v_(?:sh|sz)(\d{6})="([^"]+)"',line)
        if not m: continue
        vals=m[2].split("~")
        if len(vals)>43 and vals[30].startswith("20261224") and vals[30][8:12]>="1500":
            try: quote[m[1]]={"time":vals[30],"turnover_pct":float(vals[38]),"close":float(vals[3]),"open":float(vals[5]),"high":float(vals[33]),"low":float(vals[34])}
            except ValueError: continue
    for x in metrics: x["industry"]=industries.get(x["code"])
    for x in deep:
        c=x["code"]
        peers=[z["pct"] for z in metrics if z["code"]!=c and z.get("industry")==x.get("industry") and z.get("industry")]
        x["peer_sync"]={"n":len(peers),"up":sum(v>0 for v in peers),"median_pct":median(peers) if peers else None}
        q=quote.get(c)
        x["turnover_pct"]=q["turnover_pct"] if q and all(abs(q[k]-x[k])<.011 for k in ("open","high","low","close")) else None
        x["minute_status"]="missing"
        if c not in mins: continue
        xs=mins[c]["bars"]
        ok=all(abs(a-x[k])<.011 for k,a in [("open",xs[0]["open"]),("high",max(v["high"] for v in xs)),("low",min(v["low"] for v in xs)),("close",xs[-1]["close"])])
        if not ok:
            merr[c]="5-minute rolling OHLC disagrees with same-date daily OHLC"
            x["minute_status"]="OHLC mismatch"
            continue
        lo=min(xs,key=lambda z:z["low"])
        end=xs[-1]["close"]
        rec=(end/lo["low"]-1)*100
        k=xs.index(lo)
        next_bars=xs[k+1:k+4]
        support=len(next_bars)==3 and all(b["low"]>lo["low"] for b in next_bars)
        window_confirmed=bool(support and len(xs)>k+4 and any(b["close"]>max(z["high"] for z in next_bars) for b in xs[k+4:]))
        proxy=bool((x["rvol20"] or 0)>=1.2 and (x["clv"] or 0)>=.70 and lo["time"][11:16]<"14:00" and rec>=2)
        x["minute_status"]="verified"
        x["minute_result"]={"low_at":lo["time"],"repair_pct":rec,"v9_proxy":proxy,
            "later_higher_lows_and_break":window_confirmed,"close_vs_1440_pct":(end/next(b["close"] for b in xs if b["time"][11:16]=="14:40")-1)*100,
            "volume_sum":sum(b["volume"] for b in xs),"daily_volume":cur[c]["volume"]}
    print("coverage",len(hist),len(industries),len(quote),len(mins),merr,flush=True)
    return locals()

if __name__=="__main__":
    state=main()
    save(".vp24-computation.json.gz",{k:state[k] for k in
        ("frozen","deep_frozen","keys","hist","herr","metrics","deep","industries","ierr","mins","merr","quote","tqerr")} |
        {"independent":[{"code":k[0],**v} for k,v in state["independent"].items()],"matched_market_count":len(state["full"]),"started_at":START})
