"""Deterministic C0 readback of the 55 fixed workbook cases."""
import json
from collections import Counter
from emi.extraction_xlsx import extract_xlsx_fixture,manifest_entry,checkpoint_manifest
from emi.xlsx_corpus import _catalog
results=[extract_xlsx_fixture(cid,extraction_id="SYN-EXTRACTION-XLSX-"+cid.removeprefix("SYN-XLSX-")) for cid in sorted(_catalog())]
manifest=checkpoint_manifest([manifest_entry(r) for r in results])
print(json.dumps({"contract":"emi.xlsx-extraction-readback.c0/1","counts":{"cases":len(results),"statuses":dict(Counter(r["status"] for r in results)),
 "sheets":sum(len(r["sheets"]) for r in results),"cells":sum(len(r["fragments"]) for r in results),
 "types":dict(Counter(f["type"] for r in results for f in r["fragments"])),
 "merges":sum(r["diagnostics"]["merge_count"] for r in results),"candidates":sum(len(r["candidates"]) for r in results)},
 "manifest":manifest,"results":results},sort_keys=True,indent=2,ensure_ascii=True))
