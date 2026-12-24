"""Replay archived point-in-time evidence; no changes to model rules."""
import gzip
import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from statistics import mean, median

root = Path(__file__).resolve().parents[1]
capture = Path(sys.argv[1])
T = "2026-12-24"
def load(p):
    return json.loads(gzip.open(p,"rt").read() if p.suffix==".gz" else p.read_text())
def api(x):
    d=load(capture/(x+".json"))
    assert d["ok"]
    return d
def market(provider,date):
    p=root/f"backend/data/{provider}/{date}.json"
    if not p.exists(): p=p.with_suffix(".json.gz")
    d=load(p)
    assert d["trade_date"]==date and d["coverage"]["verified"]==len(d["rows"])
    out={}
    for r in d["rows"]:
        assert r["date"]==date and r["adjustment"]=="none" and r["volume_unit"]=="shares"
        assert r["code"].startswith(("sh.6","sz.0","sz.3"))
        assert r["high"]>=max(r["open"],r["close"])>=min(r["open"],r["close"])>=r["low"]
        assert r["code"][-6:] not in out
        out[r["code"][-6:]]=r
    return out,d["coverage"],str(p.relative_to(root))
bao,bc,bp=market("baostock",T)
sina,sc,sp=market("sina_daily_full",T)
keys=set(bao)&set(sina)
fields=("open","high","low","close","volume")
diff={f:sum(abs(bao[c][f]-sina[c][f])>1e-6 for c in keys) for f in fields}
amount=max(abs(bao[c]["amount"]-sina[c]["amount"]) for c in keys)
main,prev=load(root/"backend/data/learning.json")["runs"][-2:][::-1]
lab=api("lab")
assert main["date"]==T and prev["date"]==lab["snapshot_date"] and main["evaluations"]==prev["evaluations"]
intraday=[api(n+"200") for n in ("early","late")]
records=[r for d in intraday for r in d["items"]]
groups=[g for d in intraday for g in d["dual_objective_research"]["groups"]]
frozen=[r for n in ("earlylive","live") for r in api(n)["items"] if r["date"] in (T,"2026-12-23")]
def pc(p,q): return (p/q-1)*100
def fmt(x): return "缺" if x is None else f"{x:+.3f}%"
def stat(rows):
    vs=[r["price_change_from_quote_pct"] for r in rows]
    return f"{sum(v>0 for v in vs)}/{len(vs)}；{fmt(mean(vs))}；{fmt(median(vs))}；{fmt(min(vs))}"
new=[]
for r in records:
    if r["target_date"]!=T: continue
    q,c,v=r["signal_quote"],r["code"],r["target_unadjusted_close"]
    assert not r["executed_trade"] and abs(pc(v,q)-r["price_change_from_quote_pct"])<.00051
    b,s=bao.get(c),sina.get(c)
    agree=b and s and all(abs(b[f]-s[f])<1e-6 for f in fields) and abs(b["close"]-v)<1e-6
    new.append({**r,"bao":b,"sina":s,"target_mae":min(0,pc(b["low"],q)) if agree else None})
assert len(new)==len({r["id"] for r in new})==32
pair={}
for r in records:
    if r["horizon"] in (1,2):
        k=(r["cohort"],r["model_version"],r["signal_date"],r["code"],r["horizon"],r["target_date"],r["target_unadjusted_close"])
        pair.setdefault(k,{})[r["task_id"]]=r
pair=[(k,v) for k,v in pair.items() if len(v)==2]
hist=load(root/"research_backfills/linked-learning-review-20261223-v1.json")["research"][1]
assert hist["date"]=="2026-12-08"
pathdates=["2026-12-"+str(i).zfill(2) for i in (9,10,11,14,15,16,17,18,21,22)]
history=[market("sina_daily_full",d) for d in pathdates]
paths={}
for f in hist["learning_evidence"]["frozen"]:
    for c in f["candidates"]:
        key=c["code"]
        rows=[bars[key] for bars,_,_ in history]
        assert all(rows[j]["preclose"]==rows[j-1]["close"] for j in range(1,len(rows)))
        for e in hist["learning_evidence"]["observations"]:
            if e["code"]==key:
                assert rows[e["horizon"]-1]["close"]==e["target_unadjusted_close"]
        paths[key]={"original":c,"rows":rows,"horizon_mae":{
             h:min(0,min(pc(r["low"],c["price"]) for r in rows[:h])) for h in (1,2,5,10)}}
