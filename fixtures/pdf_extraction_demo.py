"""Deterministic readback of the fixed 35 synthetic PDF fixture cases."""
import json
from collections import Counter
from emi.extraction_pdf import extract_pdf_fixture, manifest_entry, checkpoint_manifest
from emi.pdf_corpus import _catalog

results=[extract_pdf_fixture(cid, extraction_id="SYN-EXTRACTION-PDF-"+cid.removeprefix("SYN-PDF-"))
         for cid in sorted(_catalog())]
manifest=checkpoint_manifest([manifest_entry(r) for r in results])
print(json.dumps({"contract":"emi.pdf-extraction-readback.c0/1",
                  "counts":{"cases":len(results),"statuses":dict(Counter(r["status"] for r in results)),
                            "pages":sum(len(r["pages"]) for r in results),
                            "text_pages":sum(r["diagnostics"]["text_pages"] for r in results),
                            "no_text_pages":sum(r["diagnostics"]["no_text_pages"] for r in results),
                            "glyphs":sum(r["diagnostics"]["glyph_count"] for r in results),
                            "blocks":sum(len(r["fragments"]) for r in results),
                            "candidates":sum(len(r["candidates"]) for r in results)},
                  "manifest":manifest,"results":results},sort_keys=True,indent=2,ensure_ascii=True))
