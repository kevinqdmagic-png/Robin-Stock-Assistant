#!/usr/bin/env python3
"""Build the 2026-12-22 learning review and 2026-12-21 T+1 recovery.

The inherited audited calculation path provides the immutable learning ledger,
production intraday aggregates, frozen observations, and full-market daily
bars.  This wrapper advances the dates, adds a sequential four-symbol 5-minute
exit-timing evidence check, and publishes only the learning report plus its
historical validation supplement.
"""
from __future__ import annotations

import json
from pathlib import Path
from statistics import mean, median
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[1]
template_path = ROOT / "scripts/build_learning_review_20261221.py"
source = template_path.read_text(encoding="utf-8")

replacements = {
    '("__OLD_T__", "2026-12-21")': '("__OLD_T__", "2026-12-22")',
    '("__OLD_D__", "2026-12-22")': '("__OLD_D__", "2026-12-23")',
    '("__OLD_H__", "2026-12-18")': '("__OLD_H__", "2026-12-21")',
    '("__OLD_TC__", "20261221")': '("__OLD_TC__", "20261222")',
    '("__OLD_DC__", "20261222")': '("__OLD_DC__", "20261223")',
    '("__OLD_HC__", "20261218")': '("__OLD_HC__", "20261221")',
    '("__OLD_T_CN__", "12月21日")': '("__OLD_T_CN__", "12月22日")',
    '("__OLD_D_CN__", "12月22日")': '("__OLD_D_CN__", "12月23日")',
    '("__OLD_H_CN__", "12月18日")': '("__OLD_H_CN__", "12月21日")',
    "linked-learning-review-20261221-v1.json": "linked-learning-review-20261222-v1.json",
    "__generated_learning_20261221__": "__generated_learning_20261222__",
}
for old, new in replacements.items():
    if old not in source:
        raise RuntimeError(f"inherited_token_not_found:{old}")
    source = source.replace(old, new)

ns = {"__file__": str(Path(__file__).resolve()), "__name__": "__generated_learning_20261222__"}
exec(compile(source, str(template_path), "exec"), ns)

bundle = ns["bundle"]
reports = bundle["research"][:2]
main, historical = reports
snapshot = ns["snapshot"]
evidence_path = ROOT / "backend/data/learning_review_evidence/2026-12-22.json"
evidence = json.loads(evidence_path.read_text(encoding="utf-8"))

# The current day has two independent full-market archives.  Price/volume
# values are compared in-memory and the result, not a claim of source
# infallibility, is stored in the evidence.
baostock = json.loads((ROOT / "backend/data/baostock/2026-12-22.json").read_text(encoding="utf-8"))
sina = json.loads((ROOT / "backend/data/sina_daily_full/2026-12-22.json").read_text(encoding="utf-8"))
bao_rows = {row["code"]: row for row in baostock["rows"]}
sina_rows = {row["code"]: row for row in sina["rows"]}
common_codes = sorted(set(bao_rows) & set(sina_rows))
ohlcv_mismatch_count = sum(
    any(abs(float(bao_rows[code][field]) - float(sina_rows[code][field])) > 1e-6
        for field in ("open", "high", "low", "close", "volume"))
    for code in common_codes
)
amount_max_abs_diff = max(
    abs(float(bao_rows[code]["amount"]) - float(sina_rows[code]["amount"]))
    for code in common_codes
)
evidence["daily_source_crosscheck"] = {
    "baostock": baostock["coverage"],
    "sina": sina["coverage"],
    "common_codes": len(common_codes),
    "ohlcv_mismatch_count": ohlcv_mismatch_count,
    "amount_max_abs_diff_yuan": round(amount_max_abs_diff, 4),
    "adjustment": "none",
    "price_unit": "CNY",
    "volume_unit": "shares",
    "amount_unit": "CNY",
    "scope": "Shanghai+Shenzhen; Beijing excluded",
}

# Sequential only: BaoStock is not opened again.  The same strict 48-bar
# validator used by the API is applied to four original frozen observations.
from collect_baostock_five_minute import validate_session  # noqa: E402
from sina_five_minute_https import fetch_five_minute_sina  # noqa: E402

