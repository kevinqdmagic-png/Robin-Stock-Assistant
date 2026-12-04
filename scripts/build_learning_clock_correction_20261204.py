#!/usr/bin/env python3
"""Append-only clock correction for the 2026-12-04 learning delivery."""
from copy import deepcopy
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "research_backfills/linked-learning-review-20261204-v1.json"
OUT = ROOT / "research_backfills/linked-learning-review-20261204-v2-clock-correction.json"
EVIDENCE = ROOT / "backend/data/learning_review_evidence/2026-12-04-clock-correction-v2.json"
STAMP = "2026-12-05T03:12:00+08:00"

source = json.loads(SOURCE.read_text(encoding="utf-8"))
reports = []
runs = []
for old in source["research"]:
    row = deepcopy(old)
    old_id = old["id"]
    new_id = old_id.replace("-v1", "-v2-clock-corrected")
    row.update({
        "id": new_id, "run_id": new_id,
        "published_at": STAMP, "recorded_at": STAMP,
        "supersedes_report_id": old_id,
        "clock_correction_reason": "v1 published_at was later than the real server clock; append-only correction, no research values changed",
    })
    row["title"] = old["title"] + "｜发布时间纠错版"
    row["body"] = (old["body"].replace("2026-12-05 03:18", "2026-12-05 03:12", 1)
                   + "\n\n### 发布时间纠错说明\n\nv1误写03:18，生产服务器在首次读回时为03:11–03:12并将原回执标记`clock_status=unverified`。本v2按追加不覆盖原则改为已经发生的北京时间03:12；研究样本、价格、结论和风险边界均未改变。\n")
    reports.append(row)
    runs.append({
        "id": new_id + "-receipt", "run_id": new_id,
        "task_id": "learning_review", "date": row["date"],
        "trigger": "clock_correction", "started_at": STAMP,
        "completed_at": STAMP, "recorded_at": STAMP,
        "status": "completed", "analysis_completed": True,
        "eligible_for_integrated_research": row["eligible_for_integrated_research"],
        "summary": row["summary"] + "（v2仅纠正发布时间）",
        "report_ids": [new_id], "recommendation_ids": [],
        "supersedes_receipt_id": old_id + "-receipt",
    })

OUT.write_text(json.dumps({"research": reports, "task_runs": runs}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
EVIDENCE.write_text(json.dumps({
    "schema_version": 1,
    "id": "learning-review-clock-correction-2026-12-04-v2",
    "research_date": "2026-12-04",
    "recorded_at": STAMP,
    "incorrect_timestamp": "2026-12-05T03:18:00+08:00",
    "corrected_timestamp": STAMP,
    "production_clock_observed_before_correction": "2026-12-05T03:11:18+08:00",
    "source_report_ids": [r["id"] for r in source["research"]],
    "corrected_report_ids": [r["id"] for r in reports],
    "research_values_changed": False,
    "history_overwritten": False,
}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
print(json.dumps({"reports": [r["id"] for r in reports], "stamp": STAMP}, ensure_ascii=False))
