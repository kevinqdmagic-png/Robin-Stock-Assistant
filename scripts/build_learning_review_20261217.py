#!/usr/bin/env python3
"""Build the 2026-12-17 learning review and one frozen-sample T+1 recovery."""
from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
template_path = ROOT / "scripts/build_learning_review_20261211.py"
source = template_path.read_text(encoding="utf-8")

replacements = {
    '("__OLD_T__", "2026-12-11")': '("__OLD_T__", "2026-12-17")',
    '("__OLD_D__", "2026-12-14")': '("__OLD_D__", "2026-12-18")',
    '("__OLD_H__", "2026-12-10")': '("__OLD_H__", "2026-12-16")',
    '("__OLD_TC__", "20261211")': '("__OLD_TC__", "20261217")',
    '("__OLD_DC__", "20261214")': '("__OLD_DC__", "20261218")',
    '("__OLD_HC__", "20261210")': '("__OLD_HC__", "20261216")',
    '("__OLD_T_CN__", "12月11日")': '("__OLD_T_CN__", "12月17日")',
    '("__OLD_D_CN__", "12月14日")': '("__OLD_D_CN__", "12月18日")',
    '("__OLD_H_CN__", "12月10日")': '("__OLD_H_CN__", "12月16日")',
    'linked-learning-review-20261211-v1.json': 'linked-learning-review-20261217-v1.json',
    '__generated_learning_20261211__': '__generated_learning_20261217__',
}
for old, new in replacements.items():
    if old not in source:
        raise RuntimeError(f"inherited_token_not_found:{old}")
    source = source.replace(old, new)

ns = {"__file__": str(Path(__file__).resolve()), "__name__": "__generated_learning_20261217__"}
exec(compile(source, str(template_path), "exec"), ns)

bundle = ns["bundle"]
reports = bundle["research"]
main = reports[0]
main["body"] = main["body"].replace(
    "- BaoStock单连接登录一次，返回`10002007 网络接收错误`，未并发重登。\n"
    "- 独立新浪未复权沪深收盘档案核验5218/5227，缺9，覆盖99.8278%；OHLC单位元、成交量股、成交额元。",
    "- BaoStock单连接主档核验5218/5227，缺9，覆盖99.8278%；日期为2026-12-17，OHLC未复权、成交量单位股、成交额单位元。\n"
    "- 独立新浪同日备份同为5218/5227；共同5218只的O/H/L/C/成交量逐项完全一致，成交额最大绝对差0.5元，完成双源交叉。",
)

prefix, marker, _ = main["body"].partition("### 同T交付状态")
if not marker:
    raise RuntimeError("delivery_section_not_found")
main["body"] = prefix + """### 同T交付状态（发布前仓库证据）

- `market_review`：completed；报告`market-review-20261217-full-daily-v1`，全市场复盘与回执已归档。
- `volume_price`：partial；只有局部调度样本，尚缺同日广域多结构广池/深池及分时承接完整研究。
- `low_position`：partial；只有局部调度样本，尚无同日独立30日全量跟踪完整正文与完成回执。
- `dragon_tiger`：missing；没有同日独立报告或回执。
- `combined_pair`：waiting；`limitup_single`：partial。最终综合双标尚未完成，未把预选或局部证据标成正式资格。
- `learning_review`：本报告与关联回执在同一linked bundle追加；只有CI、精确SHA Railway SUCCESS及生产正文/回执读回后才称APP同步。
"""

snapshot = ns["snapshot"]
unavailable = (snapshot.get("status_counts") or {}).get("provider_unavailable", 0)
main["body"] = main["body"].replace(
    "但新快照仍取得23个代码提供方记录；不能据此归因全系统或平台额度。",
    f"新快照记录23个代码提供方，其中{unavailable}条正式样本为provider_unavailable；不能据此归因全系统或平台额度。",
)

evidence_path = ROOT / "backend/data/learning_review_evidence/2026-12-17.json"
evidence = json.loads(evidence_path.read_text(encoding="utf-8"))
evidence["daily_source_crosscheck"] = {
    "baostock": {"checked": 5227, "verified": 5218, "errors": 9, "coverage_ratio": 0.998278},
    "sina": {"checked": 5227, "verified": 5218, "errors": 9, "coverage_ratio": 0.998278},
    "common_codes": 5218,
    "ohlcv_mismatch_count": 0,
    "amount_max_abs_diff_yuan": 0.5,
    "scope": "Shanghai+Shenzhen; Beijing excluded",
}
evidence["repository_delivery_before_deploy"] = {
    "market_review": "completed",
    "volume_price": "partial_local_sample_only",
    "low_position": "partial_local_sample_only",
    "dragon_tiger": "missing",
    "combined_pair": "waiting",
    "limitup_single": "partial_microstructure_missing",
    "learning_review": "prepared_for_atomic_publish",
}
evidence["production_before_deploy"] = {
    "served_commit": "78535ec12ce52b632ec2ba93272800ab0bf5baa2",
    "delivery_status": "incomplete",
    "note": "Production readback lag is separate from research completion.",
}
evidence_path.write_text(json.dumps(evidence, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

for receipt, report in zip(bundle["task_runs"], reports):
    receipt["summary"] = report["summary"]
bundle_path = ROOT / "research_backfills/linked-learning-review-20261217-v1.json"
bundle_path.write_text(json.dumps(bundle, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
for report in reports:
    (ROOT / "docs/research" / f"{report['id']}.md").write_text(report["body"] + "\n", encoding="utf-8")

print(json.dumps({
    "reports": [row["id"] for row in reports],
    "published_at": ns["stamp"],
    "learning_horizons": ns["horizons"],
    "incremental_t1": ns["incremental_summary"],
    "provider_unavailable": unavailable,
}, ensure_ascii=False, indent=2))
