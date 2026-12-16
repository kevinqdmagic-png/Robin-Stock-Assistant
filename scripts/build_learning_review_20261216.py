#!/usr/bin/env python3
"""Build the 2026-12-16 learning review and one frozen-sample T+1 recovery."""
from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
template_path = ROOT / "scripts/build_learning_review_20261211.py"
source = template_path.read_text(encoding="utf-8")

# Reuse the audited report builder while advancing only frozen dates and IDs.
replacements = {
    '("__OLD_T__", "2026-12-11")': '("__OLD_T__", "2026-12-16")',
    '("__OLD_D__", "2026-12-14")': '("__OLD_D__", "2026-12-17")',
    '("__OLD_H__", "2026-12-10")': '("__OLD_H__", "2026-12-15")',
    '("__OLD_TC__", "20261211")': '("__OLD_TC__", "20261216")',
    '("__OLD_DC__", "20261214")': '("__OLD_DC__", "20261217")',
    '("__OLD_HC__", "20261210")': '("__OLD_HC__", "20261215")',
    '("__OLD_T_CN__", "12月11日")': '("__OLD_T_CN__", "12月16日")',
    '("__OLD_D_CN__", "12月14日")': '("__OLD_D_CN__", "12月17日")',
    '("__OLD_H_CN__", "12月10日")': '("__OLD_H_CN__", "12月15日")',
    'linked-learning-review-20261211-v1.json': 'linked-learning-review-20261216-v1.json',
    '__generated_learning_20261211__': '__generated_learning_20261216__',
}
for old, new in replacements.items():
    if old not in source:
        raise RuntimeError(f"inherited_token_not_found:{old}")
    source = source.replace(old, new)

ns = {"__file__": str(Path(__file__).resolve()), "__name__": "__generated_learning_20261216__"}
exec(compile(source, str(template_path), "exec"), ns)

bundle = ns["bundle"]
reports = bundle["research"]
main = reports[0]
body = main["body"]
prefix, marker, _ = body.partition("### 同T交付状态")
if not marker:
    raise RuntimeError("delivery_section_not_found")
main["body"] = prefix + """### 同T交付状态（发布前仓库证据）

- `market_review`：missing；尚无2026-12-16独立完整正文或回执。本轮只修复并验证了同日新浪5227只冻结范围档案，不能代替市场复盘。
- `volume_price`：missing；尚无同日广池/深池、逐股结构与分时承接完整研究。
- `low_position`：completed；报告`low-position-20261216-close-v1`，沪深5217/5227、120广池、28深池、77条旧样本、5条新增。
- `dragon_tiger`：partial；报告`dragon-tiger-20261216-close-v1`，69事件、双侧112/112、深交所41/41；上交所主板公开原文HTTP 503，科创板已取得。
- `combined_pair`与`limitup_single`：missing。最终综合双标尚未完成，未生成新正式标的或改写历史冻结名单。
- `learning_review`：本报告与关联回执在同一linked bundle追加；只有CI、精确SHA Railway SUCCESS及生产正文/回执读回后才称APP同步。

### 数据档案工程补证

- main中的`backend/data/sina_daily_full/2026-12-16.json`在字节393218处存在非法UTF-8二进制污染，导致标准JSON读取失败；本轮没有绕过校验。
- 使用仓库既有可恢复免费新浪采集器、2个受控worker和每批最多3次顺序重试，按同一冻结5227只沪深范围重建；最终5217只有效、10只缺失/停牌，覆盖99.8087%。重建后日期、OHLCV字段、单位及代码范围通过`validate_snapshot`。
- BaoStock保持单连接三股探针失败`10002007: 网络接收错误`的原证据，不并发重登，也不把单一新浪档案称为双源交叉验证。
"""

snapshot = ns["snapshot"]
unavailable = (snapshot.get("status_counts") or {}).get("provider_unavailable", 0)
main["body"] = main["body"].replace(
    "但新快照仍取得23个代码提供方记录；不能据此归因全系统或平台额度。",
    f"新快照记录23个代码提供方，其中{unavailable}条正式样本为provider_unavailable；不能据此归因全系统或平台额度。",
)

evidence_path = ROOT / "backend/data/learning_review_evidence/2026-12-16.json"
evidence = json.loads(evidence_path.read_text(encoding="utf-8"))
evidence["repository_delivery_before_deploy"] = {
    "market_review": "missing_snapshot_repair_is_not_full_research",
    "volume_price": "missing",
    "low_position": "completed",
    "dragon_tiger": "partial_sse_main_primary_503",
    "combined_pair": "missing",
    "limitup_single": "missing",
    "learning_review": "prepared_for_atomic_publish",
}
evidence["sina_archive_repair"] = {
    "reason": "invalid_utf8_binary_at_byte_393218",
    "collector": "scripts/collect_sina_snapshot_resumable.py",
    "workers": 2,
    "checked": 5227,
    "verified": 5217,
    "errors": 10,
    "coverage_ratio": 0.998087,
    "validation": "passed",
}
evidence["production_before_deploy"] = {
    "served_commit": "8a2d3aa869dcc91799e703e750c6114a63e78ea5",
    "delivery_status": "incomplete",
    "note": "Production readback lag is separate from research completion.",
}
evidence_path.write_text(json.dumps(evidence, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

for receipt, report in zip(bundle["task_runs"], reports):
    receipt["summary"] = report["summary"]
bundle_path = ROOT / "research_backfills/linked-learning-review-20261216-v1.json"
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
