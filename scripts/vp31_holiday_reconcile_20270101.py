"""Rest-day source reconciliation on the immutable broad/deep pools."""
from datetime import datetime, timezone
import gzip
import json
from pathlib import Path
import re
from statistics import mean, median
from zoneinfo import ZoneInfo

ROOT=Path(__file__).resolve().parents[1]
DOC="docs/research/"
T="2026-12-31"
H="2026-12-24"
D="2027-01-04"
EXIT="2027-01-05"
RID="volume-price-20261231-holiday-reconcile-20270101-v1"
HID="volume-price-20261224-t5-20261231-v1"
BASE=DOC+"volume-price-20261231-evidence.json.gz"
ORIG=DOC+"volume-price-20261231-close-v1.md"
OLD=DOC+"volume-price-20261224-evidence.json.gz"
OLD1=DOC+"volume-price-20261224-followup-20261225-v1.md"
SINA=DOC+"market-review-20261231-sina-full-compact.json.gz"
EAST=DOC+"volume-price-20261231-independent-minutes-20270101-raw.json.gz"
BM=f"backend/data/baostock_five_minute/{T}.json"
CAL="https://www.sse.com.cn/disclosure/dealinstruc/closed/c/c_20261224_10842072.shtml"
CN=ZoneInfo("Asia/Shanghai")
KEYS=("open","high","low","close","volume")


def read(path):
    raw=(ROOT/path).read_bytes()
    return json.loads(gzip.decompress(raw) if path.endswith(".gz") else raw)


def save(path,obj):
    raw=json.dumps(obj,ensure_ascii=False,indent=None if path.endswith(".gz") else 2,allow_nan=False).encode()+b"\n"
    (ROOT/path).write_bytes(gzip.compress(raw,mtime=0) if path.endswith(".gz") else raw)


def code6(code):
    return code.split(".")[-1]


def scoped(c):
    return bool(re.fullmatch(r"(?:sh\.6\d{5}|sz\.(?:00|30)\d{4})",c))


def valid(x):
    return 0<x["low"]<=min(x["open"],x["close"])<=max(x["open"],x["close"])<=x["high"] and x["volume"]>0 and x["amount"]>0


def near(a,b,keys=KEYS):
    return all(abs(float(a[k])-float(b[k]))<=.001 for k in keys)


def baod(s):
    path=f"backend/data/baostock/{s}.json"
    if not (ROOT/path).exists():
        return None,None,{}
    a=read(path)
    assert a["trade_date"]==s and a["provider"]=="baostock"
    b={code6(x["code"]):x for x in a["rows"] if x["date"]==s and scoped(x["code"])
       and x["volume_unit"]=="shares" and x["adjustment"]=="none" and valid(x)}
    assert len(b)==len(a["rows"])==a["coverage"]["verified"]
    return path,a,b


def sina(path,day):
    a=read(path)
    assert a["trade_date"]==day
    assert not a.get("volume_unit") or (a["volume_unit"],a["amount_unit"],a["adjustment"])==("shares","CNY","none")
    rows={code6(x["code"]):x for r in a["rows"] if (x:=dict(zip(a["fields"],r))) and scoped(x["code"]) and valid(x)}
    assert len(rows)==len(a["rows"])==a["coverage"]["verified"]
    return a,rows


def proxy(x,bars):
    i=min(range(len(bars)),key=lambda j:bars[j][3])
    low=bars[i][3]
    r=(bars[-1][4]/low-1)*100
    use=bars[i][0][-8:]<"14:00:00" and r>=2 and x["clv"] is not None and x["clv"]>=.70 and x["rvol20"]>=1.2
    hold=bars[i+1:i+4]
    candidate=next((v for v in bars[i+4:] if len(hold)==3 and all(q[3]>low for q in hold)
                    and v[4]>max(q[2] for q in hold)),None)
    ratio=candidate[5]/mean(a[5] for a in hold) if candidate and sum(a[5] for a in hold)>0 else None
    return dict(v9=bool(use),strict=bool(use and candidate),volume_step=bool(use and candidate and ratio is not None and ratio>1),
                break_time=candidate[0] if candidate else None,ratio=ratio,low_time=bars[i][0],repair_pct=r)


