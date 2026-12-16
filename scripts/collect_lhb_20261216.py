#!/usr/bin/env python3
from pathlib import Path

root = Path(__file__).resolve().parents[1]
source = (root / "scripts/collect_lhb_20261214.py").read_text(encoding="utf-8")
source = source.replace("2026-12-14", "2026-12-16").replace("20261214", "20261216")
exec(compile(source, str(root / "scripts/collect_lhb_20261214.py"), "exec"), {"__name__": "__main__", "__file__": str(root / "scripts/collect_lhb_20261214.py")})
