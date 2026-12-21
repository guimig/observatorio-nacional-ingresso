"""IMP-015 C0 local OCR only; no candidate generation or actual corpus."""
import json,re
from pathlib import Path
from hashlib import sha256
from jsonschema import Draft202012Validator
from .contracts import Registry,canonical_bytes,digest
from .security import ContractError,walk,unique_pairs,reject_constant
from . import extraction_common as c,ocr_corpus as corpus,ocr_profile as profile,ocr_adapter as adapters,ocr_tsv

_ROOT=Path(__file__).resolve().parents[2]
_SCHEMA=json.loads((_ROOT/"contracts/ocr-extraction.schema.json").read_text())
Draft202012Validator.check_schema(_SCHEMA);_VALIDATOR=Draft202012Validator(_SCHEMA)
_REF={"content_version":"0.0.0","schema_version":"1.0-rc11","registry_version":"SYN-VERSION",
      "registry_digest":"41c3bd7e8473a8bdb74c970409436cce19af873428e50a33166d4f45486dc0d5"}
_FLAGS={"synthetic":True,"classification":"C0","canApply":False,"scientific_approval":False,"publicReleaseAuthorized":False,
        "scientific_write":False,"network_requests":0,"human_review_required":True,"external_ai":False,"automatic_field_mapping":False}
_VERSION="1.0.0"
_ERRORS=frozenset(_SCHEMA["properties"]["diagnostics"]["properties"]["codes"]["items"]["enum"])
def _id(v,prefix):
    if type(v)!=str or not re.fullmatch(prefix+r"[A-Z0-9][A-Z0-9-]{0,47}",v):c.fail("OCR_ID")
def _envelope(cid,eid,case,adapter,status,pages=(),fragments=(),codes=()):
    return {"contract":"emi.extraction.ocr.v1-draft","case_id":cid,"extraction_id":eid,"reference":dict(_REF),
      "source":{"fixture_id":cid,"corpus_version":corpus.CORPUS_VERSION,"catalog_digest":corpus.MANIFEST_SHA256,
          "artifact_sha256":case["sha256"],"bytes":case["bytes"],"media_type":case["media_type"],"route":case["route"],
          "logical_context":case["logical_context"],"observed_at":case["observed_at"]},
      "parser":{"id":"OCR_C0","version":_VERSION,"parameters_digest":case["parameters_digest"],"adapter":adapter,
                "engine":dict(adapters.ENGINE) if adapter==adapters.ENGINE_ID else None,"libraries":dict(profile.LIBRARIES),"order":"PAGE_ENGINE_WORD_ORDER"},
      "status":status,"pages":list(pages),"fragments":list(fragments),"candidates":[],
      "diagnostics":{"codes":sorted(set(codes)),"page_count":len(pages),"region_count":len(fragments),
          "low_confidence_count":sum(f["low_confidence"] for f in fragments),"no_text_pages":sum(p["state"]=="NO_TEXT_RECOGNIZED" for p in pages),
          "blocked_document":int(status=="BLOCKED")},"flags":dict(_FLAGS)}
def _checked(v):
    try:
        walk(v)
        if len(canonical_bytes(v))>c.MAX_ENVELOPE:c.fail("ENVELOPE_LIMIT")
        if not _VALIDATOR.is_valid(v):c.fail("OCR_SCHEMA")
    except (TypeError,OverflowError,RecursionError):c.fail("OCR_SCHEMA")
    return v
def _process(case,cid,images,adapter):
    pages=[];frags=[];codes=set()
    # All pages and all geometry were preflighted before calling any engine.
    for i,(im,rotation) in enumerate(zip(images,case["orientations"]),1):
        png,(nw,nh),matrix=profile.normalize(im,rotation);w,h=im.size
        regions=ocr_tsv.parse(adapter.recognize(png),nw,nh)
        if len(frags)+len(regions)>profile.PROFILE["max_regions"]:c.fail("OCR_REGION_LIMIT")
        p={"page":i,"source_size_px":[w,h],"normalized_size_px":[nw,nh],"rotation_cw":rotation,
           "orientation_source":"PINNED_SYNTHETIC_MANIFEST","forward_affine":matrix,"raw_raster_sha256":sha256(im.tobytes()).hexdigest(),
           "normalized_png_sha256":sha256(png).hexdigest(),"pdf_size_mpt":[w*250,h*250] if case["media_type"]==profile.MEDIA_PDF else None,
           "region_count":len(regions),"low_confidence_count":sum(r["low_confidence"] for r in regions),
           "state":"REGIONS_RECOGNIZED" if regions else "NO_TEXT_RECOGNIZED"}
        if not regions:codes.add("OCR_PAGE_NO_TEXT")
        if p["low_confidence_count"]:codes.add("OCR_LOW_CONFIDENCE")
        pages.append(p)
        for j,r in enumerate(regions,1):
            orig=profile.original_box(r["bbox_normalized_px"],w,h,rotation)
            if not 0<=orig[0]<orig[2]<=w or not 0<=orig[1]<orig[3]<=h:c.fail("OCR_TSV_GEOMETRY")
            obj={"raw":r["raw"],"role":"OCR_WORD","confidence_raw":r["confidence_raw"],"confidence_bp":r["confidence_bp"],
                 "low_confidence":r["low_confidence"],"quality":"QD06","review_state":"HUMAN_REVIEW_REQUIRED",
                 "locator":{"kind":"OCR_REGION","page":i,"region":j,"word_key":r["word_key"],
                   "bbox_normalized_px":r["bbox_normalized_px"],"bbox_source_px":orig,
                   "bbox_pdf_mpt":[v*250 for v in orig] if case["media_type"]==profile.MEDIA_PDF else None,"coordinate_system":"TOP_LEFT_HALF_OPEN"}}
            hi=digest({"case_id":cid,"artifact_sha256":case["sha256"],"parameters_digest":case["parameters_digest"],
                       "parser_version":_VERSION,"engine":adapters.ENGINE,"page_provenance":p,**obj})
            frags.append({"fragment_id":"SYN-OCR-FRAG-"+hi[:40].upper(),"digest":hi,**obj})
    return pages,frags,codes
