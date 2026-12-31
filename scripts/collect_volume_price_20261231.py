"""Freeze the existing v9 SH/SZ broad/deep pools on Dec 31 and record all evidence."""
from concurrent.futures import ThreadPoolExecutor
import gzip
import json
from pathlib import Path
import re
import statistics
from urllib.parse import urlencode

import publish_volume_price_20261104 as vp
import build_market_review_20261221 as feed

ROOT = Path(__file__).resolve().parents[1]
T = vp.T = "2026-12-31"
PREV = "2026-12-30"
DOC = ROOT / "docs/research"
CURRENT = DOC / "market-review-20261231-sina-full-compact.json.gz"
PRIOR = DOC / "market-review-20261230-sina-full-compact.json.gz"
OLD = DOC / "volume-price-20261230-evidence.json.gz"
PREFIX = DOC / "volume-price-20261231"


def gzload(path):
    return json.loads(gzip.decompress(path.read_bytes()))


def write(path, value):
    raw=json.dumps(value,ensure_ascii=False,separators=(",",":"),allow_nan=False).encode()
    path.write_bytes(gzip.compress(raw,compresslevel=9,mtime=0))


def symbol(c):
    return ("sh" if c.startswith("6") else "sz")+c


def parallel(fn, codes, workers):
    def one(c):
        try:
            return c,fn(c),None
        except (OSError,ValueError,KeyError,TypeError,IndexError) as exc:
            return c,None,f"{type(exc).__name__}: {exc}"
    with ThreadPoolExecutor(max_workers=workers) as pool:
        out=list(pool.map(one,codes))
    return ({c:v for c,v,e in out if e is None},{c:e for c,v,e in out if e is not None})


def snapshot():
    z=gzload(CURRENT)
    rows=[dict(zip(z["fields"],row)) for row in z["rows"]]
    assert z.get("volume_unit")=="shares" and z.get("amount_unit")=="CNY" and z.get("adjustment")=="none"
    assert z["trade_date"]==T and len(rows)==z["coverage"]["verified"] and len({r["code"] for r in rows})==len(rows)
    for r in rows:
        assert re.fullmatch(r"(?:sh\.6\d{5}|sz\.(?:00|30)\d{4})",r["code"])
        assert r["quote_as_of"].startswith(T+"T") and r["quote_as_of"][11:16]>="15:00"
        assert 0<r["low"]<=min(r["open"],r["close"])<=max(r["open"],r["close"])<=r["high"] and r["volume"]>0 and r["amount"]>0
    return z,rows


def minute(c):
    url=f"https://quotes.sina.cn/cn/api/jsonp_v2.php/var%20_vp=/CN_MarketDataService.getKLineData?symbol={symbol(c)}&scale=5&ma=no&datalen=48"
    text=feed.get(url)
    match=re.search(r"=\((\[.*\])\)\s*;?\s*$",text,re.S)
    if not match:
        raise ValueError("sina_jsonp_missing")
    raw=json.loads(match[1])
    bars=[[x["day"]]+[float(x[k]) for k in ("open","high","low","close","volume")] for x in raw if x["day"].startswith(T+" ")]
    expected=[f"{T} {m//60:02}:{m%60:02}:00" for m in [*range(575,691,5),*range(785,901,5)]]
    if [x[0] for x in bars]!=expected:
        raise ValueError(f"invalid_same_day_5m_timestamps:{len(bars)}")
    if not all(0<x[3]<=min(x[1],x[4])<=max(x[1],x[4])<=x[2] and x[5]>=0 for x in bars):
        raise ValueError("invalid_5m_ohlcv")
    return {"url":url,"fields":["time","open","high","low","close","volume_shares"],"bars":bars}


def industry(c):
    url=f"https://money.finance.sina.com.cn/corp/go.php/vCI_CorpOtherInfo/stockid/{c}/menu_num/2.phtml"
    t=feed.get(url,"gb18030")
    m=re.search(r'<td[^>]*class="ct"[^>]*>([^<]+)</td>\s*<td[^>]*class="ct"[^>]*><a[^>]*>点击查看</a>',t,re.S)
    if not m:
        raise ValueError("industry_missing")
    return m[1].strip()


