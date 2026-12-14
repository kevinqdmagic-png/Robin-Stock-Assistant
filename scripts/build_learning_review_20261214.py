#!/usr/bin/env python3
"""Build the 2026-12-14 learning review and one frozen-sample T+1 recovery.

The audited 2026-12-11 builder remains the calculation path.  This wrapper
advances immutable dates, teaches the inherited loader about the compressed
full-market archive, and replaces pre-deploy delivery text with repository
facts so an older production release cannot erase already published evidence.
"""
from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
template_path = ROOT / "scripts/build_learning_review_20261211.py"
source = template_path.read_text(encoding="utf-8")

# Change only the 12-11 wrapper's destination values.  Its own collision-proof
# placeholders then advance the audited 12-10 collector without changing old
# literals out of order.
replacements = {
    '("__OLD_T__", "2026-12-11")': '("__OLD_T__", "2026-12-14")',
    '("__OLD_D__", "2026-12-14")': '("__OLD_D__", "2026-12-15")',
    '("__OLD_H__", "2026-12-10")': '("__OLD_H__", "2026-12-11")',
    '("__OLD_TC__", "20261211")': '("__OLD_TC__", "20261214")',
    '("__OLD_DC__", "20261214")': '("__OLD_DC__", "20261215")',
    '("__OLD_HC__", "20261210")': '("__OLD_HC__", "20261211")',
    '("__OLD_T_CN__", "12月11日")': '("__OLD_T_CN__", "12月14日")',
    '("__OLD_D_CN__", "12月14日")': '("__OLD_D_CN__", "12月15日")',
    '("__OLD_H_CN__", "12月10日")': '("__OLD_H_CN__", "12月11日")',
    'linked-learning-review-20261211-v1.json': 'linked-learning-review-20261214-v1.json',
    '__generated_learning_20261211__': '__generated_learning_20261214__',
}
for old, new in replacements.items():
    if old not in source:
        raise RuntimeError(f"inherited_token_not_found:{old}")
    source = source.replace(old, new)

ns = {"__file__": str(Path(__file__).resolve()), "__name__": "__generated_learning_20261214__"}
exec(compile(source, str(template_path), "exec"), ns)

bundle = ns["bundle"]
reports = bundle["research"]
main = reports[0]

# The production API was still on an older SHA while this report was built.
# Describe immutable repository state; deployment/readback is verified later.
body = main["body"]
prefix, marker, _ = body.partition("### 同T交付状态")
if not marker:
    raise RuntimeError("delivery_section_not_found")
main["body"] = prefix + """### 同T交付状态（发布前仓库证据）

- `volume_price`：completed；报告`volume-price-20261214-close-v1`，沪深5219/5227、120广池、28深池。
- `low_position`：completed；报告`low-position-20261214-close-v1`，沪深5219/5227、120广池、28深池、67条旧样本、5条新增。
- `dragon_tiger`：partial；报告`dragon-tiger-20261214-close-v1`，67事件、双侧116/116、深交所38/38明细；上交所主板与科创端点均HTTP 503，未冒充完整。
- `market_review`：本轮只新增全市场收盘广度补证，指数、板块、官方涨跌停/炸板/连板与公告仍缺，保持partial且不可作为综合前置。
- `combined_pair`、`limitup_single`：尚缺；最终综合双标未完成，未提前生成或改写历史冻结名单。
- `learning_review`：本报告与关联回执在同一linked bundle追加；只有CI、精确SHA Railway SUCCESS及生产正文/回执读回后才称APP同步。
"""

# Make the current provider degradation visible and numeric.
snapshot = ns["snapshot"]
unavailable = (snapshot.get("status_counts") or {}).get("provider_unavailable", 0)
main["body"] = main["body"].replace(
    "但新快照仍取得23个代码提供方记录；不能据此归因全系统或平台额度。",
    f"新快照记录23个代码提供方，其中{unavailable}条正式样本为provider_unavailable；不能据此归因全系统或平台额度。",
)

# Evidence is append-only and keeps deployment/readback separate from research.
evidence_path = ROOT / "backend/data/learning_review_evidence/2026-12-14.json"
evidence = json.loads(evidence_path.read_text(encoding="utf-8"))
evidence["repository_delivery_before_deploy"] = {
    "volume_price": "completed",
    "low_position": "completed",
    "dragon_tiger": "partial_sse_official_503",
    "market_review": "partial_full_breadth_addendum_only",
    "combined_pair": "missing",
    "limitup_single": "missing",
    "learning_review": "prepared_for_atomic_publish",
}
evidence["production_before_deploy"] = {
    "served_commit": "6ccd75ca6ee08a0cfa4e01e312ffd68923e8b053",
    "delivery_status": "incomplete",
    "note": "Production readback lag is not treated as research failure or completion.",
}
evidence_path.write_text(json.dumps(evidence, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

# Refresh linked bundle and Markdown after the repository-state correction.
for receipt, report in zip(bundle["task_runs"], reports):
    receipt["summary"] = report["summary"]
bundle_path = ROOT / "research_backfills/linked-learning-review-20261214-v1.json"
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