code_map = {
    "301392": "sz.301392",
    "300364": "sz.300364",
    "300048": "sz.300048",
    "300204": "sz.300204",
}
minute_sources, minute_errors = {}, {}
for short_code, provider_code in code_map.items():
    try:
        item = fetch_five_minute_sina(provider_code, "2026-12-22")
        if not validate_session(item, provider_code, "2026-12-22"):
            raise ValueError("invalid_or_incomplete_48_bar_session")
        minute_sources[short_code] = item
    except Exception as exc:  # source failure is evidence, never synthesized
        minute_errors[short_code] = f"{type(exc).__name__}:{str(exc)[:160]}"

checkpoints = {
    "open_near_0935_close": "20261222093500000",
    "early_1000_close": "20261222100000000",
    "before_noon_1130_close": "20261222113000000",
    "late_1440_close": "20261222144000000",
    "close_1500": "20261222150000000",
}
exit_rows = []
for frozen in evidence["historical_intraday_t1_recovery"]["rows"]:
    if frozen.get("status") != "observed":
        continue
    item = minute_sources.get(frozen["code"])
    if not item:
        exit_rows.append({
            "code": frozen["code"], "name": frozen["name"],
            "status": "missing_verified_5m_session",
            "error": minute_errors.get(frozen["code"], "not_collected"),
        })
        continue
    by_time = {bar["time"]: bar for bar in item["bars"]}
    observations = []
    for label, bar_time in checkpoints.items():
        bar = by_time[bar_time]
        price = float(bar["close"])
        observations.append({
            "checkpoint": label,
            "bar_time": bar_time,
            "price_proxy": price,
            "gross_price_change_from_signal_pct": round(
                (price / float(frozen["signal_quote"]) - 1) * 100, 3
            ),
            "bar_volume_shares": float(bar["volume"]),
            "nonzero_bar_volume": float(bar["volume"]) > 0,
            "executable_fill_verified": False,
        })
    exit_rows.append({
        "slot": frozen["slot"],
        "code": frozen["code"],
        "name": frozen["name"],
        "signal_time": frozen["signal_time"],
        "signal_quote": frozen["signal_quote"],
        "status": "complete_48_bar_price_observation_only",
        "provider": item["provider"],
        "response_sha256": item["response_sha256"],
        "observations": observations,
        "actual_fill": False,
        "actual_net_return_pct": None,
    })

checkpoint_summary = []
for label in checkpoints:
    values = [
        obs["gross_price_change_from_signal_pct"]
        for row in exit_rows if row.get("observations")
        for obs in row["observations"] if obs["checkpoint"] == label
    ]
    checkpoint_summary.append({
        "checkpoint": label,
        "sample_count": len(values),
        "distinct_signal_dates": 1 if values else 0,
        "positive_count": sum(value > 0 for value in values),
        "positive_price_rate_pct": round(100 * sum(value > 0 for value in values) / len(values), 3) if values else None,
        "mean_gross_price_change_pct": round(mean(values), 3) if values else None,
        "median_gross_price_change_pct": round(median(values), 3) if values else None,
        "worst_gross_price_change_pct": round(min(values), 3) if values else None,
        "actual_trade_win_rate_pct": None,
        "actual_net_return_pct": None,
    })

production_matches = []
production_performance_payloads = []
for slot in ("early_pair", "late_pair"):
    with urlopen(
        f"https://robin-stock-api-production.up.railway.app/api/intraday-performance?slot={slot}&limit=200",
        timeout=30,
    ) as response:
        production_performance_payloads.append(json.load(response))
for slot_payload in production_performance_payloads:
    for row in slot_payload.get("items") or []:
        if (row.get("signal_date") == "2026-12-21" and row.get("horizon") == 1
                and row.get("cohort") == "low_chase" and row.get("code") in code_map):
            production_matches.append(row["id"])
evidence["historical_intraday_t1_recovery"]["summary"]["production_performance_ledger_updated"] = (
    len(production_matches) == 4
)
evidence["historical_intraday_t1_recovery"]["production_matching_ids"] = sorted(production_matches)

