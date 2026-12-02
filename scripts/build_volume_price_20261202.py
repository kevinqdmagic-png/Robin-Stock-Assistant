#!/usr/bin/env python3
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
import gzip, json, re, statistics, subprocess, sys
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import publish_volume_price_20261104 as vp

T, PREV, D, EXIT = "2026-12-02", "2026-12-01", "2026-12-03", "2026-12-04"
NOW = datetime.now(timezone.utc).astimezone(ZoneInfo("Asia/Shanghai"))
STAMP, DISPLAY = NOW.isoformat(timespec="seconds"), NOW.strftime("%Y-%m-%d %H:%M")

def load(path):
    p=ROOT/path
    if p.exists(): return json.load(open(p))
    return json.load(gzip.open(str(p)+".gz","rt",encoding="utf-8"))
def dump(path,obj,gz=False):
    p=ROOT/path; p.parent.mkdir(parents=True,exist_ok=True)
    raw=(json.dumps(obj,ensure_ascii=False,indent=2,sort_keys=True)+"\n").encode()
    (gzip.open(p,"wb") if gz else open(p,"wb")).write(raw)
def c6(r): return str(r["code"]).split(".")[-1]
def valid(c): return bool(re.fullmatch(r"(?:6\d{5}|00\d{4}|30\d{4})",c))
def f(x,n=2): return "N/A" if x is None else f"{x:.{n}f}"

curdoc=load(f"backend/data/sina_daily_full/{T}.json")
predoc=load(f"backend/data/sina_daily_full/{PREV}.json")
cur={c6(r):r for r in curdoc["rows"] if valid(c6(r))}
pre={c6(r):r for r in predoc["rows"] if valid(c6(r))}
vp.T=T
broad, market=vp.freeze_broad(curdoc["rows"],pre,set(cur))
hist,errors={},{}
with ThreadPoolExecutor(max_workers=20) as ex:
    jobs={ex.submit(vp.fetch_history,r["code6"],2):r["code6"] for r in broad}
    for q in as_completed(jobs):
        code=jobs[q]
        try: hist[code]=q.result()
        except Exception as e: errors[code]=f"{type(e).__name__}:{e}"
metrics=[]
for r in broad:
    code=r["code6"]
    if code in hist:
        m=vp.metrics(hist[code],cur[code]); m["name"]=cur[code]["name"]; m["amount"]=cur[code]["amount"]
        metrics.append(m)
deep=vp.select_deep(metrics)

# Independent Tencent close quote cross-check for the frozen deep pool.
symbols=",".join(("sh" if x["code"].startswith("6") else "sz")+x["code"] for x in deep)
url="https://qt.gtimg.cn/q="+symbols
turnover={}; tq_error=None
try:
    p=subprocess.run(["curl","-fsS","--max-time","20","-H","Referer: https://gu.qq.com/",url],capture_output=True,check=True,timeout=23)
    for line in p.stdout.decode("gb18030","replace").splitlines():
        m=re.search(r'="(.*)";',line)
        if not m: continue
        a=m.group(1).split("~")
        if len(a)>38 and re.fullmatch(r"\d{6}",a[2]) and a[30].startswith("20261202"):
            turnover[a[2]]={"turnover_pct":float(a[38]),"quote_time":a[30],"close":float(a[3])}
except Exception as e: tq_error=f"{type(e).__name__}:{e}"
for x in deep:
    q=turnover.get(x["code"],{})
    x["turnover_pct"]=q.get("turnover_pct"); x["turnover_quote_time"]=q.get("quote_time")
    x["sector_sync"]="统一板块分类源未取得；保留为D日二次触发条件"

support=[x for x in deep if "ST" not in x["name"].upper()
         and not any(t in x["tags"] for t in ("高位爆量滞涨/长上影风险","放量下跌"))
         and any(t in x["tags"] for t in ("低位首次放量/推进代理","放量突破","日线分歧转强代理"))
         and x["pct"]<=10.5 and (x.get("position120") or 1)<=.70 and (x.get("clv") or 0)>=.55]
support=sorted(support,key=lambda x:((x.get("rvol20") or 0)*(x.get("clv") or 0)+(1-(x.get("position120") or 1))*2),reverse=True)[:5]
risks=[x for x in deep if any(t in x["tags"] for t in ("高位爆量滞涨/长上影风险","放量下跌"))]
if len(support)<3:
    for x in sorted(deep,key=lambda x:((x.get("rvol20") or 0)*(x.get("clv") or 0)),reverse=True):
        if "ST" not in x["name"].upper() and x not in support and x not in risks:
            support.append(x)
        if len(support)>=3: break

