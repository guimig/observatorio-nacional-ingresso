"""IMP-014: literal XLSX fragments only, from the frozen synthetic corpus."""
import json,re,platform,zlib
from xml.parsers import expat
from pathlib import Path
from jsonschema import Draft202012Validator
from .contracts import Registry,canonical_bytes,digest
from .security import ContractError,walk,unique_pairs,reject_constant
from . import extraction_common as c,xlsx_corpus as corpus,xlsx_profile as profile

_ROOT=Path(__file__).resolve().parents[2]
_SCHEMA=json.loads((_ROOT/"contracts/xlsx-extraction.schema.json").read_text())
Draft202012Validator.check_schema(_SCHEMA)
_VALIDATOR=Draft202012Validator(_SCHEMA)
_REF={"content_version":"0.0.0","schema_version":"1.0-rc11","registry_version":"SYN-VERSION",
      "registry_digest":"41c3bd7e8473a8bdb74c970409436cce19af873428e50a33166d4f45486dc0d5"}
_FLAGS={"synthetic":True,"classification":"C0","canApply":False,"scientific_approval":False,
        "publicReleaseAuthorized":False,"scientific_write":False,"network_requests":0,
        "human_review_required":True,"ocr_performed":False,"formula_evaluated":False,"external_links_followed":0}
_RUNTIME={"python":platform.python_version(),"expat":expat.EXPAT_VERSION,"zlib":zlib.ZLIB_RUNTIME_VERSION}
_VERSION="1.0.0"
_ERRORS=frozenset(_SCHEMA["properties"]["diagnostics"]["properties"]["codes"]["items"]["enum"])
_MEDIA="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"

def _id(value,prefix):
    if type(value) is not str or not re.fullmatch(prefix+r"[A-Z0-9][A-Z0-9-]{0,47}",value):
        c.fail("XLSX_ID")
def _fragment(case_id,case,sheet,cell):
    loc={"kind":"XLSX","sheet_index":sheet["sheet_index"],"sheet_id":sheet["sheet_id"],"sheet_name":sheet["name"],
         "part":sheet["part"],**{k:cell[k] for k in ("cell","row","column","shared_index","merge_role","merge_range")}}
    data={"role":"CELL_LITERAL","type":cell["type"],"ooxml_type":cell["ooxml_type"],"literal":cell["literal"],"locator":loc}
    h=digest({"case_id":case_id,"artifact_sha256":case["sha256"],"parameters_digest":case["parameters_digest"],
              "parser_version":_VERSION,"runtime":_RUNTIME,**data})
    return {"fragment_id":"SYN-XLSX-FRAG-"+h[:40].upper(),"digest":h,**data}
def _envelope(cid,eid,case,status,sheets=(),fragments=(),codes=()):
    return {"contract":"emi.extraction.xlsx.v1-draft","case_id":cid,"extraction_id":eid,"reference":dict(_REF),
            "source":{"fixture_id":cid,"corpus_version":corpus.CORPUS_VERSION,"catalog_digest":corpus.MANIFEST_SHA256,
                      "artifact_sha256":case["sha256"],"bytes":case["bytes"],"media_type":case["media_type"],
                      "route":case["route"],"logical_context":case["logical_context"],"observed_at":case["observed_at"]},
            "parser":{"id":"XLSX_RESTRICTED","version":_VERSION,"parameters_digest":case["parameters_digest"],
                      "runtime":dict(_RUNTIME),"order":"WORKBOOK_ROW_COLUMN"},
            "status":status,"sheets":list(sheets),"fragments":list(fragments),"candidates":[],
            "diagnostics":{"codes":sorted(set(codes)),"sheet_count":len(sheets),"cell_count":len(fragments),
                           "merge_count":sum(len(s["merges"]) for s in sheets),"blank_count":sum(f["type"]=="BLANK" for f in fragments),
                           "blocked_document":int(status=="BLOCKED")},"flags":dict(_FLAGS)}