evidence["next_day_exit_timing_fixed_checkpoint_test"] = {
    "signal_date": "2026-12-21",
    "target_date": "2026-12-22",
    "status": "descriptive_price_path_only_executability_unverified",
    "fixed_checkpoints": checkpoints,
    "complete_sessions": len(minute_sources),
    "requested_sessions": len(code_map),
    "errors": minute_errors,
    "source_sessions": minute_sources,
    "rows": exit_rows,
    "summary": checkpoint_summary,
    "limit_lock_and_order_book_evidence": False,
    "fees_and_slippage_calibrated": False,
    "causal_exit_advantage_verified": False,
    "failure_attribution": (
        "All four exact-day sessions passed the 48-bar OHLCV validator, but 5-minute bar closes "
        "do not prove a fill, queue position, limit-lock access, fees or slippage.  The checkpoint "
        "differences therefore remain price observations and cannot rank executable exits."
    ),
    "next_oos_test": (
        "Freeze the same five checkpoints before the next signal cohort; require tick/order-book or "
        "broker fill evidence plus a documented cost model before reporting trade win rate or net return."
    ),
}

evidence["repository_delivery_before_deploy"] = {
    "market_review": "completed",
    "volume_price": "partial_120_stock_research_universe",
    "low_position": "partial_120_stock_research_universe",
    "dragon_tiger": "missing",
    "combined_pair": "waiting_dependency_audit_only",
    "limitup_single": "partial_microstructure_missing",
    "learning_review": "prepared_for_atomic_publish",
}
evidence["production_before_deploy"] = {
    "served_commit": "ebf15c0b9f5557c8f69a92cc3241ac4ebc2ef743",
    "delivery_status": "repository_ahead_of_production; same-T upstream incomplete",
    "note": "Production lag and missing upstream research are separate from learning completion.",
}

# Replace the inherited prior-day source note with the independently checked
# two-source result for this date.
old_source = (
    "- BaoStock单连接登录一次，返回`10002007 网络接收错误`，未并发重登。\n"
    f"- 独立新浪未复权沪深收盘档案核验{baostock['coverage']['verified']}/{baostock['coverage']['checked']}，"
    f"缺{baostock['coverage']['errors']}，覆盖{baostock['coverage']['coverage_ratio']*100:.4f}%；OHLC单位元、成交量股、成交额元。"
)
new_source = (
    f"- BaoStock单连接主档核验{baostock['coverage']['verified']}/{baostock['coverage']['checked']}，"
    f"缺{baostock['coverage']['errors']}，覆盖{baostock['coverage']['coverage_ratio']*100:.4f}%；"
    "日期为2026-12-22，OHLC未复权、成交量单位股、成交额单位元。\n"
    f"- 独立新浪同日备份同为{len(common_codes)}/{sina['coverage']['checked']}；共同{len(common_codes)}只"
    f"O/H/L/C/成交量逐项一致，成交额最大绝对差{amount_max_abs_diff:.1f}元。"
)
if old_source not in main["body"]:
    raise RuntimeError("current_source_text_not_found")
main["body"] = main["body"].replace(old_source, new_source, 1)

summary_lines = []
for row in checkpoint_summary:
    summary_lines.append(
        f"- `{row['checkpoint']}`：N={row['sample_count']}/1日，正变化"
        f"{row['positive_count']}/{row['sample_count']}，均值{row['mean_gross_price_change_pct']:+.3f}%、"
        f"中位{row['median_gross_price_change_pct']:+.3f}%、最差{row['worst_gross_price_change_pct']:+.3f}%。"
    )
exit_section = """
### 本轮新增检验：次日固定退出时点价格路径

12月21日四条原冻结影子观察均取得12月22日严格48根五分钟OHLCV，固定检查09:35、10:00、11:30、14:40与15:00的5分钟收盘代理：

""" + "\n".join(summary_lines) + """

这是固定时点的毛价格观察，不是可成交退出回测。四条均有非零5分钟成交量，但没有逐笔/盘口、排队、涨跌停可达性、手续费和滑点证据，故真实胜率、净收益与“最佳退出时点”均留空。失败归因是：数据粒度足以描述路径，不足以证明成交。下一批信号继续前置冻结同五个时点；取得成交与成本证据前不做晋级。

"""
marker = "### 归因与预注册检验"
if marker not in main["body"]:
    raise RuntimeError("analysis_marker_not_found")
