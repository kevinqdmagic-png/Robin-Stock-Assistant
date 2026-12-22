#!/usr/bin/env python3
"""Build the full 2026-12-22 SH/SZ market review and prior-scenario validation."""
from __future__ import annotations

from datetime import datetime, timezone
import gzip
import hashlib
import json
from pathlib import Path
import statistics
from zoneinfo import ZoneInfo

import build_market_review_20261221 as base

ROOT = Path(__file__).resolve().parents[1]
T, PREV, PREV2, D, EXIT = "2026-12-22", "2026-12-21", "2026-12-18", "2026-12-23", "2026-12-24"
CN = ZoneInfo("Asia/Shanghai")


def load(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def qsymbol(code: str) -> str:
    return ("sh" if code.startswith("6") else "sz") + code


def main():
    started = datetime.now(timezone.utc)
    published = datetime.now(timezone.utc).astimezone(CN).replace(microsecond=0)
    stamp = published.strftime("%Y-%m-%d %H:%M")
    snapshots = {d: load(ROOT / f"backend/data/sina_daily_full/{d}.json") for d in (PREV2, PREV, T)}
    rows = snapshots[T]["rows"]
    previous = snapshots[PREV]["rows"]
    limits = {d: base.limit_summary(snapshots[d]) for d in snapshots}

    scan = {
        "checked": snapshots[T]["coverage"]["checked"], "verified": len(rows),
        "advances": sum(x["pctChg"] > 0 for x in rows), "declines": sum(x["pctChg"] < 0 for x in rows),
        "flat": sum(x["pctChg"] == 0 for x in rows),
        "mean_change_pct": statistics.mean(x["pctChg"] for x in rows),
        "median_change_pct": statistics.median(x["pctChg"] for x in rows),
        "amount_yuan": sum(x["amount"] for x in rows), "previous_amount_yuan": sum(x["amount"] for x in previous),
    }
    scan["amount_change_pct"] = (scan["amount_yuan"] / scan["previous_amount_yuan"] - 1) * 100
    scan["advance_decline_ratio"] = scan["advances"] / max(scan["declines"], 1)

    # Freeze two relative research observations from the full same-day scan.
    pool = []
    for x in rows:
        name = str(x.get("name") or "")
        code = x["code"].split(".")[-1]
        # 002086 has a material historical restructuring/risk background that
        # was not re-verified from current primary filings in this run.
        if code in {"002086"} or "ST" in name.upper() or name.startswith(("N", "C", "U")) or x["amount"] < 300_000_000:
            continue
        if not (1.0 <= x["pctChg"] <= 9.5) or x["high"] <= x["low"]:
            continue
        clv = (x["close"] - x["low"]) / (x["high"] - x["low"])
        if clv < .72:
            continue
        amplitude = (x["high"] - x["low"]) / x["preclose"] * 100
        score = x["pctChg"] + min(x["amount"] / 1e9, 5) + clv - max(amplitude - 10, 0)
        pool.append({**x, "code6": code, "clv": clv, "amplitude_pct": amplitude, "score": score})
    observations = sorted(pool, key=lambda x: (x["score"], x["amount"]), reverse=True)[:2]

    quote_symbols = ["sh000001", "sz399001", "sz399006", "sh000688"] + [qsymbol(x["code6"]) for x in observations]
    quote_url = "https://qt.gtimg.cn/q=" + ",".join(quote_symbols)
    quotes = base.parse_quotes(base.get(quote_url, "gb18030"))
    if any(v["quote_time"][:8] != "20261222" for v in quotes.values()):
        raise RuntimeError("tencent_quote_date_mismatch")
    top_url, top = base.sector_rows(1)
    bottom_url, bottom = base.sector_rows(0)
    checks = {}
    for x in observations:
        q = quotes.get(qsymbol(x["code6"]))
        checks[x["code6"]] = {"sina_close": x["close"], "tencent": q,
                               "ohlc_exact_match": bool(q and all(abs(x[k] - q[k]) < .001 for k in ("open", "high", "low", "close")))}

    current_set = {x["code"] for x in limits[T]["sealed_nonst_rows"]}
    prev_set = {x["code"] for x in limits[PREV]["sealed_nonst_rows"]}
    prev2_set = {x["code"] for x in limits[PREV2]["sealed_nonst_rows"]}
    retained = sorted(current_set & prev_set)
    three_day = sorted(current_set & prev_set & prev2_set)
    names = {x["code"]: x["name"] for d in limits for x in limits[d]["sealed_nonst_rows"]}

    index_text = "；".join(f"{quotes[s]['name']} {quotes[s]['close']:.2f}（{quotes[s]['change_pct']:+.2f}%）" for s in ("sh000001", "sz399001", "sz399006", "sh000688"))
    top_text = "、".join(f"{x['f14']}({x['f3']:+.2f}%)" for x in top[:6])
    bottom_text = "、".join(f"{x['f14']}({x['f3']:+.2f}%)" for x in bottom[:6])
    chain_text = "、".join(f"{names.get(c, c)}({c})" for c in three_day) or "无三日同口径连续封板样本"

    def block(x):
        return f"""## **{x['name']}（{x['code6']}）**

- 资格：市场复盘栏目待综合观察；不是最终双标、不是正式买点。
- 参考价：{T} 15:00未复权收盘{x['close']:.2f}元（开{x['open']:.2f}、高{x['high']:.2f}、低{x['low']:.2f}）；涨跌{x['pctChg']:+.2f}%、CLV {x['clv']:.3f}、成交额{x['amount']/1e8:.2f}亿元。腾讯独立OHLC交叉核对：{'一致' if checks[x['code6']]['ohlc_exact_match'] else '未完整一致/缺失'}。
- D日触发：先回踩守住{x['low']:.2f}元，随后放量站稳{x['high']:.2f}元且所属板块同步；高开超过3%不追。放弃：跌破{x['low']:.2f}元不能回收、放量滞涨或板块转弱。
- 风险与退出：单日强收盘不证明资金身份或持续性，公告正文未逐份核验；若{D}真实买入，A股T+1最早{EXIT}卖出，跌停、停牌或排队可能无法成交。
"""

    sh = quotes["sh000001"]
    if sh["close"] > 3641.24 and scan["amount_yuan"] >= 1.35e12:
        scenario = "上行情景满足指数与成交两项；仍需D检验板块扩散"
    elif 3613.73 <= sh["close"] <= 3641.24 and 1.25e12 <= scan["amount_yuan"] <= 1.40e12:
        scenario = "震荡情景触发"
    elif sh["close"] < 3613.73 or (scan["advance_decline_ratio"] < 1 and scan["amount_change_pct"] > 0):
        scenario = "下行情景触发"
    else:
        scenario = "三项预注册情景均未完整触发，保留混合状态"

    prior_codes = {x["code"].split(".")[-1]: x for x in rows}
    prior_validation = []
    for code, name, anchor, keep, abandon in (("002045", "国光电器", 14.81, 14.81, 13.96), ("000586", "汇源通信", 12.61, 13.26, 12.39)):
        x = prior_codes.get(code)
        if not x:
            prior_validation.append({"code": code, "name": name, "missing": True})
        else:
            prior_validation.append({"code": code, "name": name, "anchor": anchor, "open": x["open"], "high": x["high"], "low": x["low"], "close": x["close"],
                                     "close_change_pct": (x["close"] / anchor - 1) * 100,
                                     "kept_close": x["close"] >= keep, "abandon_touched_daily": x["low"] < abandon,
                                     "path_order_unverified": True, "actual_fill_verified": False})

    report_id = "market-review-20261222-close-v1"
    validation_id = "market-review-20261221-scenario-validation-20261222-v1"
    body = f"""研究交易日：{T}｜发布时间：北京时间 {stamp}（UTC+8）

本报告是`market_review`独立完整收盘复盘，仅沪深、排除北交所。正式买点0只，因为D日竞价、承接及最终综合尚未发生；这不表示市场确定没有机会。观察日D={D}。

{''.join(block(x) for x in observations)}
最终综合尚未完成，上列只能称市场复盘栏目观察。

### 指数、成交与全市场宽度

- 指数：{index_text}；腾讯时间戳均为{T}收盘后。
- 冻结沪深全集5227只，新浪免费收盘日线核验{scan['verified']}/5227（{scan['verified']/5227:.2%}），缺{5227-scan['verified']}只保留；上涨{scan['advances']}、下跌{scan['declines']}、平{scan['flat']}，涨跌比{scan['advance_decline_ratio']:.2f}，均值{scan['mean_change_pct']:+.3f}%、中位{scan['median_change_pct']:+.3f}%。
- 同口径成交额{scan['amount_yuan']/1e12:.4f}万亿元，较{PREV}{scan['amount_change_pct']:+.2f}%。覆盖不是100%，所以这些是已核验分母，不把{5227-scan['verified']}只缺失补成涨跌家数。

### 涨停、炸板、跌停、连板与晋级

- 按板块/ST涨跌幅规则和前收0.01元四舍五入复算：非ST触及涨停价{limits[T]['touched_nonst']}只、收盘封住{limits[T]['sealed_nonst']}只、触板未封{limits[T]['broken_nonst']}只、收盘跌停{limits[T]['down_nonst']}只；含ST为封住{limits[T]['sealed_all']}、跌停{limits[T]['down_all']}。
- 相邻日同口径封板延续{len(retained)}只；三日连续封住下限：{chain_text}。这是冻结日线代理，不是交易所官方事件表或逐分钟封板顺序。
- 本轮没有取得完整官方涨停/炸板事件表、首封时间和封单，因此“晋级率、最高连板”不伪造；局部榜单不替代全市场。

### 主线、持续性与强弱对照

- 强势行业：{top_text}；弱势行业：{bottom_text}。东财行业接口仅用于行业层级横比，不把单日行业涨幅写成持续主线确认。
- 情绪按上涨/下跌、成交变化及涨跌停代理共同判断；若宽度与指数背离，优先降级为结构行情，而不是只按上涨家数调权。

### 公告风险与次日情景

- 本轮未逐份读取观察股公告PDF，因此不扩写公司重大事实；标题或题材标签不能消除减持、诉讼、业绩和监管风险。
- 上行：上证站稳当日高点、成交不低于本日且至少两个容量行业扩散；震荡：指数守住当日低点、成交不显著萎缩；下行：跌破当日低点且下跌家数超过上涨家数，放量时风险更高。
- D日高开超过3%不追；平开只等回踩缩量与再放量；弱开若跌破T日低点不接；跌停、停牌或排队可能无法成交。

### 来源、单位与缺口

- 新浪日线：日期={T}，未复权OHLC，量单位股、额单位元；{scan['verified']}/5227。腾讯交叉：4指数+2观察股，日期核验；东财行业上下各50条。
- BaoStock：本环境无SDK，未发起并发登录；这与研究源失败、生产失败分别记录。缺{5227-scan['verified']}只、官方事件表、逐笔/竞价、完整公告正文和原时点成交。
- 无订单、成交、费用、滑点或可退出证据；成交胜率、净收益均为N/A。不自动交易、融资、调权或更改任务启停。
"""

    validation_body = f"""研究交易日：{PREV}｜补做/发布时间：北京时间 {stamp}（UTC+8）

本次把12月21日预注册情景与两只冻结观察推进到{T}，不改写原报告。

- 市场情景：{scenario}。上证收{sh['close']:.2f}，沪深已核成交额{scan['amount_yuan']/1e12:.4f}万亿元，上涨/下跌{scan['advances']}/{scan['declines']}。
- 国光电器、汇源通信的{T}未复权OHLC与相对锚点变化已完整写入证据包；日线不能确认触发/放弃的先后，更不能证明成交。
- 价格观察只报告收盘变化；真实成交胜率、成本后净收益和退出质量保持N/A。负变化、触及放弃线和缺失样本都保留。
"""

    baostock_status = {"provider": "baostock", "trade_date": T, "ok": False, "status": "blocked",
                       "reason": "ModuleNotFoundError: baostock SDK unavailable in this executor; no concurrent login attempted",
                       "attempts": 0, "independent_fallback": "sina_close_snapshot"}
    status_path = ROOT / f"backend/data/market_source_status/baostock-{T}.json"
    status_path.write_text(json.dumps(baostock_status, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    evidence = {
        "schema_version": "2026-12-22.v1", "market_date": T, "generated_at": published.isoformat(),
        "scope": "Shanghai+Shenzhen; Beijing excluded", "market_scan": scan, "limit_proxy": limits,
        "observations": observations, "quote_crosschecks": checks,
        "continuity": {"retained_codes": retained, "three_day_codes": three_day},
        "historical_validation": {"source_report_id": "market-review-20261221-close-v1", "scenario": scenario, "stocks": prior_validation},
        "sources": {"sina": snapshots[T]["coverage"], "baostock": baostock_status, "tencent_url": quote_url,
                    "eastmoney": {"top_url": top_url, "bottom_url": bottom_url, "top": top, "bottom": bottom}},
        "limitations": [f"{5227-scan['verified']} frozen codes have no validated same-day close", "limit statistics are close-price proxies, not official event rows",
                        "no tick/order/auction evidence", "announcement PDFs not individually read"],
        "rule_version": "market_review_close_v11_shsz_verified_denominator",
    }
    evidence_path = ROOT / "docs/research/market-review-20261222-evidence.json"
    evidence_path.write_text(json.dumps(evidence, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (ROOT / f"docs/research/{report_id}.md").write_text(body, encoding="utf-8")
    (ROOT / f"docs/research/{validation_id}.md").write_text(validation_body, encoding="utf-8")

    snapshot = load(ROOT / f"backend/data/sina_daily_full/{T}.json")
    archive_fields = ["code", "preclose", "open", "high", "low", "close", "volume", "amount", "pctChg"]
    compact = {"provider": snapshot["provider"], "trade_date": T, "exchange_scope": snapshot["exchange_scope"],
               "coverage": snapshot["coverage"], "fields": archive_fields,
               "rows": [[x.get(k) for k in archive_fields] for x in snapshot["rows"]], "errors": snapshot["errors"],
               "note": "all validated SH/SZ rows; names omitted only to keep connector-safe immutable evidence"}
    raw = json.dumps(compact, ensure_ascii=False, separators=(",", ":")).encode()
    archive = ROOT / "docs/research/market-review-20261222-sina-full-compact.json.gz"
    with archive.open("wb") as out:
        with gzip.GzipFile(filename=f"{T}.json", mode="wb", compresslevel=9, fileobj=out, mtime=0) as gz:
            gz.write(raw)
    evidence["snapshot_archive"] = {"path": str(archive.relative_to(ROOT)), "sha256_uncompressed": hashlib.sha256(raw).hexdigest(), "bytes": len(raw)}
    evidence_path.write_text(json.dumps(evidence, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    sources = [str(evidence_path.relative_to(ROOT)), str(archive.relative_to(ROOT)), str(status_path.relative_to(ROOT)), quote_url, top_url, bottom_url]
    def report(rid, date, title, summary, text, eligible, typ):
        return {"id": rid, "date": date, "market_date": date, "task_id": "market_review", "track": "market_review",
                "title": title, "summary": summary, "body": text, "status": "completed", "report_type": typ,
                "analysis_completed": True, "eligible_for_integrated_research": eligible, "published_at": published.isoformat(),
                "recorded_at": published.isoformat(), "sources": sources, "source_urls": [x for x in sources if x.startswith("http")],
                "recommendation_ids": [], "formal_candidate_count": 0, "verified_fill_count": 0,
                "actual_trade_win_rate_pct": None, "actual_net_return_pct": None, "buy_order_allowed": False,
                "model_weights_updated": False, "run_id": rid}
    reports = [
        report(report_id, T, "2026-12-22沪深收盘市场复盘｜全市场宽度、情绪与板块强弱",
               f"沪深{scan['verified']}/5227；上涨{scan['advances']}/下跌{scan['declines']}；非ST复算封板{limits[T]['sealed_nonst']}、炸板{limits[T]['broken_nonst']}、跌停{limits[T]['down_nonst']}。", body, True, "full_daily_research"),
        report(validation_id, PREV, "2026-12-21情景与观察截至12月22日验证", scenario + "；仅价格观察。", validation_body, False, "historical_validation"),
    ]
    runs = []
    for i, item in enumerate(reports):
        runs.append({"id": item["id"] + "-receipt", "run_id": item["id"], "task_id": "market_review", "date": item["date"],
                     "trigger": "scheduled" if i == 0 else "manual_backfill", "started_at": started.astimezone(CN).replace(microsecond=0).isoformat(),
                     "completed_at": published.isoformat(), "recorded_at": published.isoformat(), "status": "completed", "analysis_completed": True,
                     "eligible_for_integrated_research": item["eligible_for_integrated_research"], "summary": item["summary"],
                     "report_ids": [item["id"]], "recommendation_ids": [], "sources": sources})
    bundle = ROOT / "research_backfills/linked-market-review-20261222-v1.json"
    bundle.write_text(json.dumps({"research": reports, "task_runs": runs}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"report_ids": [x["id"] for x in reports], "observations": [(x["code6"], x["name"]) for x in observations],
                      "scan": scan, "limits": {k: limits[T][k] for k in ("sealed_nonst", "touched_nonst", "broken_nonst", "down_nonst")},
                      "scenario": scenario, "published_at": published.isoformat()}, ensure_ascii=False))


if __name__ == "__main__":
    main()
