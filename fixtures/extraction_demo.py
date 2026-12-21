"""Deterministic readback of all closed C0 extraction fixtures."""
import json
from emi.extraction import extract_fixture, manifest_entry, checkpoint_manifest
from emi.extraction_corpus import _catalog
from collections import Counter

results = [extract_fixture(case_id, extraction_id="SYN-EXTRACTION-"+case_id.removeprefix("SYN-CASE-"))
           for case_id in sorted(_catalog())]
manifest = checkpoint_manifest([manifest_entry(r) for r in results])
print(json.dumps({"contract": "emi.extraction-readback.c0/1",
                  "counts": {"cases":len(results), "statuses":dict(Counter(r["status"] for r in results)),
                             "fragments":sum(len(r["fragments"]) for r in results),
                             "candidates":sum(len(r["candidates"]) for r in results)},
                  "manifest":manifest,"results":results}, sort_keys=True, indent=2, ensure_ascii=True))
