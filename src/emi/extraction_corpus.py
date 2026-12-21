"""Closed C0 bytes catalog, separate from IMP-010 CASES and registry_hash."""
from types import MappingProxyType
from pathlib import Path
import hashlib
import json
from .contracts import digest
from .security import ContractError, unique_pairs, reject_constant

CORPUS_VERSION = "C0-EXTRACTION-1"
# All strings are fabricated; forbidden-category case uses only an abstract label.
_TABLE = "<table><tr><th>Curso</th><th>Vagas</th></tr><tr><td>SYN-CURSO-A</td><td>7</td></tr><tr><td>SYN-CURSO-B</td><td>0</td></tr></table>"
_CSV = "Curso,Vagas\nSYN-CURSO-A,7\nSYN-CURSO-B,0\n"
def _csv_grid(rows, cols, value="7"):
    return ",".join("H"+str(i) for i in range(cols)) + "\n" + (",".join([value]*cols)+"\n")*(rows-1)
_TEXT = {
    "HTML_BASIC": _TABLE, "CSV_BASIC": _CSV,
    "CSV_SEMICOLON": 'Curso;Vagas\n"SYN;CURSO";7\n',
    "CSV_QUOTE": 'Curso,Vagas\n"SYN-""A""",7\n',
    "CSV_MULTILINE": 'Curso,Vagas\n"SYN-CURSO\nA",7\n',
    "HTML_ENTITY": "<table><tr><th>Curso</th></tr><tr><td>Formação &amp; Arte</td></tr></table>",
    "CSV_BOM": "\ufeff"+_CSV,
    "CSV_SHORT": "Curso,Vagas\nSYN-CURSO\n",
    "CSV_LONG": "Curso,Vagas\nSYN-CURSO,7,8\n",
    "CSV_BAD_QUOTE": 'Curso,Vagas\n"SYN-CURSO,7\n',
    "CSV_BARE_QUOTE": 'Curso,Vagas\nSYN-"CURSO,7\n',
    "HTML_MULTI": "<table><tr><td>7</td></tr></table>\n<table><tr><td>8</td></tr></table>",
    "HTML_NESTED": "<table><tr><td><table><tr><td>7</td></tr></table></td></tr></table>",
    "HTML_SPAN": '<table><tr><td rowspan="2">7</td></tr></table>',
    "HTML_COLSPAN": '<table><tr><td colspan="2">7</td></tr></table>',
    "HTML_HEADER": "<table><tr><th>Curso</th></tr><tr><th>Vagas</th></tr></table>",
    "HTML_NO_TABLE": "<p>SYN-TEXTO</p>",
    "CSV_NULLS": "Tipo,Vagas\nSYN-A,\nSYN-B,-\nSYN-C,0\n",
    "CSV_AMBIG": "Tipo,Vagas\nSYN-A,80%\nSYN-B,2.5\nSYN-C,07\n",
    "CSV_NEG": "Tipo,Vagas\nSYN-A,-7\n",
    "CSV_BIG": "Tipo,Vagas\nSYN-A,1000000001\n",
    "CSV_TARGET": "Curso,Vagas\nSYN-CURSO-A,7\n",
    "CSV_TARGET_TYPE": "Curso,Vagas\nSYN-CURSO-A,7\n",
    "CSV_TARGET_OUTSIDE": "Curso,Vagas\nSYN-CURSO-A,7\n",
    "CSV_MIRROR": _CSV,
    "CSV_MEDIA": _CSV,
    "LIMIT_BYTES": "A"*(64*1024+1),
    "LIMIT_ROWS": _csv_grid(21, 1),
    "LIMIT_COLS": _csv_grid(2, 11),
    "LIMIT_FRAG": _csv_grid(11, 10),
    "LIMIT_CAND": _csv_grid(5, 10),
    "LIMIT_TEXT": "H\n"+"A"*513+"\n",
    "LIMIT_JSON": _csv_grid(6, 10, "é"*512),
    "HTML_SCRIPT": "<script>SYN-BLOCK</script>",
    "HTML_IFRAME": "<iframe></iframe>",
    "HTML_LINK": '<a href="https://example.invalid/SYN">SYN</a>',
    "HTML_ATTR": '<table id="SYN"><tr><td>7</td></tr></table>',
    "CSV_FORMULA": "H\n=SYN\n",
    "HTML_STYLE": "<style>SYN</style>",
    "HTML_BROKEN": "<table><tr><td>7</tr></table>",
    "HTML_COMMENT": "<!--SYN--><table><tr><td>7</td></tr></table>",
    "HTML_BAD_MARKUP": "<table><tr><td>7</td></tr></table><",
    "BLOCK_CLASS": "SYN-TYPE-PROHIBITED",
    "BLOCK_CATEGORY": "SYN-TYPE-PROHIBITED",
    "LOC_PARTIAL": "Curso,Vagas\nSYN-CURSO-A,7\n",
    "LOC_BLOCKED": "",
    "CSV_CRLF": "Curso,Vagas\r\nSYN-CURSO-A,7\r\n",
    "CSV_DUP_HEADER": "H,H\n7,8\n",
    "CSV_EMPTY": "",
    "HTML_NO_HEADER": "<table><tr><td>7</td></tr><tr><td>8</td></tr></table>",
    "HTML_LAYOUT": "<!DOCTYPE html><html><head><title>SYN-TÍTULO</title></head><body>\n<table><thead><tr><th>Vagas</th></tr></thead><tbody><tr><td>7</td></tr></tbody></table></body></html>",
    "CSV_BOUNDARY": _csv_grid(20, 1),
    "CSV_TEXT_BOUNDARY": "H\n"+"A"*512+"\n",
    "CSV_COUNT_BOUNDARY": "H\n1000000000\n",
}
_BODIES = MappingProxyType({
    **{"SYN-CASE-"+k.replace("_","-"): v.encode("utf-8") for k,v in _TEXT.items()},
    "SYN-CASE-CSV-INVALID": b"H\n\xff\n",
})
del _TEXT
MANIFEST_PATH = Path(__file__).resolve().parents[2] / "fixtures" / "extraction_cases.json"
MANIFEST_SHA256 = "4a13ae1279abc4f6fd8a01151fe589f6247c9d55bab28b994c1fac86c4cd3ade"

def _read_manifest_bytes():
    if MANIFEST_PATH.is_symlink():
        raise ContractError("CORPUS_MANIFEST")
    with MANIFEST_PATH.open("rb") as stream:
        return stream.read(150_001)

def _catalog():
    try:
        raw = _read_manifest_bytes()
        if len(raw) > 150_000 or hashlib.sha256(raw).hexdigest() != MANIFEST_SHA256:
            raise ContractError("CORPUS_MANIFEST")
        data = json.loads(raw.decode("utf-8"), object_pairs_hook=unique_pairs, parse_constant=reject_constant)
    except (OSError, UnicodeError, ValueError, RecursionError):
        raise ContractError("CORPUS_MANIFEST") from None
    if data["corpus_version"] != CORPUS_VERSION or set(data["cases"]) != set(_BODIES):
        raise ContractError("CORPUS_MANIFEST")
    return data["cases"]

def _case(case_id):
    cases = _catalog()
    if case_id not in cases:
        raise ContractError("UNKNOWN_CASE")
    case, body = cases[case_id], _BODIES[case_id]
    if (type(body) is not bytes or len(body) != case["bytes"] or
            hashlib.sha256(body).hexdigest() != case["sha256"]):
        raise ContractError("CORPUS_HASH")
    if digest(case["profile"]) != case["parameters_digest"]:
        raise ContractError("CORPUS_PROFILE")
    return case, body
