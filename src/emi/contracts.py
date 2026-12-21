"""Portable structural checks only; scientific admissibility belongs to IMP-02."""
import hashlib
import json
import re
from datetime import date
from pathlib import Path
from jsonschema import Draft202012Validator, FormatChecker
from .security import ContractError, walk
ROOT=Path(__file__).resolve().parents[2]
KINDS=("reference","manifest","document","relation","evidence","proposal","validation","batch","receipt","checkpoint")
def canonical_bytes(value):
    # Reuses TMO-008 monitor canonicalization for the integral JSON subset.
    return json.dumps(value,sort_keys=True,ensure_ascii=True,separators=(",",":"),allow_nan=False).encode("utf-8")
def digest(value): return hashlib.sha256(canonical_bytes(value)).hexdigest()
class Registry:
    def __init__(self, root=ROOT/"contracts"):
        self.root=Path(root)
        self.data=json.loads((self.root/"reference-registry.json").read_text())
        self.digest=digest(self.data)
        counts=self.data["counts"]
        if len(self.data["catalog_keys"])!=counts["tables"] or sum(map(len,self.data["field_index"].values()))!=counts["fields"] or len(self.data["metric_operators"])!=counts["metrics"]: raise ContractError("REGISTRY_COUNT")
        if set(self.data["catalog_keys"])!=set(self.data["field_index"]) or any(len(fields)!=len(set(fields)) for fields in self.data["field_index"].values()): raise ContractError("REGISTRY_INDEX")
        for table, info in self.data["tables"].items():
            if set(f["name"] for f in info["fields"])!=set(self.data["field_index"][table]) or info["key"]!=self.data["catalog_keys"][table]: raise ContractError("REGISTRY_HEADER")
        self.validators={}
        for kind in KINDS:
            schema=json.loads((self.root/f"{kind}.schema.json").read_text())
            Draft202012Validator.check_schema(schema)
            self.validators[kind]=Draft202012Validator(schema,format_checker=FormatChecker())
    def field(self,target):
        table=self.data["tables"].get(target["table"],{})
        for f in table.get("fields",[]):
            if f["name"]==target["field"]: return f
        raise ContractError("UNKNOWN_FIELD")
    def validate(self, record):
        walk(record)
        if not isinstance(record,dict): raise ContractError("INVALID_RECORD")
        candidates=[k for k in KINDS if record.get("contract")==("emi.operational-checkpoint.v1-draft" if k=="checkpoint" else f"emi.{k}.v1-draft")]
        if not candidates: raise ContractError("UNKNOWN_CONTRACT")
        kind=candidates[0]
        if not self.validators[kind].is_valid(record): raise ContractError("SCHEMA_INVALID")
        if "reference" in record:
            ref=record["reference"]
            if ref["registry_digest"]!=self.digest: raise ContractError("REGISTRY_MISMATCH")
            if ref["schema_version"]!=self.data["reference"]["schema_version"] or ref["content_version"]!=self.data["reference"]["content_version"]: raise ContractError("VERSION_MISMATCH")
        if "target" in record:
            f=self.field(record["target"])
            values=[record["normalized"]] if kind=="evidence" else [record["before"],record["after"]]
            for value in values:
                if value is None: continue
                if f["type"]=="inteiro" and type(value) is not int: raise ContractError("FIELD_TYPE")
                if f["type"]=="numero" and type(value) not in (int,float): raise ContractError("FIELD_TYPE")
                if f["type"] in ("texto","identificador","url","data") and not isinstance(value,str): raise ContractError("FIELD_TYPE")
                if f["type"]=="identificador" and not re.fullmatch(r"SYN-[A-Z0-9][A-Z0-9-]{0,63}",value): raise ContractError("SYNTHETIC_ID_REQUIRED")
                if f["type"]=="url" and not re.fullmatch(r"https://example\.invalid/[a-zA-Z0-9/_-]{1,100}",value): raise ContractError("SYNTHETIC_URL_REQUIRED")
                if f["type"]=="data":
                    try:
                        if date.fromisoformat(value).isoformat()!=value: raise ValueError()
                    except ValueError as exc: raise ContractError("FIELD_DATE") from exc
        if kind=="relation" and record["origin_id"]==record["destination_id"]: raise ContractError("SELF_RELATION")
        if kind=="evidence" and record["quality"] in ("QD02","QD03","QD04","QD05","QD12") and record["normalized"] is not None: raise ContractError("ABSENCE_NOT_NULL")
        return kind
def validate_bundle(records, registry):
    if not isinstance(records,list) or not 1<=len(records)<=250: raise ContractError("BUNDLE_LIMIT")
    by_kind={k:{} for k in KINDS}
    ids=set()
    for record in records:
        k=registry.validate(record)
        if k=="reference": key="reference"
        else: key=record[{"manifest":"run_id","document":"document_id","relation":"relation_id","evidence":"evidence_id","proposal":"proposal_id","validation":"validation_id","batch":"batch_id","receipt":"receipt_id","checkpoint":"checkpoint_id"}[k]]
        if key in ids: raise ContractError("DUPLICATE_ID")
        ids.add(key);by_kind[k][key]=record
    if len(by_kind["manifest"])!=1: raise ContractError("MANIFEST_REQUIRED")
    manifest=next(iter(by_kind["manifest"].values()))
    for r in records:
        if "reference" in r and r["reference"]!=manifest["reference"]: raise ContractError("REFERENCE_MISMATCH")
    for r in by_kind["relation"].values():
        if not all(r[k] in by_kind["document"] for k in ("origin_id","destination_id")): raise ContractError("MISSING_DOCUMENT")
    for r in by_kind["evidence"].values():
        if r["document_id"] not in by_kind["document"]: raise ContractError("MISSING_DOCUMENT")
    for r in by_kind["proposal"].values():
        for i in r["evidence_ids"]:
            e=by_kind["evidence"].get(i)
            if e is None or e["target"]!=r["target"]: raise ContractError("EVIDENCE_LINK")
    for r in by_kind["validation"].values():
        if r["subject_id"] not in ids: raise ContractError("MISSING_SUBJECT")
    for r in by_kind["batch"].values():
        if not all(i in by_kind["proposal"] for i in r["proposal_ids"]): raise ContractError("MISSING_PROPOSAL")
    for r in by_kind["receipt"].values():
        if r["batch_id"] not in by_kind["batch"]: raise ContractError("MISSING_BATCH")
        if r["digest"]!=digest(by_kind["batch"][r["batch_id"]]): raise ContractError("RECEIPT_DIGEST")
    for r in by_kind["checkpoint"].values():
        if r["run_id"]!=manifest["run_id"]: raise ContractError("MISSING_RUN")
        if r["digest"]!=digest([x for x in records if x["contract"]!="emi.operational-checkpoint.v1-draft"]): raise ContractError("CHECKPOINT_DIGEST")
    return {"status":"STRUCTURE_OK","scientific_approval":False,"canApply":False,"records":len(records)}
