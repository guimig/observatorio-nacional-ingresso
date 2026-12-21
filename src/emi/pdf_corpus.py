"""Independent closed PDF C0 corpus. Inputs are pinned generated fixture files only."""
import hashlib
import json
import re
from pathlib import Path
from .contracts import digest
from .security import ContractError, unique_pairs, reject_constant

CORPUS_VERSION = "C0-PDF-1"
MANIFEST_SHA256 = "1b35f705bd03377f855c94744f2dda78dd7e2e438857dea9d4307b89d2ef02aa"
FIXTURES = Path(__file__).resolve().parents[2] / "fixtures"
MANIFEST = FIXTURES / "pdf_cases.json"
PDF_DIR = FIXTURES / "pdf_corpus"
ABSOLUTE_BYTES = 25 * 1024 * 1024
PROFILE = {"format":"PDF_TEXT","profile_version":"1","order":"PARSER_EMISSION",
           "coordinate_system":"PAGE_TOP_LEFT_MPT","group_gap_mpt":3000,
           "baseline_tolerance_mpt":1000,"max_pages":10,"max_glyphs":4096,
           "max_blocks":100,"max_literal":512,"max_input_bytes":65536,
           "max_objects":256,"max_streams_per_page":4,"max_operations":2000,
           "max_page_dimension_pt":2000,"max_image_objects":100,"max_envelope_bytes":150000}

def _read_manifest():
    if MANIFEST.is_symlink():
        raise ContractError("PDF_CORPUS_MANIFEST")
    with MANIFEST.open("rb") as f:
        return f.read(150001)

def _catalog():
    try:
        raw = _read_manifest()
        if len(raw)>150000 or hashlib.sha256(raw).hexdigest()!=MANIFEST_SHA256:
            raise ContractError("PDF_CORPUS_MANIFEST")
        obj=json.loads(raw.decode("utf-8"), object_pairs_hook=unique_pairs, parse_constant=reject_constant)
        if obj["corpus_version"]!=CORPUS_VERSION or len(obj["cases"])!=35:
            raise ContractError("PDF_CORPUS_MANIFEST")
        return obj["cases"]
    except (OSError,ValueError,KeyError,TypeError,RecursionError):
        raise ContractError("PDF_CORPUS_MANIFEST") from None

def _read_body(case):
    name=case["file"]
    if type(name) is not str or not re.fullmatch(r"[a-z][a-z0-9_]*[.]pdf",name):
        raise ContractError("PDF_CORPUS_PATH")
    p=PDF_DIR/name
    if PDF_DIR.is_symlink() or p.is_symlink() or p.resolve().parent!=PDF_DIR.resolve():
        raise ContractError("PDF_CORPUS_PATH")
    try:
        with p.open("rb") as f:
            return f.read(ABSOLUTE_BYTES+1)
    except OSError:
        raise ContractError("PDF_CORPUS_FILE") from None

def _case(case_id):
    cat=_catalog()
    if case_id not in cat:
        raise ContractError("PDF_UNKNOWN_CASE")
    case=cat[case_id]
    body=_read_body(case)
    if type(body) is not bytes or len(body)>ABSOLUTE_BYTES or len(body)!=case["bytes"] or hashlib.sha256(body).hexdigest()!=case["sha256"]:
        raise ContractError("PDF_CORPUS_HASH")
    if case["profile"]!=PROFILE or digest(case["profile"])!=case["parameters_digest"]:
        raise ContractError("PDF_CORPUS_PROFILE")
    return case,body