def quotes(codes):
    url="https://qt.gtimg.cn/q="+",".join(map(symbol,codes))
    txt=feed.get(url,"gb18030")
    out={}
    for c,q in feed.parse_quotes(txt).items():
        m=re.search(r'v_'+c+r'="([^"]+)"',txt)
        f=m[1].split("~")
        code=c[2:]
        if q["quote_time"][:8]==T.replace("-","") and q["quote_time"][8:12]>="1500":
            out[code]=dict(q,turnover_pct=float(f[38]) if len(f)>38 and f[38] else None)
    return url,out


def eastmoney(c, klt):
    url="https://push2his.eastmoney.com/api/qt/stock/kline/get?"+urlencode({
        "secid":("1." if c.startswith("6") else "0.")+c,"klt":klt,"fqt":0,"beg":"20261231","end":"20261231",
        "lmt":48 if klt==5 else 1,"fields1":"f1,f2,f3,f4,f5,f6","fields2":"f51,f52,f53,f54,f55,f56,f57"})
    try:
        data=json.loads(feed.get(url)).get("data") or {}
        bars=[[p[0]]+[float(x) for x in p[1:]] for s in data.get("klines",[]) if (p:=s.split(","))[0].startswith(T)]
        count=1 if klt==101 else 48
        if str(data.get("code"))!=c or len(bars)!=count or len({b[0] for b in bars})!=count:
            raise ValueError(f"code={data.get('code')},same_date_bars={len(bars)},expected={count}")
        for b in bars:
            if not 0<b[4]<=min(b[1],b[2])<=max(b[1],b[2])<=b[3] or min(b[5:])<0:
                raise ValueError("invalid_ohlcv")
            b[5]*=100
        return dict(ok=True,url=url,bars=bars,fields=["time","open","close","high","low","volume_shares","amount_yuan"])
    except (ValueError,OSError,TypeError,KeyError) as exc:
        return dict(ok=False,url=url,error=f"{type(exc).__name__}: {exc}")


