"""Build the linked Dec 23 evidence from captured production JSON and immutable daily bars."""
import json
import sys
from collections import Counter, defaultdict
from datetime import datetime, timezone, timedelta
from pathlib import Path
from statistics import mean, median

root = Path(__file__).resolve().parents[1]
capture = Path(sys.argv[1])
T, H = "2026-12-23", "2026-12-08"
def read(path):
    return json.loads(path.read_text())
def api(name):
    return read(capture / (name + ".json"))
def daily(provider, date):
    doc = read(root / f"backend/data/{provider}/{date}.json")
    assert doc["trade_date"] == date
    assert len(doc["rows"]) == doc["coverage"]["verified"]
    rows = {}
    for row in doc["rows"]:
        assert row["date"] == date and row["adjustment"] == "none" and row["volume_unit"] == "shares"
        assert row["code"].startswith(("sh.6", "sz.0", "sz.3"))
        assert row["code"][-6:] not in rows
        assert row["high"] >= max(row["open"],row["close"]) >= min(row["open"],row["close"]) >= row["low"]
        rows[row["code"][-6:]] = row
    return rows, doc["coverage"]

bao, bc = daily("baostock", T)
sina, sc = daily("sina_daily_full", T)
common = set(bao) & set(sina)
fields = ["open", "high", "low", "close", "volume"]
diffs = {f: sum(abs(bao[c][f]-sina[c][f])>1e-6 for c in common) for f in fields}
amount_diff = max(abs(bao[c]["amount"]-sina[c]["amount"]) for c in common)
ledger = read(root / "backend/data/learning.json")["runs"]
main, prev = ledger[-1], ledger[-2]
assert main["date"] == T and prev["date"] == "2026-12-22"
assert main["evaluations"] == prev["evaluations"], "main sample changed; recompute dedup before reusing matching strategy lab"
lab = api("lab")
assert lab["snapshot_date"] == prev["date"]
records, groups, frozen = [], [], []
for name, live in [("early", "earlylive"), ("late", "live")]:
    x = api(name+"200")
    assert x["ok"]
    records.extend(x["items"])
    groups.extend(x["dual_objective_research"]["groups"])
    frozen.extend(r for r in api(live)["items"] if r["date"] in {T,H,"2026-12-22","2026-12-21"})

def ret(p, anchor):
    return (p/anchor-1)*100
def stats(rows):
    x = [r["price_change_from_quote_pct"] for r in rows]
    pos, neg = [v for v in x if v>0], [v for v in x if v<0]
    return len(x), len({r["signal_date"] for r in rows}), len(pos), mean(x),median(x),mean(pos) if pos else None,mean(neg) if neg else None,min(x),max(x)
def mark(v):
    return "—" if v is None else f"{v:+.3f}%"
def check(row, b, s):
    c, q = row["code"], row["signal_quote"]
    assert q>0 and row["executed_trade"] is False
    bb,ss=b.get(c),s.get(c)
    close=row["target_unadjusted_close"]
    assert abs(ret(close,q)-row["price_change_from_quote_pct"]) < 0.00051
    if bb and ss and all(abs(bb[f]-ss[f])<1e-6 for f in fields) and abs(bb["close"]-close)<1e-6:
        return {**row, "bao":bb,"sina":ss,"target_day_mae_pct":min(0,ret(bb["low"],q))}
    return {**row,"bao":bb,"sina":ss,"target_day_mae_pct":None}
fresh = [check(r,bao,sina) for r in records if r["target_date"]==T]
assert len(fresh)==32 and len({r["id"] for r in fresh})==32
prior_b, _ = daily("baostock","2026-12-22")
prior_s, _ = daily("sina_daily_full","2026-12-22")
t2 = [r for r in fresh if r["signal_date"]=="2026-12-21" and r["horizon"]==2 and r["cohort"]=="low_chase"]
assert len(t2)==4
for r in t2:
    c = r["code"]
    if r["target_day_mae_pct"] is not None and prior_b[c]["low"]==prior_s[c]["low"]:
        r["two_forward_sessions_mae_pct"] = min(r["target_day_mae_pct"],ret(prior_b[c]["low"],r["signal_quote"]))