def _extract(cid,eid,name):
    _id(cid,"SYN-OCR-");_id(eid,"SYN-EXTRACTION-OCR-")
    if type(name)!=str or name not in {adapters.ENGINE_ID,"DISABLED"}:c.fail("OCR_ADAPTER_UNKNOWN")
    case,body=corpus._case(cid)
    if Registry().digest!=_REF["registry_digest"]:c.fail("REGISTRY_MISMATCH")
    def block(code):return _checked(_envelope(cid,eid,case,name,"BLOCKED",codes=[code]))
    if case["classification"]!="C0":return block("CLASSIFICATION_BLOCKED")
    if case["category"]!="AGGREGATE_FIXTURE":return block("CATEGORY_BLOCKED")
    try:
        images=profile.load_rasters(body,case["media_type"],case["orientations"])
        pages,frags,codes=_process(case,cid,images,adapters.resolve(name))
        status="NO_EXTRACTABLE_CONTENT" if not frags else "PARTIAL_REVIEW_REQUIRED" if "OCR_PAGE_NO_TEXT" in codes else "EXTRACTED_REVIEW_REQUIRED"
        return _checked(_envelope(cid,eid,case,name,status,pages,frags,codes))
    except ContractError as exc:
        if str(exc) in _ERRORS:return block(str(exc))
        raise
def extract_ocr_fixture(case_id,*,extraction_id,adapter="DISABLED"):
    """Explicit opt-in to pinned local engine; no arbitrary paths/URLs/engines."""
    return _extract(case_id,extraction_id,adapter)
def validate_ocr_envelope(value):
    _checked(value)
    if canonical_bytes(_extract(value["case_id"],value["extraction_id"],value["parser"]["adapter"]))!=canonical_bytes(value):
        c.fail("OCR_REPLAY_MISMATCH")
    return True
def decode_ocr_envelope(raw):
    if type(raw)!=bytes or len(raw)>c.MAX_ENVELOPE:c.fail("ENVELOPE_LIMIT")
    try:v=json.loads(raw.decode("utf-8"),object_pairs_hook=unique_pairs,parse_constant=reject_constant)
    except (UnicodeError,json.JSONDecodeError,RecursionError):c.fail("OCR_JSON")
    validate_ocr_envelope(v);return v
def manifest_entry(v):
    validate_ocr_envelope(v)
    return {"extraction_id":v["extraction_id"],"case_id":v["case_id"],"artifact_sha256":v["source"]["artifact_sha256"],"result_digest":digest(v)}
def checkpoint_manifest(entries):
    if type(entries)!=list or len(entries)>200:c.fail("OCR_CHECKPOINT_LIMIT")
    seen={}
    for e in entries:
        if type(e)!=dict or set(e)!={"case_id","extraction_id","artifact_sha256","result_digest"}:c.fail("OCR_CHECKPOINT_ENTRY")
        walk(e);_id(e["case_id"],"SYN-OCR-");_id(e["extraction_id"],"SYN-EXTRACTION-OCR-")
        for k in ("artifact_sha256","result_digest"):
            if type(e[k])!=str or not re.fullmatch("[0-9a-f]{64}",e[k]):c.fail("OCR_CHECKPOINT_ENTRY")
        if e["extraction_id"] in seen and e!=seen[e["extraction_id"]]:c.fail("OCR_EXTRACTION_ID_CONFLICT")
        seen[e["extraction_id"]]=dict(e)
    ordered=[seen[k] for k in sorted(seen)]
    return {"entries":ordered,"digest":digest(ordered),"persistent":False}
