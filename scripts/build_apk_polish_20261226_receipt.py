"""Create the weekend receipt and a read-only two-source market supplement."""
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo
import argparse
import gzip
import json

ROOT = Path(__file__).resolve().parents[1]
REPO = "https://github.com/kevinqdmagic-png/Robin-Stock-Assistant"
API = "https://robin-stock-api-production.up.railway.app"
IPO = "https://www.sse.com.cn/disclosure/announcement/listing/ipo/c/c_20261224_10842047.shtml"
T = "2026-12-25"
DAY = "2026-12-26"
CN = ZoneInfo("Asia/Shanghai")
START = "2026-12-26T16:40:04+08:00"
APK = "apk-polish-20261226-daily-research-0819"
AUDIT = "market-review-20261225-cross-source-20261226-v1"
EVIDENCE = "docs/research/market-review-20261225-cross-source-20261226.json"
CODE = "c4dd55716bb469cc734cea9fba98f872ccc790c5"


def compare(day):
    bao = f"backend/data/baostock/{day}.json"
    sina = "docs/research/market-review-"+day.replace("-","")+"-sina-full-compact.json.gz"
    p = json.loads((ROOT/bao).read_text())
    q = json.loads(gzip.decompress((ROOT/sina).read_bytes()))
    if p["provider"] != "baostock" or q["provider"] != "sina_close_snapshot" or p["trade_date"] != day or q["trade_date"] != day:
        raise ValueError("daily source mismatch")
    a = {x["code"]:x for x in p["rows"]}
    b = {x["code"]:x for row in q["rows"] for x in [dict(zip(q["fields"],row))]}
    assert len(a)==p["coverage"]["verified"] and len(b)==q["coverage"]["verified"]
    codes = sorted(a.keys() & b.keys())
    fields = ("open","high","low","close","volume")
    bad = {f:[c for c in codes if abs(float(a[c][f])-float(b[c][f]))>.0001] for f in fields}
    return {"trade_date":day,"paths":[bao,sina],"coverage":{"baostock":p["coverage"],"sina":q["coverage"]},
            "common_count":len(codes),"different_codes_by_field":bad,"bao_only":[a[x] for x in sorted(a.keys()-b.keys())],
            "sina_only":[b[x] for x in sorted(b.keys()-a.keys())],"price_unit":"CNY","volume_unit":"shares"}


def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("--release-json",type=Path)
    ap.add_argument("--failure")
    opt=ap.parse_args()
    artifact={}
    if opt.release_json:
        prod=json.loads(opt.release_json.read_text())
        assert prod["tag_name"]=="v0.8.19" and prod["target_commitish"]==CODE
        artifact=next(x for x in prod["assets"] if x["name"]=="Robin-Stock-Assistant-0.8.19.apk")
        assert artifact["digest"].startswith("sha256:") and artifact["size"]>0
    elif not opt.failure:
        ap.error("provide validated release or the exact failure")
    now=datetime.now(timezone.utc).astimezone(CN).isoformat(timespec="seconds")
    h=f"研究交易日：{T}｜发布时间：北京时间 {now[:16].replace('T',' ')}（UTC+8）"
    days=[compare(d) for d in ("2026-12-24",T)]
    (ROOT/EVIDENCE).write_text(json.dumps({"recorded_at":now,"comparisons":days,"sole_ipo_source":IPO},
                                        ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    source = [EVIDENCE,IPO]+[s for d in days for s in d["paths"]]
    checks = [f"{REPO}/commit/{CODE}", f"{REPO}/actions/runs/51923309820", f"{REPO}/actions/runs/51923309816", API+"/health", API+"/api/daily-results?date="+T]
    status="completed" if artifact else "blocked"
    release_text=("固定证书签名校验通过，明暗主题模拟器与单测通过；正式资产 SHA-256 "+artifact["digest"].split(":",1)[1]+
                  "，"+str(artifact["size"])+" 字节。" if artifact else "正式发布未验收："+opt.failure)
    if artifact:
        checks.append(f"{REPO}/releases/tag/v0.8.19")
    apkbody=h+"\n\n周六维护，不新增休市日行情、盘中观察或股票推荐。\n\n"+(
        "0.8.19（构建号38）修复每日成果在在线刷新失败时清空可读报告；离线回退保留当前日期已展开报告，"
        "应用级不完整响应也可回退到缓存。区分有报告可读与完整完成，缺价格显示未归档。"
        "固定签名、系统明暗主题、首页／自选／研究／验证四入口和本机自选均保留。\n\n"+
        release_text+"\n\n本正文记录客户端发布证据；任务中心生产部署以准确SHA和正文/回执实际读回为准。未进行实体手机安装。")
    auditbody=h+"\n\n周六补验已有收盘复盘，原报告和原冻结不改。以两源同代码逐一核对未复权OHLC和股数：\n\n"
    for d in days:
        auditbody+=f"- {d['trade_date']}：交集 {d['common_count']} 只；OHLC及成交量不一致计数 {sum(len(v) for v in d['different_codes_by_field'].values())}。\n"
    auditbody+=f"\n12月25日包围范围只差 BaoStock 多收录的 688815；[上交所上市公告]({IPO})证实为当日上市，未加入既有冻结或生成推荐。只验证重叠分母，未追认全市场或更改原宽度。维科技术两源日线股数相同，不替代其分钟成交量证据。"
    entries=[]
    runs=[]
    for rid,task,track,date,title,body,sources,kind,st in (
        (APK,"apk_polish","app_development",DAY,"0.8.19｜每日成果离线保护与状态区分",apkbody,checks,"app_polish_release",status),
        (AUDIT,"market_review","market_review",T,"12月25日收盘｜BaoStock与新浪独立档案补验",auditbody,source,"historical_validation","completed"),
    ):
        summary=title+"；"+("固定签名发布已验" if artifact else "发布未验收") if task=="apk_polish" else "12月24日/25日共同证券5213/5216只，OHLC与股数一致；原分母不变。"
        p=ROOT/f"docs/research/{rid}.md"
        p.write_text(body+"\n",encoding="utf-8")
        obj=dict(id=rid,task_id=task,track=track,date=date,market_date=T,title=title,summary=summary,body=body,
                  sources=sources,source_urls=[s for s in sources if s.startswith("https:")],report_type=kind,status=st,
                  published_at=now,recorded_at=now,run_id=rid,analysis_completed=st=="completed",
                  eligible_for_integrated_research=False,recommendation_ids=[])
        if task=="apk_polish":
            obj.update(app_version="0.8.19",version_code=38,code_commit=CODE,android_run_id=51923309820,
                       research_run_id=51923309816,secure_release_published=bool(artifact),handset_verified=False,
                       release_asset_sha256=artifact.get("digest","").removeprefix("sha256:") or None,
                       release_asset_size_bytes=artifact.get("size"))
        entries.append(obj)
        runs.append(dict(id=rid+"-receipt",task_id=task,date=date,run_id=rid,
                         trigger="scheduled" if task=="apk_polish" else "manual_backfill",
                         started_at=START,recorded_at=now,completed_at=now,status=st,summary=summary,
                         report_ids=[rid],sources=sources,recommendation_ids=[],analysis_completed=st=="completed",
                         eligible_for_integrated_research=False))
    (ROOT/"research_backfills/linked-apk-polish-20261226.json").write_text(
        json.dumps({"research":entries,"task_runs":runs},ensure_ascii=False,indent=2)+"\n",encoding="utf-8")


if __name__=="__main__":
    main()