matched = []
same_stock = []
for h in (1,2,5,10):
    for slot in ("early_pair","late_pair"):
        pool = [r for r in records if r["task_id"]==slot and r["horizon"]==h]
        dates = defaultdict(lambda: defaultdict(list))
        for r in pool:
            dates[r["signal_date"]][r["cohort"]].append(r)
        selected = [d for d,g in dates.items() if all(len(g[k])==2 and len({r["code"] for r in g[k]})==2 for k in ("low_chase","momentum_control"))]
        if selected:
            pair = {k:[r for d in sorted(selected) for r in dates[d][k]] for k in ("low_chase","momentum_control")}
            assert all(len({(r["signal_date"],r["code"]) for r in rows})==len(rows) for rows in pair.values())
            matched.append((slot,h,sorted(selected),{k:stats(v) for k,v in pair.items()}))
    if h in (1,2):
        pairs=defaultdict(dict)
        for r in records:
            if r["horizon"]==h:
                pairs[(r["signal_date"],r["code"],r["cohort"],r["model_version"],r["target_date"])][r["task_id"]]=r
        for k,v in pairs.items():
            if set(v)=={"early_pair","late_pair"} and v["early_pair"]["target_unadjusted_close"]==v["late_pair"]["target_unadjusted_close"]:
                a,b=v["early_pair"],v["late_pair"]
                same_stock.append({"h":h,"key":k,"early":a,"late":b,
                                   "early_minus_late_pp":a["price_change_from_quote_pct"]-b["price_change_from_quote_pct"]})

hist = []
hist_days = {1:"2026-12-09",2:"2026-12-10",5:"2026-12-15",10:"2026-12-22"}
for h, date in hist_days.items():
    b,_=daily("baostock",date)
    s,_=daily("sina_daily_full",date)
    for run in frozen:
        if run["date"]!=H:
            continue
        for candidate in run["candidates"]:
            c=candidate["code"]
            if c not in b or c not in s or b[c]["close"]!=s[c]["close"]:
                continue
            q,cl=candidate["price"],b[c]["close"]
            row = {"signal_date":H,"target_date":date,"code":c,"name":candidate["name"],
                   "signal_time":candidate["as_of"],"signal_quote":q,"task_id":run["task_id"],
                   "horizon":h,"target_unadjusted_close":cl,
                   "price_change_from_quote_pct": round(ret(cl,q),3),"executed_trade":False}
            hist.append(check(row,b,s))
assert len(hist)==16
recovery=[api(n) for n in ("rec","rec50","rec100","rec150")]
recover = {(r["date"],r["task_id"]) for p in recovery for r in p["items"]}
stamp=datetime.now(timezone(timedelta(hours=8)))
iso=stamp.isoformat(timespec="seconds")
base="https://robin-stock-api-production.up.railway.app"
sources=[f"{base}/{p}" for p in ["api/strategy-lab","api/intraday-performance?slot=early_pair&limit=200",
    "api/intraday-performance?slot=late_pair&limit=200","api/intraday-live?slot=early_pair","api/intraday-live?slot=late_pair",
    f"api/daily-results?date={T}","api/operations/recovery?since=2026-11-02"]]
def headline(d):
    return f"研究交易日：{d}｜发布时间：北京时间 {stamp:%Y-%m-%d %H:%M}（UTC+8）"
report=[headline(T),"仅沪深，观察日D=2026-12-24；无新增正式买点或最终双标。下列为原影子研究，不追认交易。"]
report += ["### 数据与交付边界",
 f"仓库主快照 {main['id']}（{main['sample_count']}条：观察22、事后不合格9）已逐条对比：与12月22日评估行一致，生产学习及实验室发布前仍为12月22日。新的结果来自独立盘中前推账，不把旧主账误报为新增。",
 f"BaoStock {bc['verified']}/{bc['checked']}，新浪 {sc['verified']}/{sc['checked']}；同日未复权OHLC、量为股、额为元。共同{len(common)}只，OHLCV不一致数={diffs}，最大额差{amount_diff:.3f}元；各自缺13只，分母不同不混算。",
 f"欠项按偏移0/50/100/150读回；合并{len(recover)}个日期×任务键（查询间可能有新增）；历史独立补证12月8日。发布前同T市场复盘已完整，量价、低位、龙虎榜、独立打板、综合双标无同T完整交付。本报告不填替未交付模块。",
 "市场复盘归档：12月23日结果日上涨695、下跌4478、平41。下表按可证实弱结果日标记；信号时点市场强弱未归档不回填。",
 "### 主账：跨策略去重后的累积观察（基准日不一定等于信号日）",
 "|周期|样本/基准日|上涨比例|均值|中位|可证实MAE≤-5%比例|","|---|---:|---:|---:|---:|---:|"]
