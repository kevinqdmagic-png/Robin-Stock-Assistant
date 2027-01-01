"""Independent Eastmoney 5m check of every frozen Dec 31 deep-pool code."""
from collect_volume_price_20261231 import DOC,T,eastmoney,gzload,parallel,write

prior=gzload(DOC/"volume-price-20261231-evidence.json.gz")
codes=[x["code"] for x in prior["deep"]]
assert T=="2026-12-31" and len(set(codes))==len(codes)==28
data,errors=parallel(lambda c:eastmoney(c,5),codes,5)
write(DOC/"volume-price-20261231-independent-minutes-20270101-raw.json.gz",
      dict(date=T,codes=codes,provider="eastmoney",quantity_unit_after_conversion="shares",
           requested=28,series=data,request_errors=errors))
print({c:(r["ok"],len(r.get("bars",[])),r.get("error")) for c,r in data.items()})
