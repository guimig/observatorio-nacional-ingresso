"""Readback of fixed C0 corpus + explicit disabled engine case, no external input."""
import json
from collections import Counter
from emi.extraction_ocr import extract_ocr_fixture,manifest_entry,checkpoint_manifest
from emi.ocr_corpus import _catalog
results=[extract_ocr_fixture(cid,extraction_id="SYN-EXTRACTION-OCR-"+cid.removeprefix("SYN-OCR-"),adapter="TESSERACT_LOCAL") for cid in sorted(_catalog())]
results.append(extract_ocr_fixture("SYN-OCR-CLEAN",extraction_id="SYN-EXTRACTION-OCR-DISABLED",adapter="DISABLED"))
manifest=checkpoint_manifest([manifest_entry(r) for r in results])
print(json.dumps({"contract":"emi.ocr-extraction-readback.c0/1","counts":{"cases":len(results),
 "fixture_cases":len(_catalog()),"statuses":dict(Counter(r["status"] for r in results)),
 "pages":sum(len(r["pages"]) for r in results),"regions":sum(len(r["fragments"]) for r in results),
 "low_confidence_regions":sum(r["diagnostics"]["low_confidence_count"] for r in results),
 "no_text_pages":sum(r["diagnostics"]["no_text_pages"] for r in results),"candidates":sum(len(r["candidates"]) for r in results)},
 "manifest":manifest,"results":results},sort_keys=True,indent=2,ensure_ascii=True))
