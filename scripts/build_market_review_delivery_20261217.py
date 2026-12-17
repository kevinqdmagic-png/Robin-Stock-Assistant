#!/usr/bin/env python3
"""Append a contract-recognized full_daily_research version without rewriting history."""
from copy import deepcopy
from datetime import datetime
import json
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
source = json.loads((ROOT / "research_backfills/linked-market-review-20261217-v1.json").read_text(encoding="utf-8"))
report = deepcopy(source["research"][0])
now = datetime.now(ZoneInfo("Asia/Shanghai")).replace(microsecond=0)
stamp = now.strftime("%Y-%m-%d %H:%M")
old_id = report["id"]
new_id = "market-review-20261217-full-daily-v1"
lines = report["body"].splitlines()
lines[0] = f"研究交易日：2026-12-17｜发布时间：北京时间 {stamp}（UTC+8）"
lines.extend([
    "", "### 交付分类追加说明",
    "", f"- 原完整正文`{old_id}`已生产读回；其`report_type=full_market_review`不在当前每日成果矩阵白名单。",
    "- 本记录保持相同研究事实与证据，仅按现行契约归类为`full_daily_research`；旧记录不删除、不改写。",
])
report.update({
    "id": new_id,
    "run_id": new_id,
    "title": "2026-12-17沪深收盘市场完整日报｜缩量结构修复与高位风险",
    "body": "\n".join(lines) + "\n",
    "report_type": "full_daily_research",
    "published_at": now.isoformat(),
    "recorded_at": now.isoformat(),
    "sources": [*report["sources"],
                "https://robin-stock-api-production.up.railway.app/api/research/market-review-20261217-close-v1"],
    "source_urls": [*report["source_urls"],
                    "https://robin-stock-api-production.up.railway.app/api/research/market-review-20261217-close-v1"],
})
receipt = {
    "id": new_id + "-receipt", "run_id": new_id, "task_id": "market_review", "date": "2026-12-17",
    "trigger": "manual", "started_at": now.isoformat(), "completed_at": now.isoformat(),
    "recorded_at": now.isoformat(), "status": "completed", "analysis_completed": True,
    "eligible_for_integrated_research": True, "summary": report["summary"], "report_ids": [new_id],
    "recommendation_ids": [], "execution_claim": "complete_research_contract_classification_repair",
    "sources": report["sources"],
}
bundle = {"research": [report], "task_runs": [receipt]}
path = ROOT / "research_backfills/linked-market-review-20261217-delivery-v1.json"
path.write_text(json.dumps(bundle, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
(ROOT / "docs/research/market-review-20261217-full-daily-v1.md").write_text(report["body"], encoding="utf-8")
print(json.dumps({"report_id": new_id, "receipt_id": receipt["id"], "published_at": now.isoformat()}))