def _checked(v):
    try:
        walk(v)
        if len(canonical_bytes(v))>c.MAX_ENVELOPE:c.fail("ENVELOPE_LIMIT")
        if not _VALIDATOR.is_valid(v):c.fail("XLSX_SCHEMA")
    except (TypeError,OverflowError,RecursionError):c.fail("XLSX_SCHEMA")
    return v
def _extract(cid,eid):
    _id(cid,"SYN-XLSX-");_id(eid,"SYN-EXTRACTION-XLSX-")
    case,body=corpus._case(cid)
    if Registry().digest!=_REF["registry_digest"]:c.fail("REGISTRY_MISMATCH")
    def block(code):return _checked(_envelope(cid,eid,case,"BLOCKED",codes=[code]))
    if case["classification"]!="C0":return block("CLASSIFICATION_BLOCKED")
    if case["category"]!="AGGREGATE_FIXTURE":return block("CATEGORY_BLOCKED")
    if len(body)>c.MAX_INPUT:return block("INPUT_BYTE_LIMIT")
    if case["media_type"]!=_MEDIA:return block("PROFILE_MISMATCH")
    try:
        workbook=profile.parse(body);sheets=[];frags=[]
        for sheet in workbook:
            cells=sheet["cells"]
            sheets.append({**{k:v for k,v in sheet.items() if k!="cells"},"cell_count":len(cells)})
            frags.extend(_fragment(cid,case,sheet,cell) for cell in cells)
        status="EXTRACTED" if frags or any(s["merges"] for s in sheets) else "NO_EXTRACTABLE_CONTENT"
        return _checked(_envelope(cid,eid,case,status,sheets,frags))
    except ContractError as exc:
        if str(exc) in _ERRORS:return block(str(exc))
        raise
def extract_xlsx_fixture(case_id,*,extraction_id):
    """Closed fixture IDs only; never arbitrary path, URL, real workbook or data."""
    return _extract(case_id,extraction_id)
def validate_xlsx_envelope(value):
    _checked(value)
    if canonical_bytes(_extract(value["case_id"],value["extraction_id"]))!=canonical_bytes(value):
        c.fail("XLSX_REPLAY_MISMATCH")
    return True
def decode_xlsx_envelope(raw):
    if type(raw) is not bytes or len(raw)>c.MAX_ENVELOPE:c.fail("ENVELOPE_LIMIT")
    try:
        v=json.loads(raw.decode("utf-8"),object_pairs_hook=unique_pairs,parse_constant=reject_constant)
    except (UnicodeError,json.JSONDecodeError,RecursionError):c.fail("XLSX_JSON")
    validate_xlsx_envelope(v);return v
def manifest_entry(value):
    validate_xlsx_envelope(value)
    return {"extraction_id":value["extraction_id"],"case_id":value["case_id"],"artifact_sha256":value["source"]["artifact_sha256"],
            "result_digest":digest(value)}
def checkpoint_manifest(entries):
    if type(entries) is not list or len(entries)>200:c.fail("XLSX_CHECKPOINT_LIMIT")
    seen={}
    for e in entries:
        if type(e) is not dict or set(e)!={"case_id","extraction_id","artifact_sha256","result_digest"}:c.fail("XLSX_CHECKPOINT_ENTRY")
        walk(e);_id(e["case_id"],"SYN-XLSX-");_id(e["extraction_id"],"SYN-EXTRACTION-XLSX-")
        for k in ("artifact_sha256","result_digest"):
            if type(e[k]) is not str or not re.fullmatch("[0-9a-f]{64}",e[k]):c.fail("XLSX_CHECKPOINT_ENTRY")
        if e["extraction_id"] in seen and e!=seen[e["extraction_id"]]:c.fail("XLSX_EXTRACTION_ID_CONFLICT")
        seen[e["extraction_id"]]=dict(e)
    ordered=[seen[k] for k in sorted(seen)]
    return {"entries":ordered,"digest":digest(ordered),"persistent":False}
