#!/usr/bin/env python3
"""Bounded exact-code CNInfo title audit for the 2026-12-16 low/dragon observations."""
from datetime import datetime, timezone
from pathlib import Path
import json
import re

from collect_combined_20261028 import get

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "docs/research/low-dragon-20261216-announcement-audit.json"
NAMES = {
    "603399": "永杉锂业", "603196": "璞源材料", "300913": "兆龙互连",
    "600877": "电科芯片", "600375": "汉马科技", "002472": "双环传动",
    "600103": "青山纸业", "002979": "雷赛智能", "003021": "兆威机电",
    "300508": "维宏股份",
}
RISK = re.compile("风险|异常波动|减持|解禁|质押|诉讼|仲裁|处罚|立案|停牌|破产|担保|关联交易|亏损|终止")

items = {}
verified = 0
for code, name in NAMES.items():
    query = {
        "pageNum": 1, "pageSize": 50,
        "column": "sse" if code.startswith("6") else "szse",
        "tabName": "fulltext", "stock": "", "searchkey": name,
        "seDate": "2026-11-16~2026-12-16", "isHLtitle": "true",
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
            flags.append({"title": title, "url": "https://static.cninfo.com.cn/" + (row.get("adjunctUrl") or "")})
    items[code] = {"name": name, "ok": True, "count": len(rows), "flags": flags[:5]}
    verified += 1

doc = {
    "retrieved_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
    "source": "https://www.cninfo.com.cn/new/hisAnnouncement/query",
    "query_window": "2026-11-16~2026-12-16",
    "scope": "exact-code check for five low-position and five dragon-tiger research observations; announcement titles only, not full-PDF fact extraction",
    "verified": verified, "requested": len(NAMES), "items": items,
    "limitations": [
        "The bounded query does not prove the absence of other risks, unlocks, suspensions or later filings.",
        "Titles are flags only; no PDF-body claim is made unless separately extracted and verified.",
    ],
}
OUT.write_text(json.dumps(doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
print(json.dumps({"verified": verified, "requested": len(NAMES), "failed": [c for c, x in items.items() if not x["ok"]]}, ensure_ascii=False))