def analyze():
    z,rows=snapshot()
    cur={vp.code6(r):r for r in rows}
    old_doc=gzload(PRIOR)
    assert old_doc["trade_date"]==PREV
    old={vp.code6(r):r for v in old_doc["rows"] if (r:=dict(zip(old_doc["fields"],v)))}
    broad, market=vp.freeze_broad(rows,old,set(cur))
    codes=[r["code6"] for r in broad]
    assert len(codes)==120
    hist,herr=parallel(vp.fetch_history,codes,12)
    metrics=[]
    for c in codes:
        if c not in hist:
            continue
        h=hist[c]
        bars=h["bars"]
        got=bars[-1]
        r=cur[c]
        if sorted(set(x["date"] for x in bars))!=[x["date"] for x in bars] or any(abs(got[k]-r[k])>.001 for k in ("open","high","low","close","volume")):
            herr[c]="daily_history_vs_frozen_snapshot_ohlcv_mismatch_or_duplicate_date"
            continue
        x=vp.metrics(h,r)
        x.pop("baostock_close",None)
        prev20=x["previous20_high"]
        prev=bars[-2]
        base_high=max(b["high"] for b in bars[-22:-2])
        if len(bars)<120:
            x["position120"]=None
        if len(bars)<60:
            x["position60"]=None
        x.update(name=r["name"],amount_yuan=r["amount"],close_to_prev_snapshot_pct=r["pctChg"],
                 failed_breakout=x["high"]>prev20>=x["close"],
                 daily_retest_proxy=prev["close"]>base_high and x["low"]<=base_high<=x["close"] and r["volume"]<prev["volume"])
        metrics.append(x)
    deep=vp.select_deep(metrics)
    print("broad",len(metrics),"deep",[(x["code"],x["name"]) for x in deep],flush=True)
    deep_codes=[x["code"] for x in deep]
    cached=gzload(OLD)["industries"]
    with ThreadPoolExecutor(max_workers=4) as pool:
        a=pool.submit(parallel,minute,deep_codes,6)
        b=pool.submit(parallel,industry,[c for c in codes if c not in cached],6)
        q=pool.submit(quotes,deep_codes)
        em=pool.submit(lambda:[eastmoney(deep_codes[0],101),eastmoney(deep_codes[0],5)])
    mins,merr=a.result()
    industries,ierr=b.result()
    industries.update({c:cached[c] for c in codes if c in cached})
    try:
        qurl,tq=q.result()
        tqerr=None
    except (OSError,ValueError,TypeError,KeyError) as exc:
        qurl,tq,tqerr=None,{},str(exc)
    for x in metrics:
        x["industry"]=industries.get(x["code"])
    for x in deep:
        c=x["code"]
        qx=tq.get(c)
        match=bool(qx and all(abs(qx[k]-x[k])<=.001 for k in ("open","high","low","close")))
        peers=[y["pct"] for y in metrics if y["code"]!=c and x["industry"] and y["industry"]==x["industry"]]
        x.update(turnover_pct=qx["turnover_pct"] if match else None,quote_ohlc_verified=match,
                 peer_sync={"n":len(peers),"up":sum(v>0 for v in peers),"median_pct":statistics.median(peers) if peers else None},
                 minute_status="missing_or_invalid",minute_result=None)
        if c not in mins:
            continue
        m=mins[c]["bars"]
        lo=min(b[3] for b in m)
        vol=sum(b[5] for b in m)
        r=cur[c]
        if max(abs(m[0][1]-r["open"]),abs(max(b[2] for b in m)-r["high"]),abs(lo-r["low"]),abs(m[-1][4]-r["close"]))>.001 or abs(vol-r["volume"])>max(100,r["volume"]*.001):
            merr[c]=f"5m vs daily OHLC/volume mismatch: 5m_volume={vol} daily_volume={r['volume']}"
            continue
        i=next(j for j,b in enumerate(m) if b[3]==lo)
        repair=(m[-1][4]/lo-1)*100
        v9=(m[i][0][-8:]<"14:00:00" and repair>=2 and (x["clv"] or 0)>=.7 and (x["rvol20"] or 0)>=1.2)
        hold=m[i+1:i+4]
        reclaim=next((b for b in m[i+4:] if len(hold)==3 and all(h[3]>lo for h in hold) and b[4]>max(h[2] for h in hold)),None)
        x.update(minute_status="verified",minute_result=dict(low_at=m[i][0],repair_pct=repair,v9_proxy=v9,
                 later_higher_lows_and_break=bool(reclaim),break_at=reclaim[0] if reclaim else None,
                 breakout_volume_vs_hold=(reclaim[5]/statistics.mean(h[5] for h in hold)) if reclaim and sum(h[5] for h in hold) else None,
                 volume_sum=vol,daily_volume=r["volume"],close_vs_1440_pct=(m[-1][4]/next(b[4] for b in m if b[0].endswith("14:40:00"))-1)*100))
    alt=em.result()
    if alt[0]["ok"]:
        v=alt[0]["bars"][0]
        r=cur[deep_codes[0]]
        alt[0]["crosscheck"]={"ohlc_max_diff":max(abs(v[j]-r[k]) for j,k in enumerate(("open","close","high","low"),1)),
                              "volume_shares_diff":v[5]-r["volume"],"amount_yuan_diff":v[6]-r["amount"]}
    for i in range(0,len(codes),40):
        write(Path(str(PREFIX)+f"-daily-bars-{i//40+1}.json.gz"),{c:hist[c] for c in codes[i:i+40] if c in hist})
    write(Path(str(PREFIX)+"-evidence.json.gz"),dict(market_date=T,source=str(CURRENT.relative_to(ROOT)),coverage=z["coverage"],
          market_matched=len(market),raw_errors=z["errors"],broad_codes=codes,metrics=metrics,deep=deep,mins=mins,herr=herr,merr=merr,
          industries=industries,industry_errors=ierr,reused_industry_codes=sorted(set(codes)&cached.keys()),quotes=tq,quote_url=qurl,quote_error=tqerr,
          independent_eastmoney=alt,independent_sample_code=deep_codes[0],actual_fills=None,net_returns=None))


if __name__=="__main__":
    analyze()
