"""Recheck the unmatched archived 600293 five-minute volume without changing v1."""
import json
from datetime import datetime, timezone
from zoneinfo import ZoneInfo
from collect_volume_price_20261228 import DOC, ROOT, eastmoney, gzload, write

T="2026-12-28"
C="600293"
RID="volume-price-20261228-minute-reconcile-20261230-v1"
SOURCE="docs/research/volume-price-20261228-evidence.json.gz"
POINT="docs/research/market-review-20261228-sina-full-compact.json.gz"

def run():
    stamp=datetime.now(timezone.utc).astimezone(ZoneInfo("Asia/Shanghai")).isoformat(timespec="seconds")
    z=gzload(ROOT/POINT)
    daily=next(x for v in z["rows"] if (x:=dict(zip(z["fields"],v)))["code"]=="sh."+C)
    origin=gzload(ROOT/SOURCE)
    raw=eastmoney(C,5)
    bars=raw.get("bars",[])
    expected=[f"{T} {m//60:02}:{m%60:02}" for m in [*range(575,691,5),*range(785,901,5)]]
    exact=[x[0] for x in bars]==expected
    ohlc=(bars[0][1],max(x[3] for x in bars),min(x[4] for x in bars),bars[-1][2]) if exact else None
    matched=bool(ohlc and all(abs(a-daily[k])<=.001 for a,k in zip(ohlc,("open","high","low","close"))))
    total=sum(x[5] for x in bars) if exact else None
    relative=abs(total-daily["volume"])/daily["volume"] if total is not None else None
    ok=matched and relative is not None and relative<=max(.001,100/daily["volume"])
    status="completed" if ok else "partial"
    evid=f"docs/research/{RID}-evidence.json.gz"
    write(ROOT/evid,dict(date=T,code=C,observed_as_of=stamp,original_source=SOURCE,
        original_error=origin["merr"].get(C),daily=daily,eastmoney=raw,ohlc_match=matched,
        matched_times=exact,minute_volume_shares=total,relative_delta=relative,verified=ok))
    summary=("三峡新材历史分钟缺项已按原容差对账；原报告不变。" if ok else "三峡新材历史分钟重查，完整对账仍缺。")
    vol=f"{total:,.0f}股，差{relative:.4%}" if relative is not None else "缺量"
    body=f"""研究交易日：{T}｜发布时间：北京时间 {stamp[:16].replace('T',' ')}（UTC+8）

## **三峡新材（600293）**

历史数据补证，不是新观察或买点。原日线以12月28日15:00收盘 {daily['close']:.2f} 元为参考，原冻结不变。

原新浪五分钟与日线量差超容差，东财、腾讯初查未取得可核替代。今日重新按原日期请求东财：{len(bars)}根，48个规定时点{'均一致' if exact else '未齐'}，OHLC{'与日线一致' if matched else '未核一致'}；五分钟合计{vol}（日线{daily['volume']:,.0f}股）。按原0.1%量差门槛，{'通过' if ok else '未通过'}；{raw.get('error') or '接口无错误'}。

只追加该证据，不改原冻结、原报告或模拟触发，不推断逐笔、真实成交或收益。该历史补证不替代原日完整栏目。
"""
    (DOC/f"{RID}.md").write_text(body,encoding="utf-8")
    bundle=ROOT/"research_backfills/linked-volume-price-20261230-v1.json"
    v=json.loads(bundle.read_text())
    assert not any(r["id"]==RID for r in v["research"])
    links=[SOURCE,POINT,evid]+([raw["url"]] if raw.get("url") else [])
    shared=dict(date=T,task_id="volume_price",run_id=RID,recorded_at=stamp,status=status,summary=summary,
        analysis_completed=ok,eligible_for_integrated_research=False,recommendation_ids=[],sources=links)
    v["research"].append(dict(**shared,id=RID,track="volume_price",market_date=T,title="12月28日三峡新材分钟量对账补证",
        body=body,published_at=stamp,report_type="historical_validation",source_urls=[raw["url"]] if raw.get("url") else []))
    v["task_runs"].append(dict(**shared,id=RID+"-receipt",trigger="manual_backfill",started_at=stamp,completed_at=stamp,report_ids=[RID]))
    bundle.write_text(json.dumps(v,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    print(body)

if __name__=="__main__":
    run()