assert len(paths)==4
stamp=datetime.now(timezone(timedelta(hours=8)))
ts=stamp.isoformat(timespec="seconds")
def head(d):return f"研究交易日：{d}｜发布时间：北京时间 {stamp:%Y-%m-%d %H:%M}（UTC+8）"
base="https://robin-stock-api-production.up.railway.app"
urls=[base+x for x in ("/api/learning","/api/strategy-lab","/api/intraday-performance?slot=early_pair&limit=200","/api/intraday-performance?slot=late_pair&limit=200","/api/daily-results?date="+T,"/api/intraday-live?slot=early_pair","/api/intraday-live?slot=late_pair")]
B=[head(T),"观察日D=2026-12-25。本模块无新增正式买点或最终双标。只追踪历史影子样本，不构成交易推荐。",
f"沪深未复权同日 OHLCV（股、元）：BaoStock {bc['verified']}/{bc['checked']}，新浪 {sc['verified']}/{sc['checked']}，共同{len(keys)}只；字段不一致数{diff}，最大额差{amount:.2f}元。覆盖分母不混算。腾讯前推收盘及两独立档案OHLCV一致{sum(r['target_mae'] is not None for r in new)}/32；冲突时缺MAE。",
"结果日市场复盘：上涨2717、下跌2271，强于12月23日695/4478；不把收盘宽度回填为信号时点市况。原冻结按局部报价覆盖，不代表全市场。12月24日09:50和14:40各2条冻结，次日收盘前不填T+1。",
"主快照31条，与前一天逐条相同；不把滚动快照当新增。去重后每周期17条/8独立基准日（7信号日）：",
"|周期|上涨比例|均值|中位|路径不利变动≤−5%|\n|---|---:|---:|---:|---:|"]
for h,z in lab["horizons"].items():
    B[-1]+=f"\n|T+{h}|{z['positive_pct']}%|{fmt(z['average_price_change_pct'])}|{fmt(z['median_price_change_pct'])}|{z['adverse_below_minus_5_pct']}%|"
B+=["上涨比例T+2>T+1>T+5>T+10；均值T+1>T+2>T+5>T+10；中位T+2>T+1>T+10>T+5。未达36/20。分策略、实际基准与绝对盈亏/尾部见附证。",
"### 新到期样本（各组N=2/1独立信号日）",
"|时段|周期|信号日|V2上涨数；均值；中位；最差|旧组同指标|两组目标日MAE各自最差|\n|---|---|---|---|---|---|"]
matched=[]
for slot in ("early_pair","late_pair"):
    for h in (1,2,5,10):
        a,b=([r for r in new if r["task_id"]==slot and r["horizon"]==h and r["cohort"]==k] for k in ("low_chase","momentum_control"))
        assert len(a)==len(b)==2
        w=lambda rows:fmt(min((r["target_mae"] for r in rows if r["target_mae"] is not None),default=None))
        B[-1]+=f"\n|{slot}|T+{h}|{a[0]['signal_date']}|{stat(a)}|{stat(b)}|{w(a)} / {w(b)}|"
        rr=[x for x in records if x["task_id"]==slot and x["horizon"]==h]
        ds=sorted({r["signal_date"] for r in rr})
        pools=[[r for r in rr if r["signal_date"]==d and r["cohort"]==k] for d in ds for k in ("low_chase","momentum_control")]
        ok=[i for i in range(len(ds)) if all(len({r["code"] for r in pools[2*i+j]})==len(pools[2*i+j])==2 for j in (0,1))]
        aa,bb=([r for i in ok for r in pools[2*i+j]] for j in (0,1))
        if ok: matched.append([slot,h,[ds[i] for i in ok],stat(aa),stat(bb)])
B+=["### 同日对照与失败归因","以下按同一个信号日、同时段各两只比较。明细接口每时段上限200，不能视作全量。未证实筛选深度或原时点市场环境可比。"]
for slot,h,ds,a,b in matched:
    B.append(f"- {slot} T+{h} {len(ds)}日、各组{2*len(ds)}条：V2 {a}；对照 {b}。")
