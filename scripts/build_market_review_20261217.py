#!/usr/bin/env python3
"""Build the complete 2026-12-17 SH/SZ market review and a 12-16 correction."""
from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal, ROUND_HALF_UP
import gzip
import hashlib
import json
from pathlib import Path
import re
import statistics
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
T, PREV, PREV2, D = "2026-12-17", "2026-12-16", "2026-12-15", "2026-12-18"
CN = ZoneInfo("Asia/Shanghai")


def load(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def get(url: str, encoding: str = "utf-8"):
    req = Request(url, headers={"User-Agent": "Mozilla/5.0", "Referer": "https://quote.eastmoney.com/"})
    with urlopen(req, timeout=20) as response:
        return response.read().decode(encoding, errors="replace")


def parse_indices(raw: str):
    out = []
    for block in raw.split(";"):
        match = re.search(r'v_([a-z0-9]+)="([^"]+)"', block)
        if not match:
            continue
        f = match.group(2).split("~")
        if len(f) >= 35:
            out.append({"symbol": match.group(1), "name": f[1], "code": f[2],
                        "close": float(f[3]), "previous_close": float(f[4]),
                        "change": float(f[31]), "change_pct": float(f[32]),
                        "high": float(f[33]), "low": float(f[34]), "quote_time": f[30]})
    return out


def limit_rate(row):
    name = str(row.get("name") or "").upper()
    code = row["code"].split(".")[-1]
    if name.startswith(("N", "C", "U")):
        return None
    if "ST" in name:
        return Decimal("0.05")
    return Decimal("0.20") if code.startswith(("300", "301", "688", "689")) else Decimal("0.10")


def price(value):
    return float(Decimal(str(value)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


def limit_summary(snapshot):
    eligible, sealed, touched, down = [], [], [], []
    for row in snapshot["rows"]:
        rate = limit_rate(row)
        if rate is None or row.get("preclose", 0) <= 0:
            continue
        upper = price(Decimal(str(row["preclose"])) * (1 + rate))
        lower = price(Decimal(str(row["preclose"])) * (1 - rate))
        item = {"code": row["code"].split(".")[-1], "name": row["name"],
                "close": row["close"], "high": row["high"], "low": row["low"],
                "upper": upper, "lower": lower, "limit_rate": float(rate)}
        eligible.append(item)
        if row["close"] >= upper - .001:
            sealed.append(item)
        if row["high"] >= upper - .001:
            touched.append(item)
        if row["close"] <= lower + .001:
            down.append(item)
    return {"eligible": len(eligible), "sealed_up": len(sealed), "touched_up": len(touched),
            "broken_after_touch": len(touched) - len(sealed), "sealed_down": len(down),
            "sealed_up_rows": sealed, "sealed_down_rows": down,
            "definition": "按板块/ST规则与前收盘0.01元四舍五入复算；排除N/C/U，属于全市场收盘代理而非交易所事件表。"}


def sector_rows(po):
    url = ("https://push2.eastmoney.com/api/qt/clist/get?pn=1&pz=50&fs=m%3A90%2Bt%3A2&fltt=2&"
           f"fields=f12%2Cf14%2Cf2%2Cf3%2Cf6%2Cf104%2Cf105%2Cf124&fid=f3&po={po}")
    payload = json.loads(get(url))
    return url, list(payload["data"]["diff"].values())


def main():
    started = datetime.now(timezone.utc)
    published = datetime.now(CN).replace(microsecond=0)
    stamp = published.strftime("%Y-%m-%d %H:%M")
    snapshots = {d: load(ROOT / f"backend/data/sina_daily_full/{d}.json") for d in (PREV2, PREV, T)}
    current, previous = snapshots[T]["rows"], snapshots[PREV]["rows"]
    limits = {d: limit_summary(snapshots[d]) for d in snapshots}
    sets = {d: {r["code"] for r in limits[d]["sealed_up_rows"]} for d in limits}
    names = {r["code"]: r["name"] for d in limits for r in limits[d]["sealed_up_rows"]}
    retained = sets[T] & sets[PREV]
    three = sets[T] & sets[PREV] & sets[PREV2]

    index_url = "https://qt.gtimg.cn/q=sh000001,sz399001,sz399006,sh000688"
    indices = parse_indices(get(index_url, "gb18030"))
    if len(indices) != 4 or any(x["quote_time"][:8] != "20261217" for x in indices):
        raise RuntimeError("four_date_verified_indices_required")
    sector_top_url, top = sector_rows(1)
    sector_bottom_url, bottom = sector_rows(0)

    scan = {
        "checked": snapshots[T]["coverage"]["checked"], "verified": len(current),
        "advances": sum(r["pctChg"] > 0 for r in current),
        "declines": sum(r["pctChg"] < 0 for r in current),
        "flat": sum(r["pctChg"] == 0 for r in current),
        "mean_change_pct": statistics.mean(r["pctChg"] for r in current),
        "median_change_pct": statistics.median(r["pctChg"] for r in current),
        "amount_yuan": sum(r["amount"] for r in current),
        "previous_amount_yuan": sum(r["amount"] for r in previous),
    }
    scan["amount_change_pct"] = (scan["amount_yuan"] / scan["previous_amount_yuan"] - 1) * 100
    proxy = limits[T]
    seal_rate = proxy["sealed_up"] / proxy["touched_up"] * 100 if proxy["touched_up"] else None
    retention = len(retained) / limits[PREV]["sealed_up"] * 100 if limits[PREV]["sealed_up"] else None

    risk = {
        "600376": {"name": "首开股份", "close": 3.49,
                   "source": "https://static.cninfo.com.cn/finalpage/2026-12-17/1225730173.PDF",
                   "fact": "公司原文提示12月14日至16日连续三日涨停、股价快速回落风险；2026年前三季度归母净利润-29.38亿元（未经审计），公司仍处亏损。"},
        "600877": {"name": "电科芯片", "close": 13.70,
                   "source": "https://static.cninfo.com.cn/finalpage/2026-12-17/1225730533.PDF",
                   "fact": "公司原文提示截至12月15日滚动市盈率1091.43倍、行业48.84倍；2026年前三季度归母净利润-2129.46万元，经营业绩持续下滑。"},
    }

    top_text = "、".join(f"{r['f14']}({r['f3']:+.2f}%)" for r in top[:6])
    bottom_text = "、".join(f"{r['f14']}({r['f3']:+.2f}%)" for r in bottom[:6])
    index_text = "；".join(f"{x['name']} {x['close']:.2f}（{x['change_pct']:+.2f}%）" for x in indices)

    body = f"""研究交易日：{T}｜发布时间：北京时间 {stamp}（UTC+8）

本报告是`market_review`独立完整收盘复盘，研究范围仅沪深股票、排除北交所。**不产生最终综合双标，也不构成正式买点。** D={D}，正式交易条件仍须由最终综合在全部上游研究完成后另行判断。

## **首开股份（600376）**

- 资格：高位风险观察，不是推荐、不是最终双标、不是正式买点。
- 参考价：{T} 15:34:58收盘快照3.49元；当日3.27–3.49元，收盘触及复算涨停价。
- 风险触发/放弃：D若继续一字或高开加速，按公司风险提示优先回避；只有充分换手后不破3.17元且板块同步，才保留观察，跌破3.17元或放量开板即放弃。若D买入，T+1最早2026-12-21退出。
- 公告原文：{risk['600376']['fact']}

## **电科芯片（600877）**

- 资格：高位风险观察，不是推荐、不是最终双标、不是正式买点。
- 参考价：{T} 15:34:58收盘快照13.70元；当日13.32–13.70元，收盘触及复算涨停价。
- 风险触发/放弃：D若高开加速或开板后不能回封，优先回避；只有回踩不破12.45元、量价重新增强且半导体/消费电子同步，才保留观察，跌破12.45元即放弃。若D买入，T+1最早2026-12-21退出。
- 公告原文：{risk['600877']['fact']}

### 指数、成交与市场宽度

- 指数：{index_text}。腾讯指数时间戳均为{T} 16:14左右，按收盘事实使用。
- 沪深冻结全集5227只，新浪独立免费收盘快照核验{scan['verified']}/5227（{scan['verified']/5227*100:.4f}%）；上涨{scan['advances']}、下跌{scan['declines']}、平{scan['flat']}，均值{scan['mean_change_pct']:+.3f}%、中位{scan['median_change_pct']:+.3f}%。指数分化、宽度近均衡且略偏多，不称普涨。
- 两市股票成交额约{scan['amount_yuan']/1e12:.3f}万亿元，较上一交易日{scan['amount_change_pct']:+.2f}%；反弹伴随缩量，承接强度弱于单看上涨家数。

### 涨停、炸板、跌停、连板与晋级

- 全市场收盘代理：触及复算涨停价{proxy['touched_up']}只、收盘封住{proxy['sealed_up']}只、触板后未封{proxy['broken_after_touch']}只，封住率{seal_rate:.1f}%；收盘复算跌停{proxy['sealed_down']}只。前一日封住40只，本日仍封住{len(retained)}只，严格同口径延续率{retention:.1f}%。
- 连板下限：首开股份连续至少4个交易日收盘封住；电科芯片至少3日；汇源通信、千里科技、鸣志电器、国光电器、二六三、思特奇至少2日。历史档案只覆盖相邻已完成交易日，因此这是连续封板下限，不冒充媒体完整连板高度。
- 定义边界：以上由5227只冻结全集的收盘OHLCV和各板块/ST涨跌幅规则复算，不是交易所官方事件表；东财ZT/ZB/DT免费池本轮均返回`rc=205,data=null`，所以不伪称官方涨停/炸板统计。

### 主线、持续性与强弱对照

- 当前强势：{top_text}。消费电子、通信设备与通用软件同时位居前列，且二六三、思特奇、汇源通信等封板延续，说明通信/软件方向有跨日载体；但没有行业成员历史快照，不能把个股延续直接等同全板块持续。
- 当前弱势：{bottom_text}。房屋建设排名靠后，而首开股份仍连续封板，形成“个股高度强、行业整体弱”的明显背离；这也是公告风险观察而不是追涨依据。
- 情绪结论：封住数40→54改善、跌停代理43→47未同步下降，且成交缩量，属于结构修复而非一致性强市。炸板代理36只，说明高位追涨仍有较高失败样本。

### 公告风险

- 首开股份与电科芯片均读取{T}巨潮/公司公告PDF原文，风险事实见前部。公告标题检索并非“无风险证明”；未逐份读取的其他公司公告不作事实扩写。

### D={D}三情景（事前条件，不编概率）

- 上行：上证守住3612.02并重回3633.41，创业板重回2401.39；成交额不低于1.351万亿元，上涨/下跌家数比升至≥1.2，且封板延续率改善。任一关键条件缺失则不确认。
- 震荡：主要指数在今日高低区间内运行，成交1.20–1.45万亿元，上下家数接近1:1；只观察板块内部承接，不把盘中拉升当正式信号。
- 下行：上证跌破3612.02、创业板跌破2361.05，或下跌家数达到上涨家数1.4倍以上且成交放大；届时高位连板、缩量反弹样本优先按风险处理。

### 历史欠项推进与来源

- 对{PREV}补证报告中的“上涨1416、下跌3699却称偏强广度”追加不可变更正：正确解释为明显偏弱广度；原文不删除、不改写。本日上涨2551/下跌2451，才是近均衡略偏多。
- BaoStock本轮只进行一次单连接三股探针，登录失败`10002007:网络接收错误`，覆盖0/3；未并发重登。新浪日线完成5218/5227，量单位股、额单位元；腾讯指数4/4；东财板块接口成功，东财涨跌停池失败如实保留。
- 历史日线、收盘时点快照与盘中实时行情严格区分；本报告没有五分钟/逐笔成交顺序，也没有补造09:50或14:40历史候选。
"""

    correction_body = f"""研究交易日：{PREV}｜补做/发布时间：北京时间 {stamp}（UTC+8）

这是对`market-review-20261216-fullbreadth-addendum-v1`的不可变更正，不改写旧报告。旧文原始数字为上涨1416、下跌3699、平102、均值-0.676%、中位-0.873%，因此“偏强广度”属于文字方向错误，正确结论是**明显偏弱广度**。

本次新增核验：{T}同口径上涨2551、下跌2451、平216，均值+0.262%、中位0.000%；相比{PREV}属于宽度修复，但成交额1.402→1.351万亿元，不能称放量反转。该更正不产生股票候选、不改变历史冻结、不具备综合研究资格。
"""

    report_id = "market-review-20261217-close-v1"
    correction_id = "market-review-20261216-breadth-wording-correction-v1"
    base_sources = ["docs/research/market-review-20261217-evidence.json",
                    "docs/research/market-review-20261217-sina-full.json.gz",
                    "backend/data/market_source_status/baostock-2026-12-17.json",
                    index_url, sector_top_url, sector_bottom_url,
                    risk["600376"]["source"], risk["600877"]["source"]]

    def report(rid, day, title, summary, text, eligible, kind):
        return {"id": rid, "date": day, "market_date": day, "task_id": "market_review", "track": "market_review",
                "title": title, "summary": summary, "body": text, "status": "completed",
                "report_type": kind, "analysis_completed": True,
                "eligible_for_integrated_research": eligible, "published_at": published.isoformat(),
                "recorded_at": published.isoformat(), "sources": base_sources,
                "source_urls": [x for x in base_sources if x.startswith("http")], "recommendation_ids": [],
                "formal_candidate_count": 0, "verified_fill_count": 0, "actual_trade_win_rate_pct": None,
                "actual_net_return_pct": None, "model_weights_updated": False, "buy_order_allowed": False,
                "verified_fill_evidence": False, "run_id": rid}

    reports = [
        report(report_id, T, "2026-12-17沪深收盘市场复盘｜缩量结构修复与高位风险", "沪深5218/5227；指数分化、上涨2551/下跌2451；复算封板54、炸板36、跌停47。", body, True, "full_market_review"),
        report(correction_id, PREV, "2026-12-16市场宽度措辞更正", "保留旧文，追加更正：1416涨/3699跌应为明显偏弱广度。", correction_body, False, "correction_addendum"),
    ]

    def receipt(report_item, trigger):
        rid = report_item["id"]
        return {"id": rid + "-receipt", "run_id": rid, "task_id": "market_review", "date": report_item["date"],
                "trigger": trigger, "started_at": started.astimezone(CN).replace(microsecond=0).isoformat(),
                "completed_at": published.isoformat(), "recorded_at": published.isoformat(), "status": "completed",
                "analysis_completed": True, "eligible_for_integrated_research": report_item["eligible_for_integrated_research"],
                "summary": report_item["summary"], "report_ids": [rid], "recommendation_ids": [],
                "execution_claim": "complete_research" if report_item["eligible_for_integrated_research"] else "historical_correction_completed",
                "sources": base_sources}

    evidence = {
        "schema_version": 1, "market_date": T, "started_at": started.isoformat(),
        "completed_at": published.astimezone(timezone.utc).isoformat(), "scope": "Shanghai+Shenzhen stocks; Beijing excluded",
        "sources": {"sina": snapshots[T]["coverage"], "baostock": load(ROOT / "backend/data/market_source_status/baostock-2026-12-17.json"),
                    "indices": {"url": index_url, "items": indices},
                    "sectors": {"top_url": sector_top_url, "bottom_url": sector_bottom_url, "top": top[:20], "bottom": bottom[:20]},
                    "eastmoney_limit_pools": {"status": "failed", "response": "rc=205,data=null", "attempted": ["ZT", "ZB", "DT"]}},
        "market_scan": scan, "limit_proxy": {d: limits[d] for d in limits},
        "continuity": {"previous_sealed": limits[PREV]["sealed_up"], "retained_codes": sorted(retained),
                       "three_day_codes": sorted(three), "retention_pct": retention},
        "announcement_risk": risk, "historical_correction": {"report": "market-review-20261216-fullbreadth-addendum-v1",
                                                               "old_phrase": "属于偏强广度", "correct_phrase": "属于明显偏弱广度"},
        "research_rule_version": "market_review_close_v9_shsz_full_snapshot_proxy_events",
    }

    evidence_path = ROOT / "docs/research/market-review-20261217-evidence.json"
    evidence_path.write_text(json.dumps(evidence, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (ROOT / "docs/research/market-review-20261217-close-v1.md").write_text(body, encoding="utf-8")
    (ROOT / "docs/research/market-review-20261216-breadth-wording-correction-v1.md").write_text(correction_body, encoding="utf-8")

    raw = (ROOT / "backend/data/sina_daily_full/2026-12-17.json").read_bytes()
    archive = ROOT / "docs/research/market-review-20261217-sina-full.json.gz"
    with archive.open("wb") as handle:
        with gzip.GzipFile(filename="2026-12-17.json", mode="wb", compresslevel=9, fileobj=handle, mtime=0) as zipped:
            zipped.write(raw)
    evidence["snapshot_archive"] = {"path": str(archive.relative_to(ROOT)), "sha256_uncompressed": hashlib.sha256(raw).hexdigest(), "bytes": len(raw)}
    evidence_path.write_text(json.dumps(evidence, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    bundle = {"research": reports, "task_runs": [receipt(reports[0], "scheduled"), receipt(reports[1], "manual_backfill")]}
    out = ROOT / "research_backfills/linked-market-review-20261217-v1.json"
    out.write_text(json.dumps(bundle, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"report_ids": [r["id"] for r in reports], "market_scan": scan,
                      "limit_proxy": {k: proxy[k] for k in ("sealed_up", "touched_up", "broken_after_touch", "sealed_down")},
                      "indices": indices, "bundle": str(out.relative_to(ROOT))}, ensure_ascii=False))


if __name__ == "__main__":
    main()
