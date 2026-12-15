#!/usr/bin/env python3
"""Bounded exact-code CNInfo title audit for the 2026-12-15 low/dragon observations."""
from datetime import datetime, timezone
from pathlib import Path
import json
import re

from collect_combined_20261028 import get

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "docs/research/low-dragon-20261215-announcement-audit.json"
NAMES = {
    "002364": "中恒电气", "601127": "赛力斯", "603400": "华之杰",
    "002674": "兴业科技", "603637": "镇海股份", "002031": "巨轮智能",
    "003021": "兆威机电", "000559": "万向钱潮", "002467": "二六三",
    "300567": "精测电子",
}
RISK = re.compile("风险|异常波动|减持|解禁|质押|诉讼|仲裁|处罚|立案|停牌|破产|担保|关联交易|亏损|终止")

items = {}
verified = 0
for code, name in NAMES.items():
    query = {
        "pageNum": 1, "pageSize": 50,
        "column": "sse" if code.startswith("6") else "szse",
        "tabName": "fulltext", "stock": "", "searchkey": name,
        "seDate": "2026-11-15~2026-12-15", "isHLtitle": "true",
    }
    response = get("https://www.cninfo.com.cn/new/hisAnnouncement/query", query, post=True, timeout=20)
    if not response.get("ok"):
        items[code] = {"name": name, "ok": False, "error": response.get("error", "unknown"), "flags": []}
        continue
    rows = [row for row in (response.get("payload", {}).get("announcements") or []) if row.get("secCode") == code]
    flags = []
    for row in rows:
        title = re.sub("<[^>]+>", "", row.get("announcementTitle") or "")
        if RISK.search(title):
            flags.append({
                "title": title,
                "url": "https://static.cninfo.com.cn/" + (row.get("adjunctUrl") or ""),
            })
    items[code] = {"name": name, "ok": True, "count": len(rows), "flags": flags[:5]}
    verified += 1

doc = {
    "retrieved_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
    "source": "https://www.cninfo.com.cn/new/hisAnnouncement/query",
    "query_window": "2026-11-15~2026-12-15",
    "scope": "exact-code check for five low-position and five dragon-tiger research observations; announcement titles only, not full-PDF fact extraction",
    "verified": verified,
    "requested": len(NAMES),
    "items": items,
    "limitations": [
        "The query is bounded and does not prove the absence of other risks, unlocks, suspensions or later filings.",
        "Titles are preserved as flags only; no claim from a PDF body is made unless separately extracted and verified.",
    ],
}
OUT.write_text(json.dumps(doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
print(json.dumps({"verified": verified, "requested": len(NAMES), "failed": [c for c, x in items.items() if not x["ok"]]}, ensure_ascii=False))
