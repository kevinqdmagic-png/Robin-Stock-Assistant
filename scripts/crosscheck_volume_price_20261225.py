"""Try independent five-minute coverage for each mismatched frozen code."""
from concurrent.futures import ThreadPoolExecutor
import statistics
from collect_volume_price_20261225 import DOC, T, eastmoney, gzload, snapshot, vp, write


def run():
    p=DOC/"volume-price-20261225-evidence.json.gz"
    e=gzload(p)
    _,rows=snapshot()
    day={vp.code6(x):x for x in rows}
    mapping={x["code"]:x for x in e["deep"]}
    codes=list(e["merr"])
    with ThreadPoolExecutor(max_workers=4) as pool:
        recovered=dict(zip(codes,pool.map(lambda c:eastmoney(c,5),codes)))
    for c,em in recovered.items():
        if c not in e["mins"] and not em["ok"]:
            continue
        sa=e["mins"].get(c,{}).get("bars")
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
    e["independent_minute_fallback"]=recovered
    write(p,e)
    print([(c,a["ok"],a.get("error"),a.get("daily_ohlc_match"),a.get("daily_volume_relative_diff"),mapping[c]["minute_status"])
           for c,a in recovered.items()])


if __name__=="__main__":
    run()
