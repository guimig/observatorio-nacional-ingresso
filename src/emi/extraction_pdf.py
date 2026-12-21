"""IMP-013: deterministic PDF textual candidate fragments, closed synthetic corpus only."""
from io import BytesIO
import json
import math
import re
from pathlib import Path
from importlib.metadata import version, PackageNotFoundError
from jsonschema import Draft202012Validator
from .contracts import Registry, canonical_bytes, digest
from .security import ContractError, walk, unique_pairs, reject_constant
from . import extraction_common as c, pdf_corpus as corpus
from . import extraction_pdf_profile as profile

_ROOT=Path(__file__).resolve().parents[2]
_SCHEMA=json.loads((_ROOT/"contracts/pdf-extraction.schema.json").read_text())
Draft202012Validator.check_schema(_SCHEMA)
_VALIDATOR=Draft202012Validator(_SCHEMA)
_REF={"content_version":"0.0.0","schema_version":"1.0-rc11","registry_version":"SYN-VERSION",
      "registry_digest":"41c3bd7e8473a8bdb74c970409436cce19af873428e50a33166d4f45486dc0d5"}
_FLAGS={"synthetic":True,"classification":"C0","canApply":False,"scientific_approval":False,
        "publicReleaseAuthorized":False,"scientific_write":False,"network_requests":0,
        "human_review_required":True,"ocr_performed":False}
_VERSIONS={"pypdf":"6.21.4","pdfplumber":"0.11.9","pdfminer.six":"20251230"}
_PARSER_VERSION="1.0.0"
_ERROR_CODES=frozenset(_SCHEMA["properties"]["diagnostics"]["properties"]["codes"]["items"]["enum"])
_MAX_GLYPHS=corpus.PROFILE["max_glyphs"]
_MAX_PAGES=corpus.PROFILE["max_pages"]
_MAX_BLOCKS=corpus.PROFILE["max_blocks"]

def _id(value,prefix):
    if type(value) is not str or not re.fullmatch(prefix+r"[A-Z0-9][A-Z0-9-]{0,47}",value):
        c.fail("PDF_ID")

def _ensure_dependencies():
    try:
        if any(version(k)!=v for k,v in _VERSIONS.items()):
            c.fail("PDF_DEPENDENCY_VERSION")
    except PackageNotFoundError:
        c.fail("PDF_DEPENDENCY_MISSING")

def _mpt(x):
    if type(x) not in (int,float) or not math.isfinite(x):
        c.fail("PDF_GLYPH_GEOMETRY")
    return int(round(x*1000))

def _glyph(raw,width,height):
    if raw.get("upright") is not True:
        c.fail("PDF_GLYPH_GEOMETRY")
    try:
        a,b,d,e,x,y=raw["matrix"]
        if a<=0 or e<=0 or abs(b)>1e-8 or abs(d)>1e-8:
            c.fail("PDF_GLYPH_GEOMETRY")
        text=raw["text"]
        if not isinstance(text,str) or not text:
            c.fail("PDF_GLYPH_TEXT")
        # Guard individual glyph strings and assembled blocks.
        c.check_literal(text)
        x0,top,x1,bottom=(_mpt(raw[k]) for k in ("x0","top","x1","bottom"))
        if not (0<=x0<x1<=width and 0<=top<bottom<=height):
            c.fail("PDF_GLYPH_GEOMETRY")
        return {"text":text,"x0":x0,"top":top,"x1":x1,"bottom":bottom,
                "baseline":_mpt(y),"size":_mpt(raw["size"])}
    except ContractError:
        raise
    except (KeyError,TypeError,ValueError):
        c.fail("PDF_GLYPH_GEOMETRY")

def _group(glyphs):
    """Group consecutive glyphs by baseline/size/spatial continuity. Never insert spaces."""
    blocks=[]; current=[]; start=1
    for i,g in enumerate(glyphs,1):
        if current:
            first,prev=current[0],current[-1]
            gap=g["x0"]-prev["x1"]
            if (abs(g["baseline"]-first["baseline"])>corpus.PROFILE["baseline_tolerance_mpt"] or g["size"]!=first["size"]
                    or not (-corpus.PROFILE["baseline_tolerance_mpt"]<=gap<=corpus.PROFILE["group_gap_mpt"])):
                blocks.append((start,i-1,current))
                current=[];start=i
        current.append(g)
    if current:
        blocks.append((start,len(glyphs),current))
    return blocks