# Advance one backlog: every frozen 2026-12-01 deep sample to the 12/01 close.
old=load("docs/research/volume-price-20261201-samples.json")
follow=[]
for x in old.get("deep_pool",[]):
    bar=cur.get(x["code"]); anchor=float(x["close"])
    if not bar: continue
    follow.append({"code":x["code"],"name":x["name"],"anchor_date":"2026-12-01","anchor_close":anchor,"date":T,
      "open":bar["open"],"high":bar["high"],"low":bar["low"],"close":bar["close"],
      "close_return_pct":(bar["close"]/anchor-1)*100,"period_mfe_unavailable":True,"period_mae_unavailable":True,
      "price_observation_only":True,"actual_fill_verified":False})

header=f"研究交易日：{T}｜发布时间：北京时间 {DISPLAY}（UTC+8）"
def block(x):
    return f'''## **{x['name']}（{x['code']}）**

- 资格：量价栏目待综合观察，不是最终双标、不是正式买点。
- 参考价：{T} 15:00 收盘 {x['close']:.2f} 元；当日区间 {x['low']:.2f}–{x['high']:.2f} 元。
- 结构：{'、'.join(x['tags'])}；RV5/10/20={f(x['rvol5'])}/{f(x['rvol10'])}/{f(x['rvol20'])}，换手 {f(x['turnover_pct'])}%，120日位置 {f(x['position120']*100,1)}%，CLV {f(x['clv'],3)}。RV是收盘日成交量/此前日均量，不是盘中量比；五分钟线不是逐笔。
- 触发：{D} 回踩不破 {x['low']:.2f} 元后低点抬高、缩量回踩并再次放量站上 {x['high']:.2f} 元，同时板块同步；放弃：跌破 {x['low']:.2f} 元、单笔拉升后量价背离或板块转弱。若 {D} 买入，T+1最早 {EXIT} 卖出。
'''
rows="\n".join(f"|{x['code']}|{x['name']}|{'、'.join(x['tags'])}|{x['close']:.2f}|{x['pct']:.2f}|{f(x['turnover_pct'])}|{f(x['rvol5'])}/{f(x['rvol10'])}/{f(x['rvol20'])}|{f(x['position120']*100,1)}|{f(x['clv'],3)}|{'是' if x['breakout20'] else '否'}|" for x in deep)
risk_lines="\n".join(f"- {x['name']}（{x['code']}）：{'、'.join(x['tags'])}，涨跌 {x['pct']:.2f}%、RV20 {f(x['rvol20'])}、CLV {f(x['clv'],3)}；列为失败/风险对照。" for x in risks) or "- 深池未出现满足冻结定义的高量滞涨/放量下跌；不能据此推断全市场没有风险结构。"
body=header+"\n\n"+"\n".join(block(x) for x in support[:3])+f'''
### 完整性与来源

- 沪深收盘快照 {curdoc['coverage']['verified']}/{curdoc['coverage']['checked']}（{curdoc['coverage']['coverage_ratio']:.2%}），排除北交所；新浪未复权 OHLCV，量单位股、额单位元。BaoStock 单次登录失败 `ValueError:snapshot_coverage_invalid` 后未并发重登。
- 冻结 {len(broad)} 只多结构广池，{len(metrics)}/{len(broad)} 历史日线成功；{len(deep)} 只深池逐股计算 RV5/10/20、20/60/120日位置、CLV、上下影、突破/回踩。腾讯同日收盘报价 {len(turnover)}/{len(deep)} 补充换手与收盘交叉核验。
- 板块统一分类源本轮缺失，不能伪造板块同步；该字段作为 {D} 二次触发门槛。正式买点为0只，因为次日竞价、回踩承接与板块条件尚未发生，不代表市场确定无机会。

### 深池逐股验证

|代码|名称|结构|收盘|涨跌%|换手%|RV5/10/20|120日位置%|CLV|突破20日|
|---|---|---|---:|---:|---:|---|---:|---:|---|
{rows}

### 结构结论与反例

- “分歧→承接→再转强”只做日线代理初筛：下探后收高、RV放大且价格推进；真实分时顺序必须由 {D} 当时分钟证据确认，不能由日线高低反推。
- 放量突破只有在后续缩量回踩不破关键位、再次放量推进时才算继续确认；单日高RV或涨停不是持续性结论。
{risk_lines}

### 全样本与统计边界

- 前部3只展示不替代 {len(broad)} 广池、{len(deep)} 深池；所有失败、未触发、风险结构和数据缺失保存在证据包。
- 当前只有价格观察，没有真实成交；已验证成交胜率与净收益留空，小样本不自动调权。
'''