for h,d in lab["horizons"].items():
    report.append(f"|T+{h}|{d['sample_count']}/{d['unique_anchor_dates']}|{d['positive_pct']:.2f}%|{mark(d['average_price_change_pct'])}|{mark(d['median_price_change_pct'])}|{d['adverse_below_minus_5_pct']:.2f}%|")
report += ["上涨占比排序T+2>T+1>T+5>T+10；均值T+1>T+2>T+5>T+10；中位T+2>T+1>T+10>T+5。主账未达到36条/20独立日。基准分类及主账分策略统计以原实验室快照附证为准。",
 "### 盘中滚动全样本（冻结报价→未来收盘；信号市况未标记）",
 "|时段/组|周期|N/独立日|上涨|均值|中位|平均正/负|盈亏比|最差收盘|路径MAE N|","|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|"]
for g in groups:
    if g["strategy"] not in {"low_chase","momentum_control"}:
        continue
    report.append(f"|{g['slot']}/{g['strategy']}|{g['horizon']}|{g['sample_count']}/{g['distinct_anchor_dates']}|{g['positive_price_rate_pct']}%|{mark(g['mean_price_change_pct'])}|{mark(g['median_price_change_pct'])}|{mark(g['average_positive_change_pct'])}/{mark(g['average_negative_change_pct'])}|{g['payoff_ratio'] or '—'}|{mark(g['worst_close_change_pct'])}|{g['path_mae_sample_count']}|")
report += ["全样本统计使用生产分组；明细接口每时段最多返回200条，不把明细切片当全量。切片同日期、同窗口、两组各2条的配对描述见下表；未证明信号筛选深度或股票完全可比。真实胜率、净收益、样本成交性均未知。",
 "|时段|周期|共同日|各组N|V2正比例/均值/中位|对照正比例/均值/中位|","|---|---:|---:|---:|---|---|"]
def brief(s):
    return f"{100*s[2]/s[0]:.1f}% / {mark(s[3])} / {mark(s[4])}"
for slot,h,dates,g in matched:
    report.append(f"|{slot}|{h}|{len(dates)}|{2*len(dates)}|{brief(g['low_chase'])}|{brief(g['momentum_control'])}|")
report += ["### 本轮新增成熟（结果日12月23日，各组2条/1日）",
 "|时段/组|周期|信号日|正/总|均值与中位|最差/最好|目标日最差MAE|","|---|---:|---|---:|---:|---|"]
for h in (1,2,5,10):
    for slot in ("early_pair","late_pair"):
        for k in ("low_chase","momentum_control"):
            rows=[r for r in fresh if (r["horizon"],r["task_id"],r["cohort"])==(h,slot,k)]
            n,_,pos,avg,med,_,_,lo,hi=stats(rows)
            mae=[r["target_day_mae_pct"] for r in rows if r["target_day_mae_pct"] is not None]
            report.append(f"|{slot}/{k}|{h}|{rows[0]['signal_date']}|{pos}/{n}|{mark(avg)}|{mark(lo)}/{mark(hi)}|{mark(min(mae) if mae else None)}（{len(mae)}/{n}）|")
report += [f"新增32条价格结果，双源OHLCV且腾讯前推收盘一致{sum(r['target_day_mae_pct'] is not None for r in fresh)}/32；有分歧的行保留来源，MAE留空。目标日最低只是该日价格MAE，不是整段路径或可成交退出。",
 f"12月21日四条冻结V2续追T+2：正变化{stats(t2)[2]}/4，均值{mark(stats(t2)[3])}，中位{mark(stats(t2)[4])}，最差{mark(stats(t2)[7])}；两日价格MAE最差{mark(min((r['two_forward_sessions_mae_pct'] for r in t2 if 'two_forward_sessions_mae_pct' in r), default=None))}。保留前一轮T+1原记录。",
 "早尾同证券、信号日、版本、目标日配对（上式同一收盘基准）："]
for h in (1,2):
    for k in ("low_chase","momentum_control"):
        x=[r for r in same_stock if r["h"]==h and r["key"][2]==k]
        report.append(f"- T+{h}/{k}：{len(x)}个同股日，{len({r['key'][0] for r in x})}个独立日期，早盘减尾盘均值{mark(mean([r['early_minus_late_pp'] for r in x]) if x else None)}（百分点）。")
new=[r for r in frozen if r["date"]==T]
for run in new:
    assert len(run["candidates"])==2
    report.append(f"- {run['task_id']}原冻结2只；实时报价{run['fresh_quotes']}/{run['scanned']}，逐股日线{run['daily_checked']}；东财榜单失败记录 {run['provider_errors']}，实际覆盖局部420只而非全市场。T+1需等12月24日完成，今日不填结果。")