def _fragment(case_id,case,page,block,start,end,glyphs):
    raw="".join(g["text"] for g in glyphs)
    c.check_literal(raw)
    data={"raw":raw,"role":"TEXT_BLOCK","locator":{"kind":"PDF","page":page,"block":block,
          "glyph_start":start,"glyph_end":end,"coordinate_system":"PAGE_TOP_LEFT_MPT",
          "bbox_mpt":{"x0":min(g["x0"] for g in glyphs),"top":min(g["top"] for g in glyphs),
                      "x1":max(g["x1"] for g in glyphs),"bottom":max(g["bottom"] for g in glyphs)},
          "order":"PARSER_EMISSION"}}
    h=digest({"case_id":case_id,"artifact_sha256":case["sha256"],"parameters_digest":case["parameters_digest"],
              "parser_version":_PARSER_VERSION,"libraries":_VERSIONS,**data})
    return {"fragment_id":"SYN-PDF-FRAG-"+h[:40].upper(),"digest":h,**data}

def _parse(body,case_id,case):
    import pdfplumber
    sizes=profile.inspect(body,_MAX_PAGES)
    pages=[];fragments=[];codes=set();total_glyphs=0
    try:
        with pdfplumber.open(BytesIO(body),strict_metadata=True) as doc:
            if len(doc.pages)!=len(sizes):
                c.fail("PDF_PAGE_MISMATCH")
            for number,(page,size) in enumerate(zip(doc.pages,sizes),1):
                width,height=map(_mpt,size)
                if page.page_number!=number or (_mpt(page.width),_mpt(page.height))!=(width,height):
                    c.fail("PDF_PAGE_MISMATCH")
                chars=page.chars
                total_glyphs+=len(chars)
                if total_glyphs>_MAX_GLYPHS:
                    c.fail("PDF_GLYPH_LIMIT")
                glyphs=[_glyph(g,width,height) for g in chars]
                groups=_group(glyphs)
                if len(fragments)+len(groups)>_MAX_BLOCKS:
                    c.fail("PDF_BLOCK_LIMIT")
                image_count=len(page.images)
                if image_count>corpus.PROFILE["max_image_objects"]:
                    c.fail("PDF_IMAGE_LIMIT")
                for block,(start,end,items) in enumerate(groups,1):
                    fragments.append(_fragment(case_id,case,number,block,start,end,items))
                page_state="TEXT" if groups else "NO_TEXT"
                if not groups:
                    codes.add("PAGE_IMAGE_NO_TEXT" if image_count else "PAGE_NO_TEXT")
                pages.append({"page":number,"width_mpt":width,"height_mpt":height,"state":page_state,
                              "glyph_count":len(chars),"block_count":len(groups),"image_objects":image_count})
                page.close()
        return pages,fragments,codes
    except ContractError:
        raise
    except Exception:
        c.fail("PDF_TEXT_PARSE")

def _envelope(case_id,eid,case,status,pages=(),fragments=(),codes=()):
    return {"contract":"emi.extraction.pdf.v1-draft","case_id":case_id,"extraction_id":eid,
            "reference":dict(_REF),"source":{"fixture_id":case_id,"corpus_version":corpus.CORPUS_VERSION,
               "catalog_digest":corpus.MANIFEST_SHA256,"artifact_sha256":case["sha256"],"bytes":case["bytes"],
               "media_type":case["media_type"],"route":case["route"],"logical_context":case["logical_context"],
               "observed_at":case["observed_at"]},
            "parser":{"id":"PDF_TEXT","version":_PARSER_VERSION,"libraries":dict(_VERSIONS),
                      "parameters_digest":case["parameters_digest"],"order":"PARSER_EMISSION"},
            "status":status,"pages":list(pages),"fragments":list(fragments),"candidates":[],
            "diagnostics":{"codes":sorted(set(codes)),"emitted_pages":len(pages),
                           "text_pages":sum(p["state"]=="TEXT" for p in pages),
                           "no_text_pages":sum(p["state"]=="NO_TEXT" for p in pages),
                           "glyph_count":sum(p["glyph_count"] for p in pages),
                           "block_count":len(fragments),"blocked_document":int(status=="BLOCKED")},
            "flags":dict(_FLAGS)}

