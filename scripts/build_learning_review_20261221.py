#!/usr/bin/env python3
"""Build the 2026-12-21 learning review from the audited 2026-12-18 path."""
from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
template_path = ROOT / "scripts/build_learning_review_20261218.py"
source = template_path.read_text(encoding="utf-8")

replacements = {
    '("__OLD_T__", "2026-12-18")': '("__OLD_T__", "2026-12-21")',
    '("__OLD_D__", "2026-12-21")': '("__OLD_D__", "2026-12-22")',
    '("__OLD_H__", "2026-12-17")': '("__OLD_H__", "2026-12-18")',
    '("__OLD_TC__", "20261218")': '("__OLD_TC__", "20261221")',
    '("__OLD_DC__", "20261221")': '("__OLD_DC__", "20261222")',
    '("__OLD_HC__", "20261217")': '("__OLD_HC__", "20261218")',
    '("__OLD_T_CN__", "12月18日")': '("__OLD_T_CN__", "12月21日")',
    '("__OLD_D_CN__", "12月21日")': '("__OLD_D_CN__", "12月22日")',
    '("__OLD_H_CN__", "12月17日")': '("__OLD_H_CN__", "12月18日")',
    'linked-learning-review-20261218-v1.json': 'linked-learning-review-20261221-v1.json',
    '__generated_learning_20261218__': '__generated_learning_20261221__',
}
for old, new in replacements.items():
    if old not in source:
        raise RuntimeError(f"inherited_token_not_found:{old}")
    source = source.replace(old, new)

ns = {"__file__": str(Path(__file__).resolve()), "__name__": "__generated_learning_20261221__"}
exec(compile(source, str(template_path), "exec"), ns)

bundle = ns["bundle"]
reports = bundle["research"]
main = reports[0]
snapshot = ns["snapshot"]
evidence_path = ROOT / "backend/data/learning_review_evidence/2026-12-21.json"
evidence = json.loads(evidence_path.read_text(encoding="utf-8"))

daily = evidence["market_daily"]
coverage = daily["coverage"]
main["body"] = main["body"].replace(
    "- BaoStock单连接主档核验5218/5227，缺9，覆盖99.8278%；日期为2026-12-18，OHLC未复权、成交量单位股、成交额单位元。\n"
    "- 独立新浪同日备份同为5218/5227；共同5218只的O/H/L/C/成交量逐项完全一致，成交额最大绝对差0.5元，完成双源交叉。",
    f"- BaoStock主档文件本日缺失，未伪称主源完成；单连接学习历史请求保留真实超时。\n"
    f"- 独立新浪未复权沪深收盘档案核验{coverage['verified']}/{coverage['checked']}，缺{coverage['errors']}，"
    f"覆盖{coverage['coverage_ratio']*100:.4f}%；日期为2026-12-21，OHLC单位元、成交量股、成交额元。",
)

# Add one pre-registered, common-date comparison.  This explicitly avoids
# treating unmatched stock cohorts as a causal backtest.
selected = evidence["production_intraday"]
comparison = []
for slot in ("early_pair", "late_pair"):
    groups = selected[slot]["selected_dual_objective_groups"]
    for horizon in (1, 2):
        rows = {
            row["version"]: row
            for row in groups
            if row.get("horizon") == horizon
        }
        v2 = rows.get("intraday_low_chase_shadow_v2")
        old = rows.get("intraday_momentum_quote_control_v1")
        if v2 and old:
            comparison.append({
                "slot": slot,
                "horizon": horizon,
                "v2": {
                    "sample_count": v2["sample_count"],
                    "distinct_anchor_dates": v2["distinct_anchor_dates"],
                    "positive_price_rate_pct": v2["positive_price_rate_pct"],
                    "mean_price_change_pct": v2["mean_price_change_pct"],
                    "median_price_change_pct": v2["median_price_change_pct"],
                    "payoff_ratio": v2.get("payoff_ratio"),
                    "worst_close_change_pct": v2.get("worst_close_change_pct"),
                    "worst_path_mae_pct": v2.get("worst_path_mae_pct"),
                },
                "momentum_control": {
                    "sample_count": old["sample_count"],
                    "distinct_anchor_dates": old["distinct_anchor_dates"],
                    "positive_price_rate_pct": old["positive_price_rate_pct"],
                    "mean_price_change_pct": old["mean_price_change_pct"],
                    "median_price_change_pct": old["median_price_change_pct"],
                    "payoff_ratio": old.get("payoff_ratio"),
                    "worst_close_change_pct": old.get("worst_close_change_pct"),
                    "worst_path_mae_pct": old.get("worst_path_mae_pct"),
                },
                "common_date_match_verified": False,
                "reason": "production aggregate does not expose a verified common-date matched denominator",
            })
