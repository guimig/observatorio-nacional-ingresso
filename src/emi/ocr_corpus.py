"""Independent closed OCR C0 corpus. Inputs are pinned generated fixture files only."""
import hashlib
import json
import re
from pathlib import Path
from .contracts import digest
from .security import ContractError, unique_pairs, reject_constant

CORPUS_VERSION = "C0-OCR-1"
MANIFEST_SHA256 = "9f17bc77d883e3fb2f0aaffb99799fde3f506c154ef687d4de6547d658016378"
FIXTURES = Path(__file__).resolve().parents[2] / "fixtures"
MANIFEST = FIXTURES / "ocr_cases.json"
OCR_DIR = FIXTURES / "ocr_corpus"
ABSOLUTE_BYTES = 2 * 1024 * 1024
from .ocr_profile import PROFILE

def _read_manifest():
    if MANIFEST.is_symlink():
        raise ContractError("OCR_CORPUS_MANIFEST")
    with MANIFEST.open("rb") as f:
        return f.read(150001)

def _catalog():
    try:
        raw = _read_manifest()
        if len(raw)>150000 or hashlib.sha256(raw).hexdigest()!=MANIFEST_SHA256:
            raise ContractError("OCR_CORPUS_MANIFEST")
        obj=json.loads(raw.decode("utf-8"), object_pairs_hook=unique_pairs, parse_constant=reject_constant)
        if obj["corpus_version"]!=CORPUS_VERSION or len(obj["cases"])!=33:
            raise ContractError("OCR_CORPUS_MANIFEST")
        return obj["cases"]
    except (OSError,ValueError,KeyError,TypeError,RecursionError):
        raise ContractError("OCR_CORPUS_MANIFEST") from None

def _read_body(case):
    name=case["file"]
    if type(name) is not str or not re.fullmatch(r"[a-z][a-z0-9_-]*[.](?:png|pdf)",name):
        raise ContractError("OCR_CORPUS_PATH")
    p=OCR_DIR/name
    if OCR_DIR.is_symlink() or p.is_symlink() or p.resolve().parent!=OCR_DIR.resolve():
        raise ContractError("OCR_CORPUS_PATH")
    try:
        with p.open("rb") as f:
            return f.read(ABSOLUTE_BYTES+1)
    except OSError:
        raise ContractError("OCR_CORPUS_FILE") from None

def _case(case_id):
    cat=_catalog()
    if case_id not in cat:
        raise ContractError("OCR_UNKNOWN_CASE")
    case=cat[case_id]
    body=_read_body(case)
    if type(body) is not bytes or len(body)>ABSOLUTE_BYTES or len(body)!=case["bytes"] or hashlib.sha256(body).hexdigest()!=case["sha256"]:
        raise ContractError("OCR_CORPUS_HASH")
    if case["profile"]!=PROFILE or digest(case["profile"])!=case["parameters_digest"]:
        raise ContractError("OCR_CORPUS_PROFILE")
    return case,body
