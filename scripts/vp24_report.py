"""Freeze the computed Dec 24 pools and append a separate historical validation."""
from vp24_study import *
import importlib.util

BASE="docs/research/"
BUNDLE="research_backfills/linked-volume-price-20261224-v1.json"
HIST=BASE+"volume-price-20261214-samples.json.gz"
HL=BASE+"volume-price-20261214-followup-20261224-evidence.json.gz"
SOURCE="backend/data/market_source_status/baostock-2026-12-24.json"
CNINFO="https://www.cninfo.com.cn/new/hisAnnouncement/query"
RISK=re.compile("风险|异常波动|减持|解禁|质押|诉讼|处罚|立案|停牌|担保|关联交易|亏损|终止")

def audit(x):
    req=Request(CNINFO,data=urlencode({"pageNum":1,"pageSize":50,
        "column":"sse" if x["code"][0]=="6" else "szse","tabName":"fulltext","stock":"",
        "searchkey":x["name"],"seDate":"2026-11-24~2026-12-24"}).encode(),
        headers={"User-Agent":"Mozilla/5.0","Referer":"https://www.cninfo.com.cn/"})
    with urlopen(req,timeout=12) as r: d=json.load(r)
    if not isinstance(d,dict) or "announcements" not in d: raise ValueError("unrecognized CNInfo schema")
    rows=[r for r in d["announcements"] or [] if str(r.get("secCode"))==x["code"]]
    return {"count":len(rows),"title_only":True,"flags":[{"title":re.sub("<[^>]+>","",r["announcementTitle"]),
        "url":"https://static.cninfo.com.cn/"+r["adjunctUrl"]} for r in rows if r.get("adjunctUrl") and RISK.search(r.get("announcementTitle",""))]}

def history(cur):
    days=["2026-12-"+d for d in ("15","16","17","18","21","22","23","24")]
    bydate={day:({code(x):x for x in load(FULL(day))["rows"]} if day!=T else cur) for day in days}
    samples=[]
    stats={}
    for a in load(HIST)["deep_pool"]:
        anchor=a["close"]; c=a["code"]
        path={d:({k:bydate[d][c][k] for k in ("open","high","low","close","volume")} if c in bydate[d] else None) for d in days}
        measures={}
        for n in (1,2,5,8):
            day=days[n-1]; r=path[day]; seq=[path[z] for z in days[:n]]
            measures[str(n)]={"date":day,"close_change_pct":(r["close"]/anchor-1)*100 if r else None,
                "mfe_pct":(max(y["high"] for y in seq)/anchor-1)*100 if all(seq) else None,
                "mae_pct":(min(y["low"] for y in seq)/anchor-1)*100 if all(seq) else None}
        samples.append({"code":c,"name":a["name"],"anchor":anchor,"anchor_date":"2026-12-14",
            "original_label":a["path_label"],"path_daily":path,"measures":measures,
            "executed":None,"untradeable":None})
    for label in ["全部"]+sorted({x["original_label"] for x in samples}):
        group=[s for s in samples if label=="全部" or s["original_label"]==label]
        stats[label]={}
        for n in (1,2,5,8):
            v=[x["measures"][str(n)]["close_change_pct"] for x in group if x["measures"][str(n)]["close_change_pct"] is not None]
            adverse=[min(0,x["measures"][str(n)]["mae_pct"]) for x in group if x["measures"][str(n)]["mae_pct"] is not None]
            up=[x for x in v if x>0]; dn=[x for x in v if x<0]
            stats[label][str(n)]={"total":len(group),"n":len(v),"up":len(up),"mean":mean(v) if v else None,
                "median":median(v) if v else None,"mean_positive":mean(up) if up else None,"mean_negative":mean(dn) if dn else None,
                "mean_mae":mean(adverse) if adverse else None,"mae_n":len(adverse),"independent_dates":1}
    return {"anchor_date":"2026-12-14","target":T,"paths":samples,"stats":stats,"actual_win_rate":None,"net_return":None}