def _checked(value):
    try:
        walk(value)
        if len(canonical_bytes(value))>c.MAX_ENVELOPE:
            c.fail("ENVELOPE_LIMIT")
        if not _VALIDATOR.is_valid(value):
            c.fail("PDF_SCHEMA")
    except (TypeError,OverflowError,RecursionError):
        c.fail("PDF_SCHEMA")
    return value

def _extract(case_id,eid):
    _id(case_id,"SYN-PDF-")
    _id(eid,"SYN-EXTRACTION-PDF-")
    case,body=corpus._case(case_id)
    if Registry().digest!=_REF["registry_digest"]:
        c.fail("REGISTRY_MISMATCH")
    _ensure_dependencies()
    def block(code):
        return _checked(_envelope(case_id,eid,case,"BLOCKED",codes=[code]))
    if case["classification"]!="C0":
        return block("CLASSIFICATION_BLOCKED")
    if case["category"]!="AGGREGATE_FIXTURE":
        return block("CATEGORY_BLOCKED")
    if len(body)>c.MAX_INPUT:
        return block("INPUT_BYTE_LIMIT")
    if case["media_type"]!="application/pdf":
        return block("PROFILE_MISMATCH")
    try:
        pages,fragments,codes=_parse(body,case_id,case)
        status="NO_EXTRACTABLE_CONTENT" if not fragments else "PARTIAL" if any(p["state"]=="NO_TEXT" for p in pages) else "EXTRACTED"
        return _checked(_envelope(case_id,eid,case,status,pages,fragments,codes))
    except ContractError as exc:
        if str(exc) in _ERROR_CODES:
            return block(str(exc))
        c.fail("PDF_INVARIANT")

def extract_pdf_fixture(case_id, *, extraction_id):
    """Only frozen fixture IDs; no file path, bytes, URL, external source or OCR API."""
    return _extract(case_id,extraction_id)

def validate_pdf_envelope(value):
    _checked(value)
    expected=_extract(value["case_id"],value["extraction_id"])
    if canonical_bytes(expected)!=canonical_bytes(value):
        c.fail("PDF_REPLAY_MISMATCH")
    return True

def decode_pdf_envelope(raw):
    if type(raw) is not bytes or len(raw)>c.MAX_ENVELOPE:
        c.fail("ENVELOPE_LIMIT")
    try:
        value=json.loads(raw.decode("utf-8"),object_pairs_hook=unique_pairs,parse_constant=reject_constant)
    except (UnicodeError,json.JSONDecodeError,RecursionError):
        c.fail("PDF_JSON")
    validate_pdf_envelope(value)
    return value

def manifest_entry(value):
    validate_pdf_envelope(value)
    return {"extraction_id":value["extraction_id"],"case_id":value["case_id"],
            "artifact_sha256":value["source"]["artifact_sha256"],"corpus_version":value["source"]["corpus_version"],
            "parser_version":value["parser"]["version"],"result_digest":digest(value)}

def checkpoint_manifest(entries):
    if type(entries) is not list or len(entries)>200:
        c.fail("PDF_CHECKPOINT_LIMIT")
    seen={}
    for e in entries:
        if type(e) is not dict or set(e)!={"extraction_id","case_id","artifact_sha256","corpus_version","parser_version","result_digest"}:
            c.fail("PDF_CHECKPOINT_ENTRY")
        walk(e)
        _id(e["case_id"],"SYN-PDF-");_id(e["extraction_id"],"SYN-EXTRACTION-PDF-")
        for key in ("artifact_sha256","result_digest"):
            if type(e[key]) is not str or not re.fullmatch(r"[0-9a-f]{64}",e[key]):
                c.fail("PDF_CHECKPOINT_ENTRY")
        for key in ("corpus_version","parser_version"):
            if type(e[key]) is not str or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9.-]{0,63}",e[key]):
                c.fail("PDF_CHECKPOINT_ENTRY")
        if e["extraction_id"] in seen and seen[e["extraction_id"]]!=e:
            c.fail("PDF_EXTRACTION_ID_CONFLICT")
        seen[e["extraction_id"]]=dict(e)
    ordered=[seen[k] for k in sorted(seen)]
    return {"entries":ordered,"digest":digest(ordered),"persistent":False}
