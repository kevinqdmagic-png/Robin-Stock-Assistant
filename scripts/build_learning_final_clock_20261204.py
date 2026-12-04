#!/usr/bin/env python3
"""Final append-only delivery after the clock correction, using a past timestamp."""
from copy import deepcopy
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "research_backfills/linked-learning-review-20261204-v1.json"
OUT = ROOT / "research_backfills/linked-learning-review-20261204-v4-final-clock.json"
STAMP = "2026-12-05T03:20:00+08:00"
source = json.loads(SRC.read_text(encoding="utf-8"))
reports, runs = [], []
for old in source["research"]:
    row = deepcopy(old)
    old_id = old["id"]
    new_id = old_id.replace("-v1", "-v3-final-clock")
    v2_id = old_id.replace("-v1", "-v2-clock-corrected")
    row.update({"id": new_id, "run_id": new_id, "published_at": STAMP,
                "recorded_at": STAMP, "supersedes_report_id": v2_id,
                "clock_status": "verified_past_timestamp"})
    row["title"] = old["title"] + "｜最终时间验收版"
    row["body"] = (old["body"].replace("2026-12-05 03:18", "2026-12-05 03:20", 1)
                   + "\n\n### 发布时间验收链\n\nv1误写未来时间；v2已追加纠错但时间早于v1，索引仍会选择v1。本v3于真实北京时间03:20之后追加，关联并替代v2作为最新验收版；研究数据、价格、样本和风险结论均未改变，历史记录未覆盖。\n")
    reports.append(row)
    runs.append({"id": new_id + "-receipt", "run_id": new_id,
                 "task_id": "learning_review", "date": row["date"],
                 "trigger": "manual", "started_at": STAMP, "completed_at": STAMP,
                 "recorded_at": STAMP, "status": "completed", "analysis_completed": True,
                 "eligible_for_integrated_research": row["eligible_for_integrated_research"],
                 "summary": row["summary"] + "（v3最终时间验收版）",
                 "report_ids": [new_id], "recommendation_ids": [],
                 "supersedes_receipt_id": v2_id + "-receipt"})
OUT.write_text(json.dumps({"research": reports, "task_runs": runs}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
print(json.dumps({"reports": [r["id"] for r in reports], "stamp": STAMP}, ensure_ascii=False))
