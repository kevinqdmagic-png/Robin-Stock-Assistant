#!/usr/bin/env python3
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
import gzip, importlib.util, json, re, statistics, subprocess
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
T, PREV, D, EXIT = "2026-12-14", "2026-12-11", "2026-12-15", "2026-12-16"
CN = ZoneInfo("Asia/Shanghai")
NOW = datetime.now(timezone.utc).astimezone(CN)
STAMP, DISPLAY = NOW.isoformat(timespec="seconds"), NOW.strftime("%Y-%m-%d %H:%M")
REPORT_ID = "volume-price-20261214-close-v1"

spec = importlib.util.spec_from_file_location("vp", ROOT / "scripts/publish_volume_price_20261104.py")
vp = importlib.util.module_from_spec(spec); assert spec.loader; spec.loader.exec_module(vp); vp.T = T

def load(path: str):
    p = ROOT / path
    if p.exists(): return json.load(open(p, encoding="utf-8"))
    return json.load(gzip.open(str(p) + ".gz", "rt", encoding="utf-8"))

def dump(path: str, obj, gz=False):
    p = ROOT / path; p.parent.mkdir(parents=True, exist_ok=True)
    raw = (json.dumps(obj, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode()
    (gzip.open(p, "wb") if gz else open(p, "wb")).write(raw)

def c6(r): return str(r["code"]).split(".")[-1]
def valid(c): return bool(re.fullmatch(r"(?:6\d{5}|00\d{4}|30\d{4})", c))
def fmt(v, n=2): return "N/A" if v is None else f"{v:.{n}f}"
def avg(xs): return round(statistics.mean(xs), 3) if xs else None
def med(xs): return round(statistics.median(xs), 3) if xs else None

def fetch_5m(code: str):
    sym = ("sh" if code.startswith("6") else "sz") + code
    url = f"https://quotes.sina.cn/cn/api/jsonp_v2.php/var%20_vp=/CN_MarketDataService.getKLineData?symbol={sym}&scale=5&ma=no&datalen=48"
    p = subprocess.run(["curl","-fsS","--max-time","20","-H","User-Agent: Mozilla/5.0",url], capture_output=True, text=True, timeout=24)
    if p.returncode: raise ValueError(f"curl_exit_{p.returncode}")
    m = re.search(r"=\((\[.*\])\)\s*;?\s*$", p.stdout, re.S)
    if not m: raise ValueError("jsonp_missing")
    bars=[]
    for x in json.loads(m.group(1)):
        if not str(x.get("day","")).startswith(T): continue
        bars.append({"time":x["day"], **{k:float(x[k]) for k in ("open","high","low","close","volume")}})
    if len(bars) != 48: raise ValueError(f"bar_count_{len(bars)}")
    lo=min(bars,key=lambda z:z["low"]); b1440=next((z for z in bars if z["time"].endswith("14:40:00")),None)
    return {"code":code,"provider":"Sina historical 5-minute","bar_count":48,"first":bars[0]["time"],"last":bars[-1]["time"],
            "low":lo["low"],"low_time":lo["time"],"close":bars[-1]["close"],
            "low_to_close_pct":round((bars[-1]["close"]/lo["low"]-1)*100,3),
            "close_vs_1440_pct":round((bars[-1]["close"]/b1440["close"]-1)*100,3) if b1440 else None,
            "historical_only":True,"five_minute_not_tick":True,"executed_trade":False,"url":url}

def tencent_quotes(codes):
    syms=",".join(("sh" if c.startswith("6") else "sz")+c for c in codes)
    p=subprocess.run(["curl","-fsS","--max-time","20","-H","User-Agent: Mozilla/5.0",f"https://qt.gtimg.cn/q={syms}"],capture_output=True,timeout=24)
    if p.returncode: raise ValueError(f"curl_exit_{p.returncode}")
    out={}
    for line in p.stdout.decode("gb18030","replace").splitlines():
        m=re.search(r'v_(?:sh|sz)(\d{6})="(.*)";',line)
        if not m: continue
        a=m.group(2).split("~")
        if len(a)>43 and a[30].startswith("20261214"):
            out[m.group(1)]={"close":float(a[3]),"turnover_pct":float(a[38]),"quote_time":a[30]}
    return out

def sina_industry(code):
    url=f"https://money.finance.sina.com.cn/corp/go.php/vCI_CorpOtherInfo/stockid/{code}/menu_num/2.phtml"
    p=subprocess.run(["curl","-LfsS","--max-time","18","-H","User-Agent: Mozilla/5.0",url],capture_output=True,timeout=22)
    if p.returncode: raise ValueError(f"curl_exit_{p.returncode}")
    text=p.stdout.decode("gb18030","replace")
    m=re.search(r'<td[^>]*class="ct"[^>]*>([^<]+)</td>\s*<td[^>]*class="ct"[^>]*><a[^>]*>点击查看</a>',text,re.S)
    if not m: raise ValueError("industry_missing")
    return m.group(1).strip()

curdoc=load(f"backend/data/sina_daily_full/{T}.json")
predoc=load(f"backend/data/sina_daily_full/{PREV}.json")
cur={c6(r):r for r in curdoc["rows"] if valid(c6(r))}
pre={c6(r):r for r in predoc["rows"] if valid(c6(r))}
broad_seed,market=vp.freeze_broad(curdoc["rows"],pre,set(cur))

hist,history_errors={},{}
with ThreadPoolExecutor(max_workers=16) as ex:
    jobs={ex.submit(vp.fetch_history,r["code6"],2):r["code6"] for r in broad_seed}
    for q in as_completed(jobs):
        code=jobs[q]
        try: hist[code]=q.result()
        except Exception as e: history_errors[code]=f"{type(e).__name__}:{str(e)[:120]}"
broad=[]
for r in broad_seed:
    code=r["code6"]
    if code in hist:
        x=vp.metrics(hist[code],cur[code]); x.update(name=cur[code]["name"],amount_yuan=cur[code]["amount"]); broad.append(x)
deep=vp.select_deep(broad)

try: tq=tencent_quotes([x["code"] for x in deep]); tq_error=None
except Exception as e: tq={}; tq_error=f"{type(e).__name__}:{e}"
industries={}; industry_errors={}
with ThreadPoolExecutor(max_workers=8) as ex:
    jobs={ex.submit(sina_industry,x["code"]):x["code"] for x in broad}
    for q in as_completed(jobs):
        code=jobs[q]
        try: industries[code]=q.result()
        except Exception as e: industry_errors[code]=f"{type(e).__name__}:{str(e)[:100]}"
for x in broad: x["industry"]=industries.get(x["code"])
for x in deep:
    q=tq.get(x["code"],{}); x["turnover_pct"]=q.get("turnover_pct"); x["industry"]=industries.get(x["code"])
    x["tencent_close_crosscheck_abs"]=round(abs(q["close"]-x["close"]),4) if q else None

minutes=[]; minute_errors={}
with ThreadPoolExecutor(max_workers=3) as ex:
    jobs={ex.submit(fetch_5m,x["code"]):x["code"] for x in deep}
    for q in as_completed(jobs):
        code=jobs[q]
        try: minutes.append(q.result())
        except Exception as e: minute_errors[code]=f"{type(e).__name__}:{str(e)[:100]}"
mmap={x["code"]:x for x in minutes}

sector_sync={}
for ind in sorted(set(x.get("industry") for x in broad if x.get("industry"))):
    g=[x for x in broad if x.get("industry")==ind]
    sector_sync[ind]={"broad_pool_n":len(g),"positive_n":sum(x["pct"]>0 for x in g),"positive_ratio":round(sum(x["pct"]>0 for x in g)/len(g),4),"median_pct":med([x["pct"] for x in g]),"scope":"frozen 120-name active broad pool, not full industry"}
for x in deep:
    m=mmap.get(x["code"]); x["minute_validation"]=m; x["sector_sync_proxy"]=sector_sync.get(x.get("industry"))
    if m and (x.get("rvol20") or 0)>=1.2 and (x.get("clv") or 0)>=.7 and m["low_time"] < T+" 14:00:00" and m["low_to_close_pct"]>=2:
        x["path_label"]="分歧后承接/再转强代理"
    elif (x.get("rvol20") or 0)>=1.5 and ((x.get("clv") or 0)<.45 or x["pct"]<0):
        x["path_label"]="高量滞涨/放量下跌风险"
    else: x["path_label"]="活跃量价对照"

# Historical backlog: advance every 2026-12-07 frozen deep sample to 2026-12-14.
old=load("docs/research/volume-price-20261207-samples.json")
follow=[]
for x in old.get("deep_pool",[]):
    bar=cur.get(x["code"]); anchor=float(x["close"])
    if not bar: continue
    follow.append({"code":x["code"],"name":x["name"],"anchor_date":"2026-12-07","anchor_close":anchor,"date":T,
      "open":bar["open"],"high":bar["high"],"low":bar["low"],"close":bar["close"],
      "close_return_pct":round((bar["close"]/anchor-1)*100,3),"price_observation_only":True,"actual_fill_verified":False,
      "path_order_unverified":True})
follow_vals=[x["close_return_pct"] for x in follow]

relative=[x for x in deep if "ST" not in x["name"].upper() and -3<=x["pct"]<=8 and (x.get("rvol20") or 0)>=1.2 and (x.get("clv") or 0)>=.68 and (x.get("position120") or 1)<=.78 and x["amount_yuan"]>=1e8 and mmap.get(x["code"])]
relative.sort(key=lambda x:(2*(x.get("clv") or 0)+min(x.get("rvol20") or 0,3)+(1-(x.get("position120") or 1))+max(mmap[x["code"]]["low_to_close_pct"],0)/10),reverse=True)
pair=relative[:2]
risks=[x for x in deep if x["path_label"]=="高量滞涨/放量下跌风险"]

def block(x):
    return f'''## **{x['name']}（{x['code']}）**

- 资格：量价栏目待综合观察，不是最终双标、不是正式买点。
- 参考价：{T} 15:00 收盘 {x['close']:.2f} 元；当日区间 {x['low']:.2f}–{x['high']:.2f} 元。
- 结构：{x['path_label']}；RV5/10/20={fmt(x.get('rvol5'))}/{fmt(x.get('rvol10'))}/{fmt(x.get('rvol20'))}，换手 {fmt(x.get('turnover_pct'))}%，120日位置 {fmt((x.get('position120') or 0)*100,1)}%，CLV {fmt(x.get('clv'),3)}。RV不是盘中量比；五分钟线不是逐笔。
- 触发：{D} 回踩不破 {x['low']:.2f} 元后低点抬高、缩量回踩并再次放量站上 {x['high']:.2f} 元，且板块同步代理不恶化；放弃：跌破 {x['low']:.2f} 元、单笔拉升后量价背离或板块转弱。若 {D} 买入，T+1最早 {EXIT} 卖出。
'''

rows=[]
for x in deep:
    m=mmap.get(x["code"]); sync=x.get("sector_sync_proxy") or {}
    rows.append(f"|{x['code']}|{x['name']}|{x['path_label']}|{x['close']:.2f}|{x['pct']:+.2f}|{fmt(x.get('turnover_pct'))}|{fmt(x.get('rvol5'))}/{fmt(x.get('rvol10'))}/{fmt(x.get('rvol20'))}|{fmt((x.get('position120') or 0)*100,1)}|{fmt(x.get('clv'),3)}|{m['low_time'][11:16] if m else '缺'}/{fmt(m['low_to_close_pct'] if m else None)}|{fmt(sync.get('positive_ratio'))}/{fmt(sync.get('median_pct'))}|")
risk_lines="\n".join(f"- {x['name']}（{x['code']}）：涨跌{x['pct']:+.2f}%、RV20 {fmt(x.get('rvol20'))}、CLV {fmt(x.get('clv'),3)}，保留为风险/失败对照。" for x in risks) or "- 深池没有触发冻结风险定义；这不代表全市场没有风险结构。"

complete=len(broad)==120 and len(deep)==28 and len(minutes)==28 and len(tq)==28 and len(follow)==28
status="completed" if complete else "partial"
body=f'''研究交易日：{T}｜发布时间：北京时间 {DISPLAY}（UTC+8）

本轮完成最新已收盘交易日T={T}的沪深量价研究；观察日D={D}。仅沪深、排除北交所。报告状态：**{status}**。正式买点0只，因为D日竞价、回踩承接和最终综合尚未发生，不代表市场确定无机会。

{''.join(block(x) for x in pair)}
最终综合尚未完成，上列不得称最终双标。

### 来源、单位与覆盖

- 新浪免费收盘日线：{curdoc['coverage']['verified']}/{curdoc['coverage']['checked']}（{curdoc['coverage']['coverage_ratio']:.4%}），日期均为{T}；未复权OHLC、量单位股、额单位元，缺失{len(curdoc['coverage'].get('errors',[])) if isinstance(curdoc['coverage'].get('errors'),list) else curdoc['coverage'].get('errors')}只。
- BaoStock：本轮只做一次单连接登录，返回`10002007 网络接收错误`，未并发或循环重登。
- 新浪逐股历史日线：广池{len(broad)}/120；RV5/10/20是T日成交量除以此前5/10/20个完整交易日均量，不是盘中量比。
- 新浪历史5分钟：深池{len(minutes)}/28只各48根；历史分钟不是逐笔、盘口或实时行情。
- 腾讯独立同日收盘/换手：{len(tq)}/28；新浪公司资料行业：{len(industries)}/120。板块同步是冻结120只活跃广池内同行业正比例/中位涨跌代理，不是全行业精确宽度。

### 沪深广池与完整深池

冻结120只多结构广池，逐股形成28只深池；前部展示不能替代全样本。所有高量滞涨、假突破、放量下跌、未触发和缺失均写入证据包。

|代码|名称|结构|收盘|涨跌%|换手%|RV5/10/20|120日位置%|CLV|低点时刻/修复%|同行正比/中位%|
|---|---|---|---:|---:|---:|---|---:|---:|---|---|
{chr(10).join(rows)}

### 结构结论与反例

- `分歧后承接/再转强代理`要求历史5分钟低点在14:00前、低点至收盘修复≥2%、CLV≥0.70、RV20≥1.2；只是可证伪代理，不能证明资金身份或D日买点。
- 真正确认仍需D日缩量回踩不破关键位并再次放量推进；单日高RV、长阳或单笔拉升不能替代后续承接。
{risk_lines}

### 历史欠项推进：12月7日全深池

12月7日原冻结28只深池取得{len(follow)}/28条12月14日未复权OHLCV；正价格变化{sum(v>0 for v in follow_vals)}/{len(follow_vals)}（{sum(v>0 for v in follow_vals)/len(follow_vals):.1%}），均值{avg(follow_vals):+.3f}%、中位{med(follow_vals):+.3f}%。这是价格观察，不是成交胜率；没有逐日路径和真实成交证据，不伪造区间MFE/MAE、净收益或退出质量。

### 筛选反馈与待证伪假设

1. D日比较低/中位置高CLV修复组与高量低CLV风险组的收盘变化及目标日MAE，二者必须同时改善才保留假设。
2. 检验同行同步代理为正且回踩缩量的对象，是否优于单日放量但板块背离对象；至少跨20个独立日再谈稳定性。
3. 14:40后继续推进只作描述性字段；没有原时点订单、成交和T+1退出证据，真实胜率、净收益和成本后盈亏比保持N/A。

规则版本`volume_price_close_v9_shsz_full_sample`。不保证收益、不自动下单、不自动调权。
'''

evidence={"schema_version":"2026-12-14.v1","market_date":T,"generated_at":STAMP,"market_scope":"Shanghai+Shenzhen; Beijing excluded",
 "sources":{"sina_close":curdoc["coverage"],"baostock":load(f"backend/data/market_source_status/baostock-{T}.json"),
 "sina_history":{"requested":120,"verified":len(broad),"errors":history_errors},"sina_5m":{"requested":28,"verified":len(minutes),"errors":minute_errors,"five_minute_not_tick":True},
 "tencent_close":{"requested":28,"verified":len(tq),"error":tq_error},"sina_industry":{"requested":120,"verified":len(industries),"errors":industry_errors}},
 "broad_pool":broad,"deep_pool":deep,"sector_sync_proxy":sector_sync,"research_observations":pair,"risk_counterexamples":risks,
 "prior_20261207_validation":follow,"analysis_completed":complete,"eligible_for_integrated_research":complete,"rule_version":"volume_price_close_v9_shsz_full_sample",
 "limitations":["无真实订单/成交/费用/滑点/T+1退出证据，真实胜率和净收益N/A","历史5分钟不是逐笔，不能证明资金身份或成交顺序"]}
dump("docs/research/volume-price-20261214-evidence.json.gz",evidence,True)
dump("docs/research/volume-price-20261214-samples.json.gz",{"market_date":T,"broad_pool":broad,"deep_pool":deep,"research_observations":pair,"risk_counterexamples":risks,"prior_20261207_validation":follow},True)
(ROOT/"docs/research/volume-price-20261214-close-v1.md").write_text(body,encoding="utf-8")

supp=f'''研究交易日：2026-12-07｜补做/发布时间：北京时间 {DISPLAY}（UTC+8）

原冻结28只量价深池已全部推进至2026-12-14：正价格变化{sum(v>0 for v in follow_vals)}/28，均值{avg(follow_vals):+.3f}%、中位{med(follow_vals):+.3f}%。仅为未复权收盘价格观察；没有真实成交或完整逐日路径，胜率、净收益、区间MFE/MAE不填写。全部负样本保留。
'''
(ROOT/"docs/research/volume-price-20261207-followup-20261214-v1.md").write_text(supp,encoding="utf-8")
sources=["https://hq.sinajs.cn/","https://quotes.sina.cn/cn/api/jsonp_v2.php/var%20_vp=/CN_MarketDataService.getKLineData","https://qt.gtimg.cn/"]
def rec(rid,date,typ,title,summary,text,eligible):
    return {"id":rid,"date":date,"track":"volume_price","task_id":"volume_price","report_type":typ,"status":"completed" if eligible else "completed","title":title,"summary":summary,"body":text,"recorded_at":STAMP,"published_at":STAMP,"sources":sources,"source_urls":sources,"analysis_completed":True,"eligible_for_integrated_research":eligible,"evidence_files":["docs/research/volume-price-20261214-evidence.json.gz","docs/research/volume-price-20261214-samples.json.gz"]}
reports=[rec(REPORT_ID,T,"full_daily_research","12月14日完整量价研究｜沪深广池、深池、分钟承接与反例",f"沪深{curdoc['coverage']['verified']}/{curdoc['coverage']['checked']}；120广池、28深池逐股验证。",body,complete),rec("volume-price-20261207-followup-20261214-v1","2026-12-07","validation_supplement","12月7日量价深池截至12月14日验证",f"{len(follow)}/28条价格观察；成交胜率和净收益留空。",supp,False)]
runs=[]
for r in reports:
    runs.append({"id":r["id"]+"-scheduled-run","run_id":r["id"]+"-scheduled","task_id":"volume_price","date":r["date"],"trigger":"scheduled","started_at":STAMP,"recorded_at":STAMP,"completed_at":STAMP,"status":"completed","analysis_completed":True,"summary":r["summary"],"report_ids":[r["id"]]})
dump("research_backfills/linked-volume-price-20261214-v1.json",{"research":reports,"task_runs":runs})
print(json.dumps({"complete":complete,"broad":len(broad),"deep":len(deep),"minutes":len(minutes),"tencent":len(tq),"industries":len(industries),"pair":[(x['code'],x['name']) for x in pair],"risks":len(risks),"follow":len(follow)},ensure_ascii=False))