def main():
    e=load(".vp24-computation.json.gz")
    snap=load(SNAP); cur={code(x):x for x in (dict(zip(snap["fields"],v)) for v in snap["rows"])}
    allm=e["metrics"]; deep=e["deep"]; joined={x["code"] for x in deep}
    observed=[x for x in deep if "ST" not in x["name"].upper() and x["name"]!=x["code"] and
        not x["name"].startswith(("N","C","U","退")) and x["minute_status"]=="verified"
        and x["turnover_pct"] is not None and x["amount_yuan"]>=1e8 and -3<=x["pct"]<=8
        and (x["rvol20"] or 0)>=1.2 and (x["clv"] or 0)>=.68 and x["position120"] is not None and x["position120"]<=.78]
    observed.sort(key=lambda x:2*x["clv"]+min(x["rvol20"],3)+1-x["position120"]+
        max(0,x["minute_result"]["repair_pct"])/10,reverse=True)
    observed=observed[:2]
    mby={x["code"]:x for x in observed}
    a,ae=batch(list(mby),lambda c:audit(mby[c]),3)
    e["announcement_title_audit"]={"source":CNINFO,"verified":a,"errors":ae}
    e["archive_source"]={"path":SNAP,"coverage":snap["coverage"]}
    e["baostock"]={"date":T,"prior_archive":SOURCE,"sdk_present":importlib.util.find_spec("baostock") is not None,
        "login_attempts":0,"reason":"no same-day BaoStock archive; local SDK unavailable; no parallel login"}
    e["observations"]=[x["code"] for x in observed]
    h=history(cur); save(HL,h)
    verified=[x for x in deep if x["minute_status"]=="verified"]
    on=[x for x in verified if x["minute_result"]["v9_proxy"]]
    stronger=[x for x in on if x["minute_result"]["later_higher_lows_and_break"]]
    hi=[x for x in deep if "高位爆量滞涨/长上影风险" in x["tags"] or ((x["rvol20"] or 0)>=1.5 and 0<=x["pct"] and (x["clv"] if x["clv"] is not None else 1)<.45)]
    down=[x for x in deep if "放量下跌" in x["tags"]]
    false=[x for x in deep if x["failed_breakout"]]
    e["counterexamples"]={"high_volume_stall":[x["code"] for x in hi],"volume_down":[x["code"] for x in down],
        "false_breakout":[x["code"] for x in false],"path_proxy":[x["code"] for x in on],
        "path_stronger":[x["code"] for x in stronger]}
    turn=sum(x["turnover_pct"] is not None for x in deep)
    sector=sum(bool(x["industry"]) for x in deep)
    # Complete means that every frozen deep sample can be evaluated, not that
    # a trade triggered. Missing primary histories, minute paths or sectors
    # remain explicit and cannot enter the final integrated eligibility gate.
    complete=len(allm)==120 and len(deep)==28 and len(verified)==28 and turn==28 and sector==28
    status="completed" if complete else "partial"
    e["status"]=status
    histories=e.pop("hist")
    raw_paths=[]
    for i in range(0,len(e["keys"]),40):
        rel=BASE+f"volume-price-20261224-daily-bars-{i//40+1}.json.gz"
        save(rel,{"date":T,"unit":"shares","histories":{c:histories[c] for c in e["keys"][i:i+40] if c in histories}})
        raw_paths.append(rel)
    e["daily_history_archives"]=raw_paths
    e["independent_daily_comparison"]={}
    for p in e["independent"]:
        if p["scale"]==101 and p["ok"] and p["code"] in cur:
            source_row=p["rows"][0]; same=cur[p["code"]]
            e["independent_daily_comparison"][p["code"]]={k:source_row[k]-same[k] for k in ("open","high","low","close","volume","amount")}
    s=stamp(); e["recorded_at"]=s; save(OUT,e)
    text=head(T,s)+"\n\n"
    for x in observed:
        c=x["code"]; q=a.get(c)
        risk=(("巨潮窗口标题标记："+ "；".join(y["title"] for y in q["flags"][:3])) if q and q["flags"]
              else "公告标题无命中不等于无风险" if q is not None else "巨潮公告核对受阻")
        text+=f"""## **{x['name']}（{c}）**

资格：量价栏目待综合观察，非最终双标、非正式买点。参考价为12月24日15:00未复权收盘 **{x['close']:.2f}元**，RV5/10/20 {fmt(x['rvol5'])}/{fmt(x['rvol10'])}/{fmt(x['rvol20'])}，换手{x['turnover_pct']:.2f}%，CLV {x['clv']:.3f}。五分钟更严格顺序检查：{'满足' if x['minute_result']['later_higher_lows_and_break'] else '未满足'}；同业样本只有{x['peer_sync']['n']}只，不当作板块确认。12月25日先观察回踩守住 **{x['low']:.2f}元**，再确认放量站稳 **{x['high']:.2f}元**及板块同步；跌破不收复、放量不推进或板块转弱即放弃。{risk}；不据标题推断原文。若12月25日实际进入，T+1最早12月28日退出，遇停牌或跌停可能不能成交。

"""
    text+=f"""### 结论与覆盖

- 最新完整沪深收盘日12月24日；观察日12月25日。复用新浪不可变日线 **{snap['coverage']['verified']}/{snap['coverage']['checked']}**，未复权OHLC、量为股、额为元；与前一实际交易日可配对 {e['matched_market_count']} 只。冻结广池120、深池{len(deep)}；广池有合格历史{len(allm)}/120，深池历史五分钟{len(verified)}/{len(deep)}，腾讯同日OHLC与换手{turn}/{len(deep)}、行业{sector}/{len(deep)}。深圳与上海以外不采集。
- RV5/10/20=当日成交量÷之前5/10/20个完整交易日均量，不是盘中量比。CLV=(收盘−最低)/(最高−最低)，平幅不适用。深池保留20/60/120日位置、上下影、过前20日高、假突破以及缩量回踩代理。行业只取活跃广池同业、排除个股自身，单样本无同业不能算共振。
- 分歧修复 v9 代理：午后14:00前有日内低点且收盘自低点修复≥2%、CLV≥0.70、RV20≥1.2；{len(on)}/{len(verified)}满足。另作更严格顺序观察：低点之后三根低点均高于日低，之后才出现收盘越过该三根最高价；代理样本中{len(stronger)}/{len(on)}满足。五月线以外不推断：五分钟不是逐笔，不证明竞价、券商成交、资金身份或同一根内高低先后。
- 深池高量滞涨/高位影线 {len(hi)}、冲过前20日高但收回 {len(false)}、放量下跌 {len(down)}；组间允许重叠，不相加成独立样本。附表覆盖全部深池，广池缺失及所有五分钟未触发均保留原始记录。正式买点0只，尚无D日承接/交易证据及最终综合。
- BaoStock：无同T归档且本环境缺 SDK，未登录；新浪日线与历史五分钟成功部分见上述分母。东财独立日线/五分钟只做两个点状检验，不能外推全市场；实际结果如下。
"""
    for x in e["independent"]:
        text+=f"- 东方财富 {x['code']} {'日线' if x['scale']==101 else '五分钟'}："+(f"{len(x['rows'])}根有效同日OHLCV，成交量由手换算为股。" if x["ok"] else x["error"]+"。")+"\n"
    text+=f"- 广池缺日线：{','.join(sorted(e['herr'])) or '无'}；深池缺或不合格五分钟：{','.join(sorted(e['merr'])) or '无'}；腾讯请求错误：{e['tqerr'] or '无'}。\n"
    text=text.replace("五月线以外不推断：","")
    for c,diff in e["independent_daily_comparison"].items():
        text+=f"- 东财与新浪 {c}：OHLC 最大绝对差 {max(abs(diff[k]) for k in ('open','high','low','close')):.4f} 元；换算后成交量差 {diff['volume']:+.0f} 股，成交额差 {diff['amount']:+.0f} 元。各源保留原记录。\n"
    text+="\n### 深池逐股证据\n\n|股票|结构/反例|RV5/10/20|位置120%|换手%|CLV|低点/修复%|5分路径|同业上涨/样本|\n|---|---|---|---:|---:|---:|---|---|---|\n"
    for x in deep:
        m=x.get("minute_result",{}); p=x["peer_sync"]
        tags=x["tags"]+(["假突破"] if x["failed_breakout"] else [])+(["回踩代理"] if x["daily_retest_proxy"] else [])
        text+=f"|{x['name']} {x['code']}|{'、'.join(tags)}|{'/'.join(fmt(x['rvol'+str(n)]) for n in (5,10,20))}|{fmt(x['position120']*100 if x['position120'] is not None else None,1)}|{fmt(x['turnover_pct'])}|{fmt(x['clv'],3)}|{m.get('low_at','缺')[-8:]}/{fmt(m.get('repair_pct'))}|{'修复代理' if m.get('v9_proxy') else '未触发' if m else x['minute_status']}|{p['up']}/{p['n']}|\n"
    text+="\n### 下一次验证\n\n按原样本冻结检验低点修复组和高量低CLV对照组的次日正价格变化比例、平均/中位变化与最不利价格路径；不只比较次日高点。没有真实成交，胜率和净收益留空，不自动调权。12月23日未找到量价同日原冻结，保留欠项，不用事后赢家重建。\n"
    ht=head("2026-12-14",s)+"""\n\n12月24日补做。按12月14日原规则的已冻结28只逐股复算，不补选样本。仅收盘价格变化；每天最高/最低可用于价格路径，不能证明成交顺序。实际成交胜率和净收益空缺；不可成交性无委托证据，保留未知。T+10尚未成熟。\n\n|原冻结组|节点|正变化/有效/全部|平均%|中位%|均涨%|均跌%|平均价格不利变化%（有效数）|\n|---|---|---|---:|---:|---:|---:|---|\n"""
    for label,ns in h["stats"].items():
        for n,x in ns.items():
            ht+=f"|{label}|T+{n}|{x['up']}/{x['n']}/{x['total']}|{fmt(x['mean'])}|{fmt(x['median'])}|{fmt(x['mean_positive'])}|{fmt(x['mean_negative'])}|{fmt(x['mean_mae'])} ({x['mae_n']})|\n"
    ht+="\n每组只有一个独立冻结日期。各节点缺失保留在分母，描述性差异不是统计优势。\n"
    sources=[OUT,SNAP,SOURCE,CAL,K,Q]+raw_paths+([IND.format(next(iter(e["industries"])))] if e["industries"] else [])+([CNINFO] if a else [])+[x["url"] for x in e["independent"] if x["ok"]]
    hist_sources=[HL,HIST,SNAP]+[FULL("2026-12-"+d) for d in ("15","16","17","18","21","22","23")]
    def report(rid,day,title,summary,body,src,st,elig,kind):
        (ROOT/(BASE+rid+".md")).write_text(body,encoding="utf-8")
        return {"id":rid,"date":day,"market_date":day,"task_id":"volume_price","track":"volume_price",
          "report_type":kind,"title":title,"summary":summary,"body":body,"sources":src,
          "source_urls":[x for x in src if x.startswith("https://")],"evidence_files":[x for x in src if not x.startswith("https://")],
          "status":st,"analysis_completed":st=="completed","eligible_for_integrated_research":elig,
          "published_at":s,"recorded_at":s,"run_id":rid,"recommendation_ids":[],"formal_candidate_count":0,
          "actual_trade_win_rate_pct":None,"actual_net_return_pct":None,"buy_order_allowed":False}
    follow_ok=all(x["n"]==28 and x["mae_n"]==28 for x in h["stats"]["全部"].values())
    reports=[report(RID,T,"12月24日沪深量价｜广池、深池、承接和反例",
        f"沪深5213/5228，广池有效{len(allm)}/120，深池{len(deep)}，合格分钟{len(verified)}/{len(deep)}",
        text,sources,status,complete,"full_daily_research"),
        report(HID,"2026-12-14","12月14日原量价深池全样本推进至12月24日",
        "追加T+1/T+2/T+5/T+8价格变化与完整区间价格路径；无成交验证。",ht,hist_sources,
        "completed" if follow_ok else "partial",False,"historical_validation")]
    runs=[{"id":r["id"]+"-receipt","run_id":r["id"],"task_id":"volume_price","date":r["date"],
        "trigger":"scheduled" if i==0 else "manual_backfill","started_at":e["started_at"],"completed_at":s,"recorded_at":s,
        "status":r["status"],"analysis_completed":r["analysis_completed"],"eligible_for_integrated_research":r["eligible_for_integrated_research"],
        "summary":r["summary"],"report_ids":[r["id"]],"recommendation_ids":[],"sources":r["sources"]} for i,r in enumerate(reports)]
    save(BUNDLE,{"research":reports,"task_runs":runs})
    print(json.dumps({"status":status,"history_status":reports[1]["status"],"observed":e["observations"],
        "minute_verified":len(verified),"turnover":turn,"sector":sector,"proxy":len(on),"strict":len(stronger),"counts":[len(hi),len(false),len(down)],"stats":h["stats"]["全部"]},ensure_ascii=False))

if __name__=="__main__": main()