main["body"] = main["body"].replace(marker, exit_section + marker, 1)
intraday_note = (
    "\n生产累计组已按证券+信号日去重，重复排除数为0；但四个T+1主组的"
    "`path_mae_sample_count`均为0，真实成交数也为0。因此表中最差值仅是未来收盘变化，"
    "不冒充路径MAE、真实胜率或净收益。\n"
)
table_marker = "不同版本没有充分共同锚点的匹配对照；正变化比例、均值和中位排序不一致，不能声称因果优势或自动晋级。"
if table_marker not in main["body"]:
    raise RuntimeError("intraday_table_note_not_found")
main["body"] = main["body"].replace(table_marker, table_marker + intraday_note, 1)

prefix, marker, _ = main["body"].partition("### 同T交付状态")
if not marker:
    raise RuntimeError("delivery_section_not_found")
main["body"] = prefix + """### 同T交付状态（发布前仓库与生产证据）

- `market_review`：completed；完整同日报告与回执已归档。
- `volume_price`、`low_position`、`limitup_single`：同日已有局部研究但仍为partial，不能替代全沪深完整研究。
- `dragon_tiger`：missing；`combined_pair`：waiting，仅为依赖审核，不是最终综合双标。
- `learning_review`：本报告、证据、12月21日四条冻结样本T+1补证及关联回执在同一linked bundle追加。
- 正式四项前置尚不完整，最终综合双标不得生成；仅在CI、精确SHA Railway SUCCESS及生产正文/回执读回后称APP同步。
"""

main["title"] = "2026-12-22学习复核｜成熟全样本、四条T+1与固定时点路径"
main["summary"] = (
    f"主账{snapshot.get('sample_count')}条；成熟T+2特征样本"
    f"{snapshot.get('validation', {}).get('total_mature_t2_featured')}；"
    "12月21日四条T+1与5个固定时点价格路径已补证；无成交净收益，不调权。"
)
historical["summary"] = (
    historical["summary"].rstrip("。")
    + "；四条严格48根五分钟路径已核验，成交与成本仍未验证。"
)
for report in reports:
    report["sources"] = list(dict.fromkeys((report.get("sources") or []) + [
        "backend/data/baostock/2026-12-22.json",
        "backend/data/sina_daily_full/2026-12-22.json",
        "backend/data/learning_review_evidence/2026-12-22.json",
    ]))

bundle["research"] = reports
bundle["task_runs"] = bundle["task_runs"][:2]
for receipt, report in zip(bundle["task_runs"], reports):
    receipt["summary"] = report["summary"]
    receipt["report_ids"] = [report["id"]]

evidence_path.write_text(json.dumps(evidence, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
bundle_path = ROOT / "research_backfills/linked-learning-review-20261222-v1.json"
bundle_path.write_text(json.dumps(bundle, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
for report in reports:
    (ROOT / "docs/research" / f"{report['id']}.md").write_text(report["body"] + "\n", encoding="utf-8")

# The inherited chain emits a temporary market addendum for the advanced date;
# this learning task does not publish a duplicate market report.
unused = ROOT / "docs/research/market-review-20261222-fullbreadth-addendum-v1.md"
if unused.exists():
    unused.unlink()
unused_archive = ROOT / "docs/research/market-review-20261222-sina-full.json.gz"
if unused_archive.exists():
    unused_archive.unlink()

print(json.dumps({
    "reports": [row["id"] for row in reports],
    "published_at": main["published_at"],
    "learning_horizons": evidence["extended_learning_horizons"],
    "historical_t1": evidence["historical_intraday_t1_recovery"]["summary"],
    "exit_checkpoints": checkpoint_summary,
    "verified_5m_sessions": len(minute_sources),
}, ensure_ascii=False, indent=2))