evidence["v2_vs_momentum_pre_registered_comparison"] = {
    "status": "descriptive_only_unmatched_cohorts",
    "rows": comparison,
    "causal_advantage_verified": False,
    "failure_attribution": (
        "Both versions clear the raw sample floor at T+1, but a common-date, comparable-signal "
        "denominator and path MAE remain unavailable; aggregate rank differences cannot support promotion."
    ),
    "next_test": (
        "Freeze common anchor dates and regime labels, retain all negatives, then compare positive rate, "
        "mean, median, payoff and MAE on the same denominator."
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
    "served_commit": "bc84a15e673f34c82cee3f6d75349b6e25c650ff",
    "delivery_status": "incomplete_1_of_6",
    "note": "Production lag and missing research are recorded separately.",
}
evidence["provider_attempts"]["baostock_current_run"] = {
    "attempted_at": "2026-12-22T03:05:28+08:00",
    "single_login_only": True,
    "ok": False,
    "error_code": "10002007",
    "error_message": "网络接收错误。",
    "fallback": "sina_close_snapshot",
}
evidence_path.write_text(json.dumps(evidence, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

insert = """
### 本轮新增检验：防追高V2对旧动量的可比性门禁

生产累计聚合显示两个版本的T+1样本量均已超过36条，但不同版本的证券集合、共同交易日分母与市况匹配明细未形成可复核同锚点表，路径MAE样本仍为0。因此本轮拒绝把聚合排名解释为因果优势：09:50防追高V2的正变化比例较高且尾部较浅，但均值仍为负；14:40旧动量均值较高，却与其中位数方向冲突。该冲突是有证据的失败归因，而不是调参依据。

下一轮预注册：仅保留共同锚点日、相同市况标签和可比信号，分别核对正变化比例、均值、中位、盈亏比、可证实MAE和最差尾部；若中位与MAE不能同时改善，则否定V2晋级假设。

"""
marker = "### 归因与预注册检验"
if marker not in main["body"]:
    raise RuntimeError("analysis_marker_not_found")
main["body"] = main["body"].replace(marker, insert + marker, 1)

prefix, marker, _ = main["body"].partition("### 同T交付状态")
if not marker:
    raise RuntimeError("delivery_section_not_found")
main["body"] = prefix + """### 同T交付状态（发布前仓库与生产证据）

- `market_review`：completed；同日完整报告与回执已归档并在生产旧SHA可读。
- `volume_price`、`low_position`、`limitup_single`：已追加120只研究池等局部报告，但均为partial，不能替代全市场完整研究。
- `dragon_tiger`：missing；`combined_pair`：waiting，仅依赖审核，不是最终综合双标。
- `learning_review`：本报告、证据、2026-12-18冻结样本T+1补证及关联回执在同一linked bundle追加。
- 正式四项前置尚不完整，最终综合双标不得生成；只有CI、精确SHA Railway SUCCESS及生产正文/回执读回后才称APP同步。
"""

for receipt, report in zip(bundle["task_runs"], reports):
    receipt["summary"] = report["summary"]
bundle_path = ROOT / "research_backfills/linked-learning-review-20261221-v1.json"
bundle_path.write_text(json.dumps(bundle, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
for report in reports:
    (ROOT / "docs/research" / f"{report['id']}.md").write_text(report["body"] + "\n", encoding="utf-8")

print(json.dumps({
    "reports": [row["id"] for row in reports],
    "published_at": reports[0]["published_at"],
    "learning_horizons": evidence["extended_learning_horizons"],
    "incremental_t1": evidence["historical_intraday_t1_recovery"]["summary"],
    "comparison_rows": comparison,
    "provider_unavailable": (snapshot.get("status_counts") or {}).get("provider_unavailable", 0),
}, ensure_ascii=False, indent=2))
