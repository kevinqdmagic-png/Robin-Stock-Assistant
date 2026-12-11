#!/usr/bin/env python3
import gzip, json, requests, time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
T = "2026-12-11"
URL = "https://datacenter-web.eastmoney.com/api/data/v1/get"
HEADERS = {"User-Agent": "Mozilla/5.0", "Referer": "https://data.eastmoney.com/"}

def get(params):
    last = None
    for attempt in range(2):
        try:
            response = requests.get(URL, params=params, headers=HEADERS, timeout=20)
            response.raise_for_status()
            payload = response.json()
            if not payload.get("success"):
                raise ValueError(str(payload)[:300])
            return {"url": response.url, "rows": payload.get("result", {}).get("data", []) or []}
        except Exception as exc:
            last = exc
            if attempt == 0:
                time.sleep(1)
    raise last

main = get({"reportName": "RPT_DAILYBILLBOARD_DETAILS", "columns": "ALL", "filter": f"(TRADE_DATE='{T}')", "pageSize": 500, "pageNumber": 1, "source": "WEB", "client": "WEB"})
seats, errors = {}, []
codes = sorted({str(row.get("SECURITY_CODE")) for row in main["rows"] if str(row.get("SECURITY_CODE", "")).startswith(("0", "3", "6"))})

def fetch(code, side):
    return code, side, get({"reportName": "RPT_BILLBOARD_DAILYDETAILS" + side, "columns": "ALL", "filter": f"(TRADE_DATE='{T}')(SECURITY_CODE=\"{code}\")", "pageSize": 100, "pageNumber": 1, "source": "WEB", "client": "WEB"})

with ThreadPoolExecutor(max_workers=6) as executor:
    futures = {executor.submit(fetch, code, side): (code, side) for code in codes for side in ("BUY", "SELL")}
    for future in as_completed(futures):
        code, side = futures[future]
        try:
            _, _, payload = future.result()
            seats.setdefault(code, {})[side] = payload
        except Exception as exc:
            errors.append({"code": code, "side": side, "error": f"{type(exc).__name__}:{exc}"})

out = {"date": T, "retrieved_at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "provider": "Eastmoney public copy", "main_list": main, "seat_queries": seats, "errors": errors}
path = ROOT / "docs/research/20261211-lhb-public-copy.json.gz"
with gzip.open(path, "wt", encoding="utf-8") as handle:
    json.dump(out, handle, ensure_ascii=False)
print(json.dumps({"events": len(main["rows"]), "codes": len(codes), "seat_sides_verified": sum(len(item) for item in seats.values()), "seat_sides_requested": len(codes) * 2, "errors": errors, "path": str(path.relative_to(ROOT))}, ensure_ascii=False))