report += ["### 下一轮可证伪检验",
 "将“V2在弱结果日总能改善次日均值”作为已出现反例的强命题：本轮14:40 T+1 V2两条均负、旧对照两条均正。不能倒填入场时市况。未来冻结真实时点市场宽度，然后按日期隔离，比较共同窗口两组的正比例、中位、均值及成交后尾部；预注册保持负样本，达36/20且有费用、限价可成交与留出集才讨论。",
 "固定退出窗口需要原时点逐笔/盘口和成本；此次不把目标日OHLC或既有五分钟线当成交。低位30日及龙虎榜分层仍需可核验同T样本与原文。所有提案shadow_only，不调整风险门槛/权重、不自动交易。可作为最终综合的学习输入，不替代其他完整前置。"]
histbody=[headline(H),"跨日补证：仅使用12月8日生产原冻结4条影子观察，非新荐股；原当日完整研究缺口不以事后补填假完成。",
 "|周期|目标日|N/信号日|上涨数|均值|中位|最差收盘|最差目标日MAE|","|---|---|---:|---:|---:|---:|---:|---:|"]
for h,date in hist_days.items():
    x=[r for r in hist if r["horizon"]==h]
    n,d,p,a,m,_,_,lo,_=stats(x)
    histbody.append(f"|{h}|{date}|{n}/{d}|{p}/{n}|{mark(a)}|{mark(m)}|{mark(lo)}|{mark(min((r['target_day_mae_pct'] for r in x if r['target_day_mae_pct'] is not None),default=None))}|")
histbody += ["BaoStock与新浪同日未复权收盘核验16/16；逐行原始OHLCV及原时点JSON随归档。缺全程逐日或原订单、费用、盘口和限价可成交证据，MAE仅目标日。历史欠项已实质推进但保持partial，不自动移除。"]

def entry(rid,date,title,summary,paragraphs,full,evidence,src):
    status="completed" if full else "partial"
    report=dict(id=rid,date=date,market_date=date,task_id="learning_review",track="market_review",
        title=title,summary=summary,status=status,report_type="full_daily_research" if full else "historical_validation",
        analysis_completed=full,eligible_for_integrated_research=full,published_at=iso,recorded_at=iso,
        sources=src,source_urls=sources,body="\n\n".join(paragraphs).replace("|\n\n|","|\n|"),
        recommendation_ids=[],formal_candidate_count=0,verified_fill_count=0,actual_trade_win_rate_pct=None,
        actual_net_return_pct=None,model_weights_updated=False,buy_order_allowed=False,verified_fill_evidence=False,run_id=rid,
        learning_evidence=evidence)
    run=dict(id=rid+"-receipt",run_id=rid,task_id="learning_review",date=date,trigger="manual_backfill",
        started_at=iso,completed_at=iso,recorded_at=iso,status=status,analysis_completed=full,
        eligible_for_integrated_research=full,summary=summary,report_ids=[rid],recommendation_ids=[])
    if full:
        run["execution_claim"]="published_complete_receipt"
    return report,run
daily_paths=[f"backend/data/{p}/{T}.json" for p in ("baostock","sina_daily_full")]
a, ar=entry("learning-review-20261223-full-v1",T,"2026-12-23学习复核｜四周期前推与弱市反例",
    "32条新增到期价格观察；四条12月21日冻结续追T+2；同日期对照和早尾同股复核；无成交或调权。",
    report,True,{"new_maturity":fresh,"frozen":[r for r in frozen if r["date"]!=H],"matched":matched,
    "same_stock":same_stock,"cumulative_intraday":groups,"strategy_lab":lab["dual_objective_research"],
    "daily_coverage":{"baostock":bc,"sina":sc,"common":len(common),"field_conflicts":diffs},
    "recovery_distinct_keys":len(recover)},sources+daily_paths+["backend/data/learning.json#"+main["id"]])
b, br=entry("learning-review-20261208-frozen-forward-recovery-v1",H,"2026-12-08历史欠项｜四条原冻结四周期补证",
    "T+1/2/5/10共16条双源收盘观察补证；历史完整学习交付仍缺，保持partial。",
    histbody,False,{"frozen":[r for r in frozen if r["date"]==H],"observations":hist},
    sources+[f"backend/data/{p}/{d}.json" for p in ("baostock","sina_daily_full") for d in hist_days.values()])
print(json.dumps({"research":[a,b],"task_runs":[ar,br]},ensure_ascii=False,indent=2))
