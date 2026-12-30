"""Append an independently checked historical supplement; never replace the old report."""
import json
from pathlib import Path
import re
from statistics import median
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

T = "2026-12-15"
RID = "market-review-20261215-dual-source-reconcile-20261230-v1"
NEWS = "https://www.cnfin.com/yw-lb/detail/20261215/4509236_1.html"
PATHS = [f"backend/data/{p}/{T}.json" for p in ("baostock", "sina_daily_full")]


def run():
    stamp = datetime.now(timezone.utc).astimezone(ZoneInfo("Asia/Shanghai")).isoformat(timespec="seconds")
    docs = [json.loads(Path(p).read_text()) for p in PATHS]
    maps = []
    metrics = []
    for d in docs:
        assert d["trade_date"] == T
        by = {x["code"]: x for x in d["rows"]}
        assert len(by) == len(d["rows"]) == d["coverage"]["verified"]
        moves = []
        invalid = []
        for c, x in by.items():
            assert re.fullmatch(r"(?:sh\.6\d{5}|sz\.(?:00|30)\d{4})", c)
            assert x["date"] == T and x["volume_unit"] == "shares" and x["adjustment"] == "none"
            assert 0 < x["low"] <= min(x["open"], x["close"]) <= max(x["open"], x["close"]) <= x["high"]
            if x["volume"] <= 0 or x["amount"] <= 0 or float(x["preclose"]) <= 0:
                invalid.append(c)
                continue
            moves.append((x["close"]/float(x["preclose"])-1)*100)
        by = {c:x for c,x in by.items() if c not in set(invalid)}
        maps.append(by)
        metrics.append(dict(provider=d["provider"], **d["coverage"], comparable=len(by), excluded_invalid=invalid, up=sum(x>0 for x in moves),
                            down=sum(x<0 for x in moves), flat=sum(x==0 for x in moves),
                            median_pct=median(moves), amount_yuan=sum(x["amount"] for x in by.values())))
    a,b=maps
    common=sorted(a.keys()&b.keys())
    m={k:sum(abs(float(a[c][k])-float(b[c][k]))<=.001 for c in common)
       for k in ("open","high","low","close","volume","preclose")}
    diff=[c for c in common if abs(a[c]["close"]-b[c]["close"])>.001]
    evidence=f"docs/research/{RID}-evidence.json"
    Path(evidence).write_text(json.dumps(dict(date=T,metrics=metrics,intersection=len(common),matching=m,differing_close=diff,
        index_closes=[3627.56,10771.87,2329.16],news=NEWS),ensure_ascii=False,indent=2)+"\n")
    body=f"""研究交易日：{T}｜发布时间：北京时间 {stamp[:16].replace('T',' ')}（UTC+8）

跨日补证，不更换原冻结或原报告。鲍斯托克与新浪各自独立复算，均仅沪深；昨收口径，不用开收盘方向替代。

"""
    for x in metrics:
        body+=f"- {x['provider']}：原档{x['verified']}/{x['checked']}，可比{x['comparable']}（零量、零额或无效昨收排除{len(x['excluded_invalid'])}），上涨/下跌/平盘 {x['up']}/{x['down']}/{x['flat']}，中位 {x['median_pct']:+.2f}%，成交{x['amount_yuan']/1e8:.2f}亿元。\n"
    body+=f"""
两源交集 {len(common)} 只，其中收盘一致 {m['close']} 只，成交量一致 {m['volume']} 只。两源均为跌多、涨跌幅中位数低于零；原补证“偏强广度”措辞不成立，原文保留。

[新华财经当日收评]({NEWS})核验沪指3627.56（−0.14%）、深指10771.87（+0.21%）、创业板2329.16（+0.28%）；人形机器人与固态电池局部活跃，并不改变宽度偏弱。媒体沪深京成交不替代本报告沪深股票加总。

此为补证而非原日完整复盘。官方逐笔/事件池、全行业宽度与原时点条件仍缺，不补造推荐。
"""
    Path(f"docs/research/{RID}.md").write_text(body,encoding="utf-8")
    bundle=Path("research_backfills/linked-market-review-20261230-v1.json")
    rows=json.loads(bundle.read_text())
    summary="12月15日沪深双源复算与指数补证，纠正原宽度措辞，完整复盘仍欠。"
    shared=dict(task_id="market_review",date=T,recorded_at=stamp,status="partial",analysis_completed=False,
                eligible_for_integrated_research=False,summary=summary,run_id=RID,sources=[*PATHS,NEWS,evidence],
                recommendation_ids=[])
    rows["research"].append(dict(**shared,id=RID,market_date=T,track="market_review",title="12月15日市场宽度与指数补证",
        body=body,published_at=stamp,report_type="historical_validation",source_urls=[NEWS]))
    rows["task_runs"].append(dict(**shared,id=RID+"-receipt",trigger="manual_backfill",started_at=stamp,
        completed_at=stamp,report_ids=[RID]))
    bundle.write_text(json.dumps(rows,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    print(body)


if __name__ == "__main__":
    run()
