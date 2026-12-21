"""C0 extraction only. No acquisition, SQLite write, scientific approval or I/O API."""
import json
import re
from pathlib import Path
from jsonschema import Draft202012Validator
from .contracts import Registry, canonical_bytes, digest
from .security import ContractError, walk, unique_pairs, reject_constant
from . import extraction_common as c, extraction_corpus as corpus
from . import extraction_html, extraction_csv

_CONTRACT = "emi.extraction.v1-draft"
_PARSER_VERSION = "1.0.0"
_REGISTRY_DIGEST = "41c3bd7e8473a8bdb74c970409436cce19af873428e50a33166d4f45486dc0d5"
_ROOT = Path(__file__).resolve().parents[2]
_SCHEMA = json.loads((_ROOT / "contracts/extraction.schema.json").read_text())
Draft202012Validator.check_schema(_SCHEMA)
_VALIDATOR = Draft202012Validator(_SCHEMA)
_FLAGS = {"synthetic": True, "classification": "C0", "canApply": False,
          "scientific_approval": False, "publicReleaseAuthorized": False,
          "scientific_write": False, "network_requests": 0, "human_review_required": True}
_ERROR_CODES = frozenset(_SCHEMA["properties"]["diagnostics"]["properties"]["codes"]["items"]["enum"])
_REF = {"content_version": "0.0.0", "schema_version": "1.0-rc11",
        "registry_version": "SYN-VERSION", "registry_digest": _REGISTRY_DIGEST}

def _token(value, category):
    if type(value) is not str or not re.fullmatch(r"SYN-"+category+r"-[A-Z0-9][A-Z0-9-]{0,47}", value):
        c.fail("EXTRACTION_ID")

def _key(locator):
    if locator["kind"] == "HTML":
        return (locator["table"], locator["row"], locator["column"])
    return (1, locator["record"], locator["column"])

def _fragment(raw_frag, case_id, artifact_sha, profile_digest, index):
    data = {"case_id": case_id, "artifact_sha256": artifact_sha,
            "parameters_digest": profile_digest, "parser_version": _PARSER_VERSION,
            "index": index, **raw_frag}
    h = digest(data)
    return {"fragment_id": "SYN-FRAG-"+h[:40].upper(), "digest": h, **raw_frag}

def _candidate(f, m, registry, artifact_sha):
    try:
        field = registry.field(m["target"])
    except ContractError:
        return None, "UNKNOWN_FIELD"
    raw, kind = f["raw"], m["kind"]
    if (kind == "COUNT" and field["type"] != "inteiro") or (kind == "TEXT" and field["type"] != "texto") or kind not in ("COUNT", "TEXT"):
        return None, "FIELD_TYPE"
    if raw == "":
        value, reason = None, "EMPTY_LITERAL"
    elif raw == "-":
        value, reason = None, "DASH_LITERAL"
    elif kind == "TEXT":
        value, reason = raw, "TYPED_PENDING"
    elif re.fullmatch(r"0|[1-9][0-9]*", raw):
        if len(raw) > 10 or int(raw) > 1_000_000_000:
            return None, "FIELD_DOMAIN"
        value, reason = int(raw), "TYPED_PENDING"
    else:
        value, reason = None, "UNPARSED_LITERAL"
    return {"fragment_id": f["fragment_id"], "fragment_digest": f["digest"],
            "artifact_sha256": artifact_sha, "target": m["target"], "raw": raw,
            "typed_candidate": value, "unit": m["unit"], "scope": m["scope"],
            "quality": "QD06", "document_level": None, "reason": reason,
            "limitation": "SINTATICO_C0_SEM_VALIDACAO_CIENTIFICA"}, None

def _envelope(case_id, extraction_id, case, status, fragments=(), candidates=(),
              codes=(), ignored=0, rejected=0):
    return {"contract": _CONTRACT, "case_id": case_id, "extraction_id": extraction_id,
            "reference": dict(_REF), "source": {"fixture_id": case_id, "corpus_version": corpus.CORPUS_VERSION,
                "catalog_digest": corpus.MANIFEST_SHA256, "artifact_sha256": case["sha256"],
                "bytes": case["bytes"], "media_type": case["media_type"],
                "route": case["route"], "logical_context": case["logical_context"],
                "observed_at": case["observed_at"]},
            "parser": {"id": case["profile"]["format"], "version": _PARSER_VERSION,
                       "parameters_digest": case["parameters_digest"]},
            "status": status, "fragments": list(fragments), "candidates": list(candidates),
            "diagnostics": {"codes": sorted(set(codes)), "extracted_fragments": len(fragments),
                            "candidate_count": len(candidates), "outside_text_segments": ignored,
                            "rejected_mappings": rejected, "blocked_document": int(status == "BLOCKED")},
            "flags": dict(_FLAGS)}

def _checked(value):
    # Check structural bounds BEFORE expensive validation; errors never echo content.
    try:
        walk(value)
        if len(canonical_bytes(value)) > c.MAX_ENVELOPE:
            c.fail("ENVELOPE_LIMIT")
        if not _VALIDATOR.is_valid(value):
            c.fail("EXTRACTION_SCHEMA")
    except (TypeError, OverflowError, RecursionError):
        c.fail("EXTRACTION_SCHEMA")
    return value

