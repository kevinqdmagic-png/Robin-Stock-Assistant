"""Try independent five-minute coverage for each mismatched frozen code."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
import json
import statistics
from collect_volume_price_20261231 import DOC, T, eastmoney, feed, gzload, snapshot, symbol, vp, write


def tencent(c, daily):
    s=symbol(c)
    urls=[f"https://{h}/appstock/app/kline/mkline?param={s},m5,,80"
          for h in ("ifzq.gtimg.cn","web.ifzq.gtimg.cn")]
    attempts=[]
    for url in urls:
        try:
            doc=json.loads(feed.get(url))
            raw=doc["data"][s]["m5"]
            bars=[[datetime.strptime(a[0],"%Y%m%d%H%M").strftime("%Y-%m-%d %H:%M:%S"),
                   *[float(a[i]) for i in (1,3,4,2,5)]] for a in raw if a[0].startswith(T.replace("-",""))]
            expected=[f"{T} {m//60:02}:{m%60:02}:00" for m in [*range(575,691,5),*range(785,901,5)]]
            if [b[0] for b in bars]!=expected:
                raise ValueError(f"same_day_bars={len(bars)} expected=48")
            if not all(0<b[3]<=min(b[1],b[4])<=max(b[1],b[4])<=b[2] and b[5]>=0 for b in bars):
                raise ValueError("invalid five-minute OHLCV")
            got=(bars[0][1],max(b[2] for b in bars),min(b[3] for b in bars),bars[-1][4])
            vol=sum(b[5] for b in bars)
            vd=abs(vol-daily["volume"])/daily["volume"]
            valid=all(abs(a-daily[k])<=.001 for a,k in zip(got,("open","high","low","close"))) and vd<=max(.001,100/daily["volume"])
            attempts.append(dict(url=url,bars=bars,ohlc=got,summed_shares=vol,relative_volume_diff=vd,valid=valid))
            if valid:
                return bars,attempts
        except (OSError,ValueError,KeyError,TypeError,IndexError) as exc:
            attempts.append(dict(url=url,error=f"{type(exc).__name__}: {exc}",valid=False))
    return None,attempts


def run():
    p=DOC/"volume-price-20261231-evidence.json.gz"
    e=gzload(p)
    _,rows=snapshot()
    day={vp.code6(x):x for x in rows}
    mapping={x["code"]:x for x in e["deep"]}
    codes=list(e["merr"])
    with ThreadPoolExecutor(max_workers=4) as pool:
        recovered=dict(zip(codes,pool.map(lambda c:eastmoney(c,5),codes)))
    for c,em in recovered.items():
        if c not in e["mins"] and not em["ok"]:
            em.update(daily_ohlc_match=False,daily_volume_relative_diff=None)
            continue
        first=e["mins"].get(c,{})
        sa=first.get("bars") if first.get("provider","sina")=="sina" else None
        mapped=[[f"{a[0]}:00" if len(a[0])==16 else a[0],a[1],a[3],a[4],a[2],a[5]] for a in em.get("bars",[])]
        d=day[c]
        expected=[f"{T} {m//60:02}:{m%60:02}:00" for m in [*range(575,691,5),*range(785,901,5)]]
        def qualify(bars):
            if not bars or [b[0] for b in bars]!=expected:
                return False,None
            diff=abs(sum(b[5] for b in bars)-d["volume"])/d["volume"]
            ohlc=(bars[0][1],max(b[2] for b in bars),min(b[3] for b in bars),bars[-1][4])
            return all(abs(o-d[k])<=.001 for o,k in zip(ohlc,("open","high","low","close"))),diff
        ma,vd=qualify(mapped)
        s,sd=qualify(sa)
        em.update(daily_ohlc_match=ma,daily_volume_relative_diff=vd,sina_daily_ohlc_match=s,sina_daily_volume_relative_diff=sd)
        # Reconciliation requires comparable scale and a 0.1% tolerance; no
        # substitution for unresolved full-day versus intraday volume.
        good=ma and vd is not None and vd<=max(.001,100/d["volume"])
        m=mapped if good else sa if s else mapped if ma else None
        if not m:
            continue
        x=mapping[c]
        i=min(range(len(m)),key=lambda j:m[j][3])
        low=m[i][3]
        repair=(m[-1][4]/low-1)*100
        proxy=(m[i][0][-8:]<"14:00:00" and repair>=2 and (x["clv"] or 0)>=.7 and (x["rvol20"] or 0)>=1.2)
        hold=m[i+1:i+4]
        take=next((b for b in m[i+4:] if len(hold)==3 and all(h[3]>low for h in hold) and b[4]>max(h[2] for h in hold)),None)
        x.update(minute_status="verified" if good else "price_path_only_volume_unreconciled",
                 minute_result=dict(low_at=m[i][0],repair_pct=repair,v9_proxy=proxy and good,price_only_v9_proxy=proxy,
                   later_higher_lows_and_break=bool(take),break_at=take[0] if take else None,
                   breakout_volume_vs_hold=(take[5]/statistics.mean(h[5] for h in hold)) if good and take and sum(h[5] for h in hold) else None,
                   volume_sum=sum(b[5] for b in m),daily_volume=d["volume"]))
        if good:
            e["mins"][c]=dict(url=em["url"],fields=["time","open","high","low","close","volume_shares"],bars=m,provider="eastmoney")
    e["independent_minute_fallback"]=recovered
    tchecks={}
    for c in codes:
        x=mapping[c]
        if x["minute_status"]=="verified":
            continue
        d=day[c]
        m,attempts=tencent(c,d)
        tchecks[c]=attempts
        if not m:
            continue
        i=min(range(len(m)),key=lambda j:m[j][3])
        low=m[i][3]
        repair=(m[-1][4]/low-1)*100
        hold=m[i+1:i+4]
        take=next((b for b in m[i+4:] if len(hold)==3 and all(h[3]>low for h in hold) and b[4]>max(h[2] for h in hold)),None)
        proxy=m[i][0][-8:]<"14:00:00" and repair>=2 and (x["clv"] or 0)>=.7 and (x["rvol20"] or 0)>=1.2
        x.update(minute_status="verified",minute_result=dict(low_at=m[i][0],repair_pct=repair,v9_proxy=proxy,
                 later_higher_lows_and_break=bool(take),break_at=take[0] if take else None,
                 breakout_volume_vs_hold=take[5]/statistics.mean(h[5] for h in hold) if take and sum(h[5] for h in hold) else None,
                 volume_sum=sum(b[5] for b in m),daily_volume=d["volume"]))
        e["mins"][c]=dict(url=attempts[-1]["url"],fields=["time","open","high","low","close","volume_shares"],bars=m,provider="tencent")
    if tchecks:
        done=[c for c,stats in tchecks.items() if any(a["valid"] for a in stats)]
        e["third_source"]={"valid":bool(done),"attempts":tchecks,
                           "url":next(a["url"] for a in tchecks[done[0]] if a["valid"]) if done else next(iter(tchecks.values()))[0]["url"],
                           "report":"腾讯原生五分钟按股数直核，48时点、开高低收、全日量均对齐："+("、".join(done) or "无")+"；不使用分时价格点补OHLC。"}
    write(p,e)
    print([(c,a["ok"],a.get("error"),a.get("daily_ohlc_match"),a.get("daily_volume_relative_diff"),mapping[c]["minute_status"])
           for c,a in recovered.items()])


if __name__=="__main__":
    run()
