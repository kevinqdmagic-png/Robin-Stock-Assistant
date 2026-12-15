#!/usr/bin/env python3
"""Build the 2026-12-15 learning review and one frozen-sample T+1 recovery."""
from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
template_path = ROOT / "scripts/build_learning_review_20261211.py"
source = template_path.read_text(encoding="utf-8")

# Change only the audited wrapper's destination values.  Its placeholders then
# advance the original collector without collision between T, D and history.
replacements = {
    '("__OLD_T__", "2026-12-11")': '("__OLD_T__", "2026-12-15")',
    '("__OLD_D__", "2026-12-14")': '("__OLD_D__", "2026-12-16")',
    '("__OLD_H__", "2026-12-10")': '("__OLD_H__", "2026-12-14")',
    '("__OLD_TC__", "20261211")': '("__OLD_TC__", "20261215")',
    '("__OLD_DC__", "20261214")': '("__OLD_DC__", "20261216")',
    '("__OLD_HC__", "20261210")': '("__OLD_HC__", "20261214")',
    '("__OLD_T_CN__", "12月11日")': '("__OLD_T_CN__", "12月15日")',
    '("__OLD_D_CN__", "12月14日")': '("__OLD_D_CN__", "12月16日")',
    '("__OLD_H_CN__", "12月10日")': '("__OLD_H_CN__", "12月14日")',
    'linked-learning-review-20261211-v1.json': 'linked-learning-review-20261215-v1.json',
    '__generated_learning_20261211__': '__generated_learning_20261215__',
}
for old, new in replacements.items():
    if old not in source:
        raise RuntimeError(f"inherited_token_not_found:{old}")
    source = source.replace(old, new)

ns = {"__file__": str(Path(__file__).resolve()), "__name__": "__generated_learning_20261215__"}
exec(compile(source, str(template_path), "exec"), ns)

bundle = ns["bundle"]
reports = bundle["research"]
main = reports[0]
body = main["body"]
prefix, marker, _ = body.partition("### 同T交付状态")
if not marker:
    raise RuntimeError("delivery_section_not_found")
main["body"] = prefix + """### 同T交付状态（发布前仓库证据）

- `market_review`：partial；已有4/4指数、63只局部样本及本轮5220/5227全市场广度补证，但板块主线、官方涨停/炸板/连板和公告仍未形成完整独立复盘。
- `volume_price`：partial；已有63只局部量价核验，尚缺全市场多结构广池/深池及分时承接完整研究，不能冒充完成。
- `low_position`：completed；报告`low-position-20261215-close-v1`，沪深5220/5227、120广池、28深池、72条旧样本、5条新增。
- `dragon_tiger`：completed；报告`dragon-tiger-20261215-close-v1`，80事件、双侧146/146、深交所46/46明细，上交所主板与科创板公开端点均取得。
- `combined_pair`：waiting；`limitup_single`：partial。最终综合双标尚未完成，未改写历史冻结名单或把局部打板代理列为正式标的。
- `learning_review`：本报告与关联回执在同一linked bundle追加；只有CI、精确SHA Railway SUCCESS及生产正文/回执读回后才称APP同步。
"""

snapshot = ns["snapshot"]
unavailable = (snapshot.get("status_counts") or {}).get("provider_unavailable", 0)
main["body"] = main["body"].replace(
    "但新快照仍取得23个代码提供方记录；不能据此归因全系统或平台额度。",
    f"新快照记录23个代码提供方，其中{unavailable}条正式样本为provider_unavailable；不能据此归因全系统或平台额度。",
)

evidence_path = ROOT / "backend/data/learning_review_evidence/2026-12-15.json"
evidence = json.loads(evidence_path.read_text(encoding="utf-8"))
evidence["repository_delivery_before_deploy"] = {
    "market_review": "partial_full_breadth_addendum_only",
    "volume_price": "partial_local_sample_only",
    "low_position": "completed",
    "dragon_tiger": "completed",
    "combined_pair": "waiting",
    "limitup_single": "partial_microstructure_missing",
    "learning_review": "prepared_for_atomic_publish",
}
evidence["production_before_deploy"] = {
    "served_commit": "8ec931651be06317284c54f166866ec83c2206ea",
    "delivery_status": "incomplete",
    "note": "Production readback lag is separate from research completion.",
}
evidence_path.write_text(json.dumps(evidence, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

for receipt, report in zip(bundle["task_runs"], reports):
    receipt["summary"] = report["summary"]
bundle_path = ROOT / "research_backfills/linked-learning-review-20261215-v1.json"
bundle_path.write_text(json.dumps(bundle, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
for report in reports:
    (ROOT / "docs/research" / f"{report['id']}.md").write_text(
        report["body"] + "\n", encoding="utf-8"
    )

print(json.dumps({
    "reports": [row["id"] for row in reports],
    "published_at": ns["stamp"],
    "learning_horizons": ns["horizons"],
    "incremental_t1": ns["incremental_summary"],
    "provider_unavailable": unavailable,
}, ensure_ascii=False, indent=2))