def stats(items):
    v=[a["change"] for a in items if a["change"] is not None]
    a=[z["mae"] for z in items if z["mae"] is not None]
    return dict(n=len(items),valid=len(v),up=sum(x>0 for x in v),mean=mean(v) if v else None,
                median=median(v) if v else None,mae_n=len(a),mae_mean=mean(a) if a else None,
                breaches=sum(bool(z["breach_dates"]) for z in items))


def main():
    started=datetime.now(timezone.utc).astimezone(CN).isoformat(timespec="seconds")
    e=read(BASE); old=read(OLD)
    ev=read(EAST); assert ev["date"]==T and ev["provider"]=="eastmoney"
    s0,s=sina(SINA,T)
    bp,bd,b=baod(T); assert bp and bd
    assert e["analysis_completed"] and e["market_date"]==T and len(e["broad_codes"])==120 and len(e["deep"])==28
    histories={}
    hp=[DOC+f"volume-price-20261231-daily-bars-{i}.json.gz" for i in range(1,4)]
    for p in hp: histories.update(read(p))
    assert len(histories)==120
    metrics={z["code"]:z for z in e["metrics"]}
    days={a["date"] for z in histories.values() for a in z["bars"][-21:-1]}
    prior={d:baod(d) for d in sorted(days)}
    rv_checks=[]
    for c in e["broad_codes"]:
        m=metrics[c]; base=histories[c]["bars"]; v=b.get(c)
        window={}
        for i in (5,10,20):
            required=[z["date"] for z in base[-i-1:-1]]
            missing=[d for d in required if c not in prior[d][2]]
            value=v["volume"]/mean(prior[d][2][c]["volume"] for d in required) if v and not missing and len(required)==i else None
            ref=m["rvol"+str(i)]
            window[i]={"required_dates":required,"missing":missing,"independent_rv":value,"frozen_rv":ref,
                       "match":value is not None and ref is not None and abs(value-ref)<=1e-8}
        rv_checks.append(dict(code=c,ohlcv_match=bool(v and c in s and near(v,s[c])),
                              frozen_today_match=bool(v and near(v,base[-1])),windows=window))
    mm=read(BM)
    assert mm["date"]==T
    misc_minute={code6(c):v.get("provider") for c,v in mm["stocks"].items() if scoped(c)}
    overlap=set(s)&set(b)
    all_matches=sum(near(s[c],b[c]) for c in overlap)
    expected=[f"{T} {m//60:02}:{m%60:02}:00" for m in [*range(575,691,5),*range(785,901,5)]]
    comparison=[]
    assert ev["codes"]==[x["code"] for x in e["deep"]]
    for x in e["deep"]:
        c=x["code"]; q=b[c]; f=e["mins"][c]
        mac=f["bars"]; assert [a[0] for a in mac]==expected
        new=ev["series"].get(c,{})
        bars=[[(a[0]+":00") if len(a[0])==16 else a[0],a[1],a[3],a[4],a[2],a[5]] for a in new.get("bars",[])]
        timed=[a[0] for a in bars]==expected
        ohlc=(bars[0][1],max(a[2] for a in bars),min(a[3] for a in bars),bars[-1][4]) if timed else None
        v=sum(a[5] for a in bars) if timed else None
        vdiff=v-q["volume"] if v is not None else None
        close_ok=ohlc is not None and all(abs(a-q[k])<=.001 for a,k in zip(ohlc,KEYS))
        accepted=bool(timed and close_ok and abs(vdiff)<=max(100,q["volume"]*.001))
        frozen_result=proxy(x,mac)
        observed=x["minute_result"]
        assert frozen_result["v9"]==bool(observed["v9_proxy"])
        assert frozen_result["strict"]==bool(observed["v9_proxy"] and observed["later_higher_lows_and_break"])
        rebuilt=proxy(x,bars) if accepted else None
        flags=["v9","strict","volume_step"]
        t=x.get("turnover_pct"); bt=float(q["turn"])
        comparison.append(dict(code=c,name=x["name"],industry=x.get("industry"),peer_sync=x["peer_sync"],
                               frozen_provider=f.get("provider","sina"),bao_daily_ohlcv_match=near(q,s[c]),
                               bao_turnover_pct=bt,frozen_turnover_pct=t,turnover_abs_pctpt=abs(bt-t) if t is not None else None,
                               accepted=accepted,exact_times=timed,daily_ohlc=ohlc,volume_diff_shares=vdiff,
                               daily_ohlc_match=bool(close_ok),
                               reason=None if accepted else new.get("error") or ("时点不符" if not timed else
                                   "全日OHLC不符" if not close_ok else "总量超容差"),
                               frozen=frozen_result,independent=rebuilt,
                               signal_agreement=all(frozen_result[k]==rebuilt[k] for k in flags) if rebuilt else None,
                               different_ohlc_columns=sum(any(abs(a[i]-z[i])>.001 for i in range(1,5)) for a,z in zip(mac,bars)) if timed else None))
    verified=[x for x in comparison if x["accepted"]]
    rvstat={i:sum(z["windows"][i]["match"] for z in rv_checks) for i in (5,10,20)}
    rvcov={i:sum(z["windows"][i]["independent_rv"] is not None for z in rv_checks) for i in (5,10,20)}
    no_period=sorted(d for d in days if not prior[d][0])
    strict=[x for x in comparison if x["frozen"]["strict"]]
    expanded=[x for x in strict if x["frozen"]["volume_step"]]
    more_peers=[x for x in expanded if x["peer_sync"]["n"]>=3 and x["peer_sync"]["up"]*2>x["peer_sync"]["n"]]
    stamp=datetime.now(timezone.utc).astimezone(CN).isoformat(timespec="seconds")
    ep=DOC+RID+"-evidence.json.gz"
    save(ep,dict(trade_date=T,as_of=stamp,original=BASE,market=dict(bao=bd["coverage"],sina=s0["coverage"],overlap=len(overlap),
        same_ohlcv=all_matches,bao_only=sorted(set(b)-set(s)),sina_only=sorted(set(s)-set(b))),
        rvol=rv_checks,missing_daily_archive_dates=no_period,independent_coverage=rvcov,independent_match=rvstat,
        minute_archive_by_provider=misc_minute,minute_archive_deep_overlap=sorted(set(misc_minute)&set(ev["codes"])),
        minute_checks=comparison,failed_minute_initial=e["merr"],actual_fill=None,buy_point=None))
    dates=["2026-12-25","2026-12-28","2026-12-29","2026-12-30",T]
    actual={}
    hist_paths=[]
    for d in dates:
        p,_,x=baod(d); assert p
        src=DOC+f"market-review-{d.replace('-','')}-sina-full-compact.json.gz"
        _,y=sina(src,d)
        actual[d]=(x,y); hist_paths.extend((p,src))
    historical=[]
    for a in old["deep"]:
        c=a["code"]; p=a["close"]; tail=[]
        for d,(x,y) in actual.items():
            z=x.get(c)
            tail.append(dict(date=d,bar=z,backup_match=bool(z and c in y and near(z,y[c])),
                             close_change_pct=(z["close"]/p-1)*100 if z else None,
                             below_floor=bool(z and z["low"]<a["low"])))
        m=a.get("minute_result") or {}
        historical.append(dict(code=c,name=a["name"],anchor=p,upper=a["high"],floor=a["low"],bars=tail,
                               change=tail[-1]["close_change_pct"],breach_dates=[x["date"] for x in tail if x["below_floor"]],
                               mae=(min(x["bar"]["low"] for x in tail)/p-1)*100 if all(x["bar"] for x in tail) else None,
                               v9=bool(m.get("v9_proxy")),strict=bool(m.get("v9_proxy") and m.get("later_higher_lows_and_break")),
                               control=bool(a.get("failed_breakout") or "放量下跌" in a["tags"] or "高位爆量滞涨/长上影风险" in a["tags"])))
    sums={k:stats(rows) for k,rows in {"原冻结全深池":historical,"原v9修复":[x for x in historical if x["v9"]],
          "原严格顺序":[x for x in historical if x["strict"]],"原风险反例":[x for x in historical if x["control"]]}.items()}
    he=DOC+HID+"-evidence.json.gz"
    save(he,dict(freeze=H,dates=dates,original=OLD,rows=historical,groups=sums,actual_fills=None,net_returns=None))
    def header(d):
        return f"研究交易日：{d}｜发布时间：北京时间 {stamp[:16].replace('T',' ')}（UTC+8）"
    def watch(c,floor,ceil):
        a=next(z for z in e["deep"] if z["code"]==c)
        z=next(z for z in comparison if z["code"]==c)
        return f"""## {a['name']}（{c}）｜原量价观察，非正式买点

12月31日15:00未复权收 **{a['close']:.2f}元**，原RV5/10/20 **{a['rvol5']:.2f}/{a['rvol10']:.2f}/{a['rvol20']:.2f}**。原五分钟{'满足' if z['frozen']['strict'] else '不满足'}严格顺序。1月4日继续按原规则观察：守住 **{floor:.2f}元**、随后放量站稳 **{ceil:.2f}元**，且同板块同步；高开超过3%不追，失守不收回、放量滞涨或板块弱即放弃。两只同属铜链，不是分散风险。同业活跃样本少，不能证明全行业共振。若1月4日实际进入，T+1最早1月5日退出；跌停或停牌可能无法卖出。
"""
    bad="；".join(f"{z['code']} {z['reason']}" for z in comparison if not z["accepted"]) or "无"
    changed="、".join(z["name"] for z in verified if not z["signal_agreement"]) or "无"
    divergences="、".join(f"{z['name']}（{z['code']}）原序列/东财突破柱量比"
          f" {z['frozen']['ratio']:.4f}/{z['independent']['ratio']:.4f}"
          for z in verified if not z["signal_agreement"] and z["frozen"]["ratio"] is not None and z["independent"]["ratio"] is not None)
    tt=max(z["turnover_abs_pctpt"] for z in comparison if z["turnover_abs_pctpt"] is not None)
    detail=f"""{header(T)}

1月1日休市；最新已收盘仍为12月31日。保留原120广池、28深池、门槛及正文，不新增盘中资格或正式买点。以下是同T主备源的全样本补验。

{watch("000878",12.14,13.33)}
{watch("300697",11.07,12.15)}
### 新增量价证据

- BaoStock后到日线{len(b)}/{bd['coverage']['checked']}；新浪原日线{len(s)}/{s0['coverage']['checked']}。共同{len(overlap)}只，OHLCV一致{all_matches}只；原120广池逐只对齐{sum(x['ohlcv_match'] for x in rv_checks)}/120。RV5、10、20在BaoStock独立连续日期可核{rvcov[5]}/{rvcov[10]}/{rvcov[20]}只，一致{rvstat[5]}/{rvstat[10]}/{rvstat[20]}只。缺同日BaoStock历史档案日期：{'、'.join(no_period) or '无'}；未用跨源拼接填RV20，不改原新浪RV20。RV是以此前完整日均量为分母的日线比值，不是盘中量比。
- 目录名虽含BaoStock，实际五分钟文件只有{len(misc_minute)}只且提供方为{'、'.join(sorted(set(misc_minute.values())))}，与原深池重叠{len(set(misc_minute)&set(ev['codes']))}只，不能计作BaoStock分钟覆盖。东财整池补验按48时点、未复权日OHLC、按股换算并核总量，独立合格 **{len(verified)}/28**，不合格：{bad}。合格样本中与原v9/严格顺序/突破柱放量标志同时一致 **{sum(z['signal_agreement'] for z in verified)}/{len(verified)}**，不同：{changed}。保留源间分歧，未用东财替换原序列。五分钟不是逐笔，也不是原时点的盘中推荐。
- {divergences or '无可核的过线分歧'}。若两源都显示相同价格顺序但成交量比一边刚低于1、一边刚高于1，应报告阈值敏感，而不能事后择源认定放量。深池原腾讯换手与BaoStock换手最大绝对差{tt:.3f}个百分点；未更改原换手口径。
- 原严格顺序 **{len(strict)}** 只，其中突破柱真正在五分钟口径放量 **{len(expanded)}** 只；同时满足“广池同行至少3只且过半上涨”的仅 **{len(more_peers)}** 只。该同行条件仅作分析，不是门槛修改。科安达高量假突破、蒙草生态放量下跌仍是反例；不会因跨源收盘一致而改判承接。场内资格仍待观察日证据和最终综合。
"""
    fmt=lambda x:"缺" if x is None else f"{x:+.2f}%"
    rows="\n".join(f"|{k}|{v['valid']}/{v['n']}|{v['up']}|{fmt(v['mean'])}/{fmt(v['median'])}|{v['mae_n']} / {fmt(v['mae_mean'])}|{v['breaches']}|" for k,v in sums.items())
    hist=f"""{header(H)}

复用12月24日原冻结28只深池，增加12月25日至31日五个真实交易日的T+5节点和逐日路径。原T+1不改写，分组可重叠、只有一个基准日期。触及原下沿看日低，不等于实际止损。

|原冻结组|T+5可核|收盘正变化|均值/中位|完整五日路径数/平均最低价偏离原价|路径中曾破原下沿|
|---|---:|---:|---|---|---:|
{rows}

严格组里的XD中力股保留为原冻结样本；除权标记提醒未复权价格变化不是总回报。仅作敏感性检查，其余三只也全部下跌，不靠剔除标的改善结论。

按日留存所有失效、缺失和未确认成交，缺一日不计算五日最低价偏离；不把日低当成可成交MAE，不计实盘胜率或净收益。
"""
    used=[v[0] for v in prior.values() if v[0]]
    reports=[]; receipts=[]
    for rid,d,title,body,sources,kind in (
        (RID,T,"12月31日量价补证｜主备源逐股与严格顺序复演",detail,[ep,BASE,ORIG,SINA,bp,BM,EAST,CAL,*hp,*used,
          *[z["url"] for z in ev["series"].values() if z.get("url")]],"evidence_supplement"),
        (HID,H,"12月24日量价深池｜12月31日T+5全样本复核",hist,[he,OLD,OLD1,*hist_paths],"historical_validation")):
        sources=list(dict.fromkeys(sources))
        (ROOT/(DOC+rid+".md")).write_text(body,encoding="utf-8")
        reports.append(dict(id=rid,task_id="volume_price",track="volume_price",date=d,market_date=d,title=title,summary=title,
            body=body,sources=sources,source_urls=[s for s in sources if s.startswith("https:")],report_type=kind,status="completed",
            published_at=stamp,recorded_at=stamp,analysis_completed=True,eligible_for_integrated_research=False,
            run_id=rid,recommendation_ids=[],formal_candidate_count=0,verified_fill_count=0,actual_trade_win_rate_pct=None,
            actual_net_return_pct=None,buy_order_allowed=False))
        receipts.append(dict(id=rid+"-receipt",run_id=rid,date=d,task_id="volume_price",trigger="manual_backfill",started_at=started,
            completed_at=stamp,recorded_at=stamp,status="completed",analysis_completed=True,eligible_for_integrated_research=False,
            summary=title,report_ids=[rid],recommendation_ids=[],sources=sources))
    save("research_backfills/linked-volume-price-20261231-holiday-20270101-v1.json",dict(research=reports,task_runs=receipts))
    print(detail,hist)


if __name__=="__main__":
    main()