def _extract(case_id, extraction_id):
    _token(case_id, "CASE")
    _token(extraction_id, "EXTRACTION")
    # Unknown case, tampered corpus or unsafe IDs yield strict errors, no fabricated provenance.
    case, body = corpus._case(case_id)
    registry = Registry()
    if registry.digest != _REGISTRY_DIGEST:
        c.fail("REGISTRY_MISMATCH")
    def block(code):
        return _checked(_envelope(case_id, extraction_id, case, "BLOCKED", codes=[code]))
    codes = []
    try:
        if case["classification"] != "C0":
            return block("CLASSIFICATION_BLOCKED")
        if case["category"] != "AGGREGATE_FIXTURE":
            return block("CATEGORY_BLOCKED")
        if len(body) > c.MAX_INPUT:
            return block("INPUT_BYTE_LIMIT")
        profile = case["profile"]
        if profile["profile_version"] != "1" or (
            (profile["format"], case["media_type"]) not in {("HTML", "text/html"), ("CSV", "text/csv")}
        ):
            return block("PROFILE_MISMATCH")
        if len(case["mappings"]) > c.MAX_CANDIDATES:
            return block("CANDIDATE_LIMIT")
        try:
            text = body.decode("utf-8", errors="strict")
        except UnicodeError:
            return block("UTF8_INVALID")
        if text.startswith("\ufeff"):
            text = text[1:]
            codes.append("BOM_UTF8")
        if profile["format"] == "HTML" and profile["dialect"] is None:
            raw_fragments, ignored = extraction_html._parse(text)
        elif profile["format"] == "CSV":
            raw_fragments, ignored = extraction_csv._parse(text, profile["dialect"])
        else:
            return block("PROFILE_MISMATCH")
        if ignored:
            codes.append("OUTSIDE_TEXT_IGNORED")
        if not raw_fragments:
            if case["mappings"]:
                return block("LOCATOR_MISSING")
            return _checked(_envelope(case_id, extraction_id, case, "NO_EXTRACTABLE_CONTENT",
                                      codes=codes+["NO_CONTENT"], ignored=ignored))
        fragments = [_fragment(f, case_id, case["sha256"], case["parameters_digest"], i)
                     for i,f in enumerate(raw_fragments, 1)]
        by_position = {_key(f["locator"]): f for f in fragments}
        if len(by_position) != len(fragments):
            return block("LOCATOR_MISSING")
        candidates, rejected = [], 0
        for m in case["mappings"]:
            f = by_position.get((m["table_index"], m["row"], m["column"]))
            if f is None or f["role"] != "DATA":
                codes.append("LOCATOR_MISSING")
                rejected += 1
                continue
            candidate, error = _candidate(f, m, registry, case["sha256"])
            if error:
                codes.append(error)
                rejected += 1
            else:
                candidates.append(candidate)
        return _checked(_envelope(case_id, extraction_id, case, "PARTIAL" if rejected else "EXTRACTED",
                                   fragments, candidates, codes, ignored, rejected))
    except ContractError as exc:
        code = str(exc)
        if code in _ERROR_CODES:
            return block(code)
        raise ContractError("EXTRACTION_INVARIANT") from None

def extract_fixture(case_id, *, extraction_id):
    """Only a closed catalog ID and an extraction ID; no arbitrary paths/bytes/URLs."""
    return _extract(case_id, extraction_id)

def validate_envelope(value):
    """Strict validation by exact replay of closed C0 source; no extraction from uploaded bytes."""
    _checked(value)
    expected = _extract(value["case_id"], value["extraction_id"])
    if canonical_bytes(expected) != canonical_bytes(value):
        c.fail("EXTRACTION_REPLAY_MISMATCH")
    return True

def decode_envelope(raw):
    """Validate a serialized output, not document content. Duplicate keys/nonfinite rejected."""
    if type(raw) is not bytes or len(raw) > c.MAX_ENVELOPE:
        c.fail("ENVELOPE_LIMIT")
    try:
        value = json.loads(raw.decode("utf-8"), object_pairs_hook=unique_pairs, parse_constant=reject_constant)
    except (UnicodeError, json.JSONDecodeError, RecursionError):
        c.fail("EXTRACTION_JSON")
    validate_envelope(value)
    return value

def manifest_entry(value):
    validate_envelope(value)
    return {"extraction_id": value["extraction_id"], "case_id": value["case_id"],
            "artifact_sha256": value["source"]["artifact_sha256"], "corpus_version": value["source"]["corpus_version"],
            "parser_version": value["parser"]["version"], "result_digest": digest(value)}

def checkpoint_manifest(entries):
    """Pure comparison of manifest entries, including previous version entries. No persistence."""
    if type(entries) is not list or len(entries) > 200:
        c.fail("CHECKPOINT_LIMIT")
    seen = {}
    for entry in entries:
        if type(entry) is not dict or set(entry) != {"extraction_id","case_id","artifact_sha256","corpus_version","parser_version","result_digest"}:
            c.fail("CHECKPOINT_ENTRY")
        walk(entry)
        _token(entry["extraction_id"], "EXTRACTION")
        _token(entry["case_id"], "CASE")
        for key in ("artifact_sha256","result_digest"):
            if type(entry[key]) is not str or not re.fullmatch(r"[0-9a-f]{64}",entry[key]):
                c.fail("CHECKPOINT_ENTRY")
        for key in ("corpus_version","parser_version"):
            if type(entry[key]) is not str or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9.-]{0,63}",entry[key]):
                c.fail("CHECKPOINT_ENTRY")
        prev = seen.get(entry["extraction_id"])
        if prev is not None and prev != entry:
            c.fail("EXTRACTION_ID_CONFLICT")
        seen[entry["extraction_id"]] = dict(entry)
    ordered = [seen[key] for key in sorted(seen)]
    return {"entries": ordered, "digest": digest(ordered), "persistent": False}
