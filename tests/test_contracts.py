import copy
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from emi.contracts import Registry,ROOT,validate_bundle,digest,KINDS
from emi.security import ContractError,load_fixture,walk
class Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.registry=Registry()
        cls.original=load_fixture(ROOT/"fixtures"/"integrated.json",ROOT/"fixtures")
    def setUp(self): self.records=copy.deepcopy(self.original)
    def case(self,kind): return next(x for x in self.records if x["contract"]==f"emi.{kind}.v1-draft")
    def batch(self): return validate_bundle(self.records,self.registry)
    def reject(self,r,code):
        with self.assertRaisesRegex(ContractError,code): self.registry.validate(r)
    def bd(self,code):
        with self.assertRaisesRegex(ContractError,code): self.batch()
    def test_all_schemas(self): self.assertEqual(set(self.registry.validators),set(KINDS))
    def test_bundle_offline(self):
        with patch("socket.socket",side_effect=AssertionError("network disabled")):
            self.assertEqual(self.batch(),{"status":"STRUCTURE_OK","scientific_approval":False,"canApply":False,"records":14})
    def test_digest_stable(self): self.assertEqual(digest({"a":1,"b":2}),digest({"b":2,"a":1}))
    def test_registry_counts(self):
        self.assertEqual(self.registry.data["counts"]["tables"],45)
        self.assertEqual(self.registry.data["counts"]["fields"],665)
        self.assertEqual(self.registry.data["counts"]["metrics"],85)
        self.assertEqual(len(self.registry.data["tables"]),10)
    def test_registry_full_index(self):
        self.assertEqual(sum(map(len,self.registry.data["field_index"].values())),665)
        self.assertEqual(len(self.registry.data["catalog_keys"]),45)
        self.assertEqual(len(self.registry.data["metric_operators"]),85)
        self.assertEqual(self.registry.data["physical_header_count"],150)
    def test_date_invalid(self):
        r=self.case("evidence");r["target"]["field"]="data_consulta";r["normalized"]="2026-02-30";self.reject(r,"FIELD_DATE")
    def test_date_valid(self):
        r=self.case("evidence");r["target"]["field"]="data_consulta";r["normalized"]="2099-01-01";self.assertEqual(self.registry.validate(r),"evidence")
    def test_url_not_synthetic(self):
        r=self.case("evidence");r["target"]["field"]="fonte_url";r["normalized"]="https://example.invalid/a?token=FAKE";self.reject(r,"SYNTHETIC_URL_REQUIRED")
    def test_gate_blocked(self): self.assertEqual(self.registry.data["gates"]["PL003"],"BLOQUEADO")
    def test_unknown_contract(self):
        r=self.case("document");r["contract"]="emi.unknown";self.reject(r,"UNKNOWN_CONTRACT")
    def test_extra_field(self):
        r=self.case("document");r["candidate_name"]="SYN-PERSON";self.reject(r,"SCHEMA_INVALID")
    def test_no_apply(self):
        r=self.case("proposal");r["canApply"]=True;self.reject(r,"SCHEMA_INVALID")
    def test_no_real_classification(self):
        r=self.case("document");r["classification"]="C1";self.reject(r,"SCHEMA_INVALID")
    def test_no_external_write(self):
        r=self.case("manifest");r["external_write"]=True;self.reject(r,"SCHEMA_INVALID")
    def test_no_network(self):
        r=self.case("manifest");r["network"]=True;self.reject(r,"SCHEMA_INVALID")
    def test_no_ai(self):
        r=self.case("manifest");r["ai"]=True;self.reject(r,"SCHEMA_INVALID")
    def test_no_publication(self):
        r=self.case("manifest");r["publication"]=True;self.reject(r,"SCHEMA_INVALID")
    def test_no_actual_url(self):
        r=self.case("document");r["source"]="https://example.org/synthetic";self.reject(r,"SCHEMA_INVALID")
    def test_no_actual_id(self):
        r=self.case("document");r["document_id"]="DOC-1";self.reject(r,"SCHEMA_INVALID")
    def test_version_stale(self):
        r=self.case("manifest");r["reference"]["schema_version"]="1.0-rc9";self.reject(r,"VERSION_MISMATCH")
    def test_registry_mismatch(self):
        r=self.case("manifest");r["reference"]["registry_digest"]="a"*64;self.reject(r,"REGISTRY_MISMATCH")
    def test_unknown_field(self):
        r=self.case("evidence");r["target"]["field"]="fictional_field";self.reject(r,"UNKNOWN_FIELD")
    def test_integer_bool(self):
        r=self.case("evidence");r["normalized"]=True;self.reject(r,"SCHEMA_INVALID")
    def test_integer_float(self):
        r=self.case("evidence");r["normalized"]=3.0;self.reject(r,"FIELD_TYPE")
    def test_explicit_zero(self):
        r=self.case("evidence");r["normalized"]=0;self.assertEqual(self.registry.validate(r),"evidence")
    def test_absence(self):
        r=self.case("evidence");r["quality"]="QD02";r["normalized"]=None;r["raw"]="-";self.assertEqual(self.registry.validate(r),"evidence")
    def test_no_absence_as_zero(self):
        r=self.case("evidence");r["quality"]="QD02";r["normalized"]=0;self.reject(r,"ABSENCE_NOT_NULL")
    def test_divergence_preserved(self):
        self.assertEqual([r["normalized"] for r in self.records if r["contract"]=="emi.evidence.v1-draft"],[40,36,38])
    def test_self_relation(self):
        r=self.case("relation");r["destination_id"]=r["origin_id"];self.reject(r,"SELF_RELATION")
    def test_missing_doc(self):
        r=self.case("evidence");r["document_id"]="SYN-MISSING";self.bd("MISSING_DOCUMENT")
    def test_wrong_evidence(self):
        r=self.case("proposal");r["evidence_ids"]=["SYN-MISSING"];self.bd("EVIDENCE_LINK")
    def test_duplicate_ids(self):
        self.records.append(copy.deepcopy(self.case("document")));self.bd("DUPLICATE_ID")
    def test_reference_mismatch(self):
        self.case("proposal")["reference"]["version_id"]="SYN-OTHER";self.bd("REFERENCE_MISMATCH")
    def test_missing_proposal(self):
        self.case("batch")["proposal_ids"]=["SYN-NO"];self.bd("MISSING_PROPOSAL")
    def test_bad_receipt(self):
        self.case("receipt")["digest"]="0"*64;self.bd("RECEIPT_DIGEST")
    def test_bad_checkpoint(self):
        self.case("operational-checkpoint")["digest"]="0"*64;self.bd("CHECKPOINT_DIGEST")
    def test_not_scientific_approval(self):
        r=self.case("validation");r["scientific_approval"]=True;self.reject(r,"SCHEMA_INVALID")
    def test_missing_manifest(self):
        self.records.remove(self.case("manifest"));self.bd("MANIFEST_REQUIRED")
    def test_no_formula(self):
        r=self.case("evidence");r["raw"]=" =1+2";self.reject(r,"FORMULA_LIKE_TEXT")
    def test_no_credential(self):
        r=self.case("evidence");r["raw"]="Bearer FAKE";self.reject(r,"SENSITIVE_PATTERN")
    def test_no_control(self):
        with self.assertRaisesRegex(ContractError,"TEXT_LIMIT_OR_CONTROL"): walk("x\n")
    def test_depth(self):
        v=[]
        for _ in range(20): v=[v]
        with self.assertRaisesRegex(ContractError,"INPUT_LIMIT"): walk(v)
    def test_nonfinite(self):
        with self.assertRaisesRegex(ContractError,"NON_FINITE"): walk(float("inf"))
    def test_duplicate_json_key(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/"test.json";p.write_text('{"x":1,"x":2}')
            with self.assertRaisesRegex(ContractError,"DUPLICATE_JSON_KEY"): load_fixture(p,tmp)
    def test_size_limit(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/"test.json";p.write_text(" "*150001)
            with self.assertRaisesRegex(ContractError,"INPUT_LIMIT"): load_fixture(p,tmp)
    def test_path_escape(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaisesRegex(ContractError,"UNSAFE_PATH"): load_fixture(ROOT/"fixtures"/"integrated.json",tmp)
    def test_symlink(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/"test.json";p.symlink_to(ROOT/"fixtures"/"integrated.json")
            with self.assertRaisesRegex(ContractError,"UNSAFE_PATH"): load_fixture(p,tmp)
if __name__=="__main__": unittest.main()