B+=["早尾同股、同版本、同结果日：12月23日同一只V2影子股的12月24日收盘相同；早尾T+1分别−0.582%和−1.014%。差0.432个百分点只来自原冻结报价差，不是两个独立样本或可实现时点收益。其余匹配行附证保留。",
"早盘V2本批T+1均值强于对照，但T+5两条均跌且最差−22.978%，不能由短窗胜出推导延长持有；尾盘T+1 V2均值优势来自一条上涨，比例低于旧对照。下一轮预注册按冻结市场宽度分层、日期隔离验证；同时要求中位和MAE改善，不挑赢家。",
"### 滚动累计分组",
"|时段/版本|周期|N/日|上涨%|均值/中位|平均正/负|盈亏比|最差|路径MAE数|\n|---|---|---|---:|---|---|---:|---:|---:|"]
for g in groups:
    B[-1]+=f"\n|{g['slot']}/{g['version']}|{g['horizon']}|{g['sample_count']}/{g['distinct_anchor_dates']}|{g['positive_price_rate_pct']}|{fmt(g['mean_price_change_pct'])}/{fmt(g['median_price_change_pct'])}|{fmt(g['average_positive_change_pct'])}/{fmt(g['average_negative_change_pct'])}|{g['payoff_ratio']}|{fmt(g['worst_close_change_pct'])}|{g['path_mae_sample_count']}|"
B+=["路径MAE为零样本的滚动组不借用目标日MAE。当前只有日线/原报价，不证明排队可成交或真实费用，不比较实际退出净值。真实胜率、净收益留空。低位与龙虎榜独立报告已交付，学习只供最终综合引用，不代填独立打板/综合。规则与权重不变。"]
H=[head(hist["date"]),"在上一轮目标日补证基础上，补齐原四条冻结的每个后续交易日最低价路径。12月9日至22日共10个沪深交易日、40条同日未复权新浪日线；四个到期日收盘与上一轮双源核价一致；连续日前收逐条与前日收盘一致。中间日最低仅单源；不补造逐笔、排队或成交。",
"|周期|四条中最差目标日MAE|四条中最差累计路径MAE|\n|---|---:|---:|"]
for h in (1,2,5,10):
    target=min(e["target_day_mae_pct"] for e in hist["learning_evidence"]["observations"] if e["horizon"]==h)
    H[-1]+=f"\n|T+{h}|{fmt(target)}|{fmt(min(p['horizon_mae'][h] for p in paths.values()))}|"
H+=["用同一冻结价，累计只计算其后完整交易日最低价。历史完整同T学习研究仍不足，保留partial；不将此新增证据称为既往实盘表现。"]
def item(id,d,title,summary,body,evidence,src,full):
    template=load(root/"research_backfills/linked-learning-review-20261223-v1.json")
    i=0 if full else 1
    report={**template["research"][i], "id":id,"run_id":id,"date":d,"market_date":d,"title":title,"summary":summary,
      "published_at":ts,"recorded_at":ts,"body":"\n\n".join(body),"sources":src,"source_urls":urls,"learning_evidence":evidence}
    run={**template["task_runs"][i],"id":id+"-receipt","run_id":id,"date":d,"summary":summary,
      "started_at":ts,"completed_at":ts,"recorded_at":ts,"report_ids":[id]}
    return report,run
a,ar=item("learning-review-20261224-full-v1",T,"12月24日学习复核｜四周期、同日对照与早尾同股",
 "32条新到期结果；同日对照与早尾同股复核；无成交净收益或调权。",B,
 {"new_maturity":new,"main_groupings":lab["dual_objective_research"],"rolling":groups,"common_day":matched,"same_stock":pair,
  "coverage":{"bao":bc,"sina":sc,"common":len(keys),"conflicts":diff},"frozen":frozen},
 urls+[bp,sp,"backend/data/learning.json#"+main["id"]],True)
b,br=item("learning-review-20261208-full-path-supplement-v1",hist["date"],"12月8日欠项补证｜十日逐日最低价路径",
 "四条原观察补齐40条日线；历史全模块仍partial。",H,paths,[p for _,_,p in history],False)
print(json.dumps({"research":[a,b],"task_runs":[ar,br]},ensure_ascii=False,separators=(",",":")))