vals=[x["close_return_pct"] for x in follow]
missing_follow=[f"{x['name']}（{x['code']}）" for x in old.get("deep_pool",[]) if x["code"] not in cur]
supp=f'''研究交易日：2026-12-01｜补做/发布时间：北京时间 {DISPLAY}（UTC+8）

### 12月1日全深池截至12月2日验证

- 原冻结28只深池，取得 {len(follow)}/28 条12月2日未复权 OHLCV；正价格变化 {sum(v>0 for v in vals)}/{len(vals)}，均值 {statistics.mean(vals):.3f}%，中位数 {statistics.median(vals):.3f}%。
- 缺失样本：{'、'.join(missing_follow) if missing_follow else '无'}；保留缺失，不从其他日期回填。
- 以上是价格观察，不是成交胜率；无原时点成交证据，净收益留空。因中间完整路径未逐日重建，本轮不伪造区间MFE/MAE。
'''

evidence={"schema_version":"2026-12-02.v1","market_date":T,"generated_at":STAMP,"sources":{"sina_close":curdoc["coverage"],"sina_history":{"verified":len(metrics),"requested":len(broad),"errors":errors},"baostock":{"ok":False,"error":"ValueError:snapshot_coverage_invalid","single_login":True},"tencent_turnover":{"verified":len(turnover),"requested":len(deep),"error":tq_error,"url":url}},"broad_pool":broad,"deep_pool":deep,"research_observations":support,"risk_counterexamples":risks,"prior_20261201_validation":follow}
dump("docs/research/volume-price-20261202-evidence.json.gz",evidence,True)
dump("docs/research/volume-price-20261202-samples.json.gz",{"market_date":T,"broad_pool":broad,"deep_pool":deep,"research_observations":support,"risk_counterexamples":risks,"prior_20261201_validation":follow},True)
(ROOT/"docs/research/volume-price-20261202-close-v1.md").write_text(body,encoding="utf-8")
(ROOT/"docs/research/volume-price-20261201-followup-20261202-v1.md").write_text(supp,encoding="utf-8")
sources=["https://hq.sinajs.cn/","https://quotes.sina.cn/cn/api/jsonp_v2.php/var%20_vp=/CN_MarketDataService.getKLineData",url]
def rec(id,date,typ,title,summary,text,eligible):
    return {"id":id,"date":date,"track":"volume_price","task_id":"volume_price","report_type":typ,"status":"completed","title":title,"summary":summary,"body":text,"recorded_at":STAMP,"published_at":STAMP,"sources":sources,"source_urls":sources,"analysis_completed":True,"eligible_for_integrated_research":eligible,"evidence_files":["docs/research/volume-price-20261202-evidence.json.gz","docs/research/volume-price-20261202-samples.json.gz"]}
reports=[rec("volume-price-20261202-close-v1",T,"full_daily_research","12月2日完整量价研究｜沪深广池、深池与反例",f"沪深{curdoc['coverage']['verified']}/{curdoc['coverage']['checked']}；{len(broad)}广池、{len(deep)}深池逐股验证。",body,True),rec("volume-price-20261201-followup-20261202-v1","2026-12-01","validation_supplement","12月1日量价深池截至12月2日验证",f"{len(follow)}/28条价格观察；成交胜率和净收益留空。",supp,False)]
runs=[]
for r in reports:
    runs.append({"id":r["id"]+"-scheduled-run","run_id":r["id"]+"-scheduled","task_id":"volume_price","date":r["date"],"trigger":"scheduled","started_at":STAMP,"recorded_at":STAMP,"completed_at":STAMP,"status":"completed","analysis_completed":True,"summary":r["summary"],"report_ids":[r["id"]]})
dump("research_backfills/linked-volume-price-20261202-v1.json",{"research":reports,"task_runs":runs})
print(json.dumps({"broad":len(broad),"history":len(metrics),"deep":len(deep),"turnover":len(turnover),"observations":[(x['code'],x['name']) for x in support],"risks":len(risks),"follow":len(follow)},ensure_ascii=False))

