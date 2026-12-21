"""Independent expectations for the 28 IMP-012 scenarios; no empirical inputs."""
import copy
import hashlib
import inspect
import json
import unittest
from pathlib import Path
from unittest.mock import patch
from emi import extraction as ex
from emi import extraction_corpus as co
from emi import extraction_html as html
from emi.contracts import canonical_bytes, digest, Registry, KINDS
from emi.security import ContractError
from emi.document_identity import registry_hash
from emi.storage import CURRENT
from emi.scientific import evaluate

ROOT = Path(__file__).resolve().parents[1]

def run(case, ident=None):
    return ex.extract_fixture("SYN-CASE-"+case, extraction_id=ident or "SYN-EXTRACTION-"+case)

class ExtractionTests(unittest.TestCase):
    def check(self, case, status, count, candidates, codes=()):
        r=run(case)
        self.assertEqual(r["status"],status)
        self.assertEqual(len(r["fragments"]),count)
        self.assertEqual(len(r["candidates"]),candidates)
        self.assertEqual(r["diagnostics"]["codes"],sorted(codes))
        self.assertEqual(r["diagnostics"]["extracted_fragments"],count)
        self.assertEqual(r["diagnostics"]["candidate_count"],candidates)
        self.assertEqual(r["diagnostics"]["blocked_document"],int(status=="BLOCKED"))
        self.assertEqual(r["flags"],{"synthetic":True,"classification":"C0","canApply":False,
            "scientific_approval":False,"publicReleaseAuthorized":False,"scientific_write":False,
            "network_requests":0,"human_review_required":True})
        self.assertTrue(ex.validate_envelope(r))
        for item in r["candidates"]:
            self.assertEqual(item["quality"],"QD06")
            self.assertIsNone(item["document_level"])
        return r

    def test_x01_html_table(self):
        r=self.check("HTML-BASIC","EXTRACTED",6,2)
        self.assertEqual([f["raw"] for f in r["fragments"]],["Curso","Vagas","SYN-CURSO-A","7","SYN-CURSO-B","0"])
        self.assertEqual([(f["locator"]["table"],f["locator"]["row"],f["locator"]["column"]) for f in r["fragments"]],
                         [(1,1,1),(1,1,2),(1,2,1),(1,2,2),(1,3,1),(1,3,2)])
        expected="<table><tr><th>Curso</th><th>Vagas</th></tr><tr><td>SYN-CURSO-A</td><td>7</td></tr><tr><td>SYN-CURSO-B</td><td>0</td></tr></table>"
        for f,cell in zip(r["fragments"],["<th>Curso</th>","<th>Vagas</th>","<td>SYN-CURSO-A</td>","<td>7</td>","<td>SYN-CURSO-B</td>","<td>0</td>"]):
            l=f["locator"]; self.assertEqual(expected[l["char_start"]:l["char_end"]],cell)
        self.assertEqual(r["source"]["artifact_sha256"],hashlib.sha256(expected.encode()).hexdigest())
        self.assertEqual([x["typed_candidate"] for x in r["candidates"]],[7,0])
        self.assertEqual([x["target"]["record_id"] for x in r["candidates"]],["SYN-ALVO-2","SYN-ALVO-3"])
        self.assertEqual([x["fragment_id"] for x in r["candidates"]],[r["fragments"][3]["fragment_id"],r["fragments"][5]["fragment_id"]])

    def test_x02_csv_equivalent(self):
        r=self.check("CSV-BASIC","EXTRACTED",6,2)
        h=run("HTML-BASIC")
        self.assertEqual([x["raw"] for x in r["fragments"]],[x["raw"] for x in h["fragments"]])
        self.assertNotEqual(r["source"]["artifact_sha256"],h["source"]["artifact_sha256"])
        self.assertEqual([x["typed_candidate"] for x in r["candidates"]],[7,0])
        for i,f in enumerate(r["fragments"]):
            self.assertEqual(f["locator"],{"kind":"CSV","record":i//2+1,"line_start":i//2+1,
                "line_end":i//2+1,"column":i%2+1,"header":("Curso","Vagas")[i%2]})

    def test_x03_semicolon(self):
        r=self.check("CSV-SEMICOLON","EXTRACTED",4,0)
        self.assertEqual(r["fragments"][2]["raw"],"SYN;CURSO")
        self.assertEqual(r["fragments"][2]["locator"]["column"],1)

    def test_x04_a_quotes(self):
        r=self.check("CSV-QUOTE","EXTRACTED",4,0)
        self.assertEqual(r["fragments"][2]["raw"],'SYN-"A"')
        self.assertEqual(r["fragments"][2]["locator"],{"kind":"CSV","record":2,"line_start":2,"line_end":2,"column":1,"header":"Curso"})

    def test_x04_b_multiline_blocks(self):
        r=self.check("CSV-MULTILINE","BLOCKED",0,0,["TEXT_LIMIT_OR_CONTROL"])
        self.assertNotIn("SYN-CURSO",canonical_bytes(r).decode())

    def test_x05_entity_unicode(self):
        r=self.check("HTML-ENTITY","EXTRACTED",2,0)
        body="<table><tr><th>Curso</th></tr><tr><td>Formação &amp; Arte</td></tr></table>"
        f=r["fragments"][1];self.assertEqual(f["raw"],"Formação & Arte")
        self.assertEqual(body[f["locator"]["char_start"]:f["locator"]["char_end"]],"<td>Formação &amp; Arte</td>")
        self.assertEqual(r["source"]["artifact_sha256"],hashlib.sha256(body.encode("utf-8")).hexdigest())

    def test_x06_bom(self):
        r=self.check("CSV-BOM","EXTRACTED",6,2,["BOM_UTF8"])
        self.assertEqual(r["fragments"][0]["raw"],"Curso")
        self.assertEqual(r["source"]["artifact_sha256"],hashlib.sha256(b"\xef\xbb\xbfCurso,Vagas\nSYN-CURSO-A,7\nSYN-CURSO-B,0\n").hexdigest())

    def test_x10_multiple_tables(self):
        r=self.check("HTML-MULTI","EXTRACTED",2,0)
        self.assertEqual([x["locator"]["table"] for x in r["fragments"]],[1,2])
        self.assertEqual([x["raw"] for x in r["fragments"]],["7","8"])
        self.assertEqual(r["fragments"][1]["locator"]["char_start"],"<table><tr><td>7</td></tr></table>\n<table><tr>".__len__())

    def test_x12_no_table(self):
        r=self.check("HTML-NO-TABLE","NO_EXTRACTABLE_CONTENT",0,0,["NO_CONTENT","OUTSIDE_TEXT_IGNORED"])
        self.assertEqual(r["diagnostics"]["outside_text_segments"],1)
        self.assertNotIn("SYN-TEXTO",canonical_bytes(r).decode())

    def test_x13_absence_dash_zero(self):
        r=self.check("CSV-NULLS","EXTRACTED",8,3)
        self.assertEqual([x["raw"] for x in r["candidates"]],["","-","0"])
        self.assertEqual([x["typed_candidate"] for x in r["candidates"]],[None,None,0])
        self.assertEqual([x["reason"] for x in r["candidates"]],["EMPTY_LITERAL","DASH_LITERAL","TYPED_PENDING"])
        self.assertIs(type(r["candidates"][-1]["typed_candidate"]),int)

    def test_x14_ambiguous(self):
        r=self.check("CSV-AMBIG","EXTRACTED",8,3)
        self.assertEqual([x["raw"] for x in r["candidates"]],["80%","2.5","07"])
        self.assertEqual([x["typed_candidate"] for x in r["candidates"]],[None,None,None])
        self.assertEqual([x["reason"] for x in r["candidates"]],["UNPARSED_LITERAL"]*3)

    def test_x15_b_out_of_domain(self):
        r=self.check("CSV-BIG","PARTIAL",4,0,["FIELD_DOMAIN"])
        self.assertEqual(r["fragments"][-1]["raw"],"1000000001")

    def test_x16_targets(self):
        for case,code in [("CSV-TARGET","UNKNOWN_FIELD"),("CSV-TARGET-OUTSIDE","UNKNOWN_FIELD"),("CSV-TARGET-TYPE","FIELD_TYPE")]:
            with self.subTest(case=case):
                r=self.check(case,"PARTIAL",4,0,[code])
                self.assertEqual(r["fragments"][-1]["raw"],"7")
                self.assertEqual(r["diagnostics"]["rejected_mappings"],1)

    def test_x17_same_bytes_distinct_contexts(self):
        a,b=run("CSV-BASIC"),run("CSV-MIRROR")
        self.assertEqual(a["source"]["artifact_sha256"],b["source"]["artifact_sha256"])
        self.assertNotEqual(a["source"]["route"],b["source"]["route"])
        self.assertNotEqual(a["source"]["logical_context"],b["source"]["logical_context"])
        self.assertNotEqual(a["fragments"][0]["fragment_id"],b["fragments"][0]["fragment_id"])
        self.assertEqual(len(ex.checkpoint_manifest([ex.manifest_entry(a),ex.manifest_entry(b)])["entries"]),2)

    def test_x18_unknown_case(self):
        with self.assertRaisesRegex(ContractError,"UNKNOWN_CASE"):
            run("NONEXISTENT")

    def test_x18_unsafe_id_and_closed_signature(self):
        self.assertEqual(list(inspect.signature(ex.extract_fixture).parameters),["case_id","extraction_id"])
        for bad in ("../fixture","https://example.invalid/x","SYN-CASE-CSV-BASIC","SYN-EXTRACTION-"+("A"*60)):
            with self.subTest(value=bad), self.assertRaisesRegex(ContractError,"EXTRACTION_ID"):
                run("CSV-BASIC",bad)
        with self.assertRaises(TypeError):
            ex.extract_fixture("SYN-CASE-CSV-BASIC",extraction_id="SYN-EXTRACTION-A",body=b"7")

    def test_x18_manifest_tamper(self):
        with patch.object(co,"_read_manifest_bytes",return_value=b"{}"):
            with self.assertRaisesRegex(ContractError,"CORPUS_MANIFEST"):
                run("CSV-BASIC")

    def test_x18_body_tamper(self):
        with patch.object(co,"_BODIES",{**co._BODIES,"SYN-CASE-CSV-BASIC":b"altered"}):
            with self.assertRaisesRegex(ContractError,"CORPUS_HASH"):
                run("CSV-BASIC")

    def test_x18_parameters_tamper(self):
        cases=co._catalog()
        cases["SYN-CASE-CSV-BASIC"]["profile"]["dialect"]=";"
        with patch.object(co,"_catalog",return_value=cases):
            with self.assertRaisesRegex(ContractError,"CORPUS_PROFILE"):
                run("CSV-BASIC")

    def test_x19_control_depth(self):
        obj=None
        for _ in range(18):obj=[obj]
        with self.assertRaisesRegex(ContractError,"INPUT_LIMIT"):
            ex.validate_envelope(obj)

    def test_x19_control_nodes(self):
        with self.assertRaisesRegex(ContractError,"INPUT_LIMIT"):
            ex.validate_envelope([None]*10001)

    def test_x21_blocks_before_parsers(self):
        with patch.object(ex.extraction_csv,"_parse",side_effect=AssertionError("unexpected parser call")), \
             patch.object(ex.extraction_html,"_parse",side_effect=AssertionError("unexpected parser call")):
            self.check("BLOCK-CLASS","BLOCKED",0,0,["CLASSIFICATION_BLOCKED"])
            self.check("BLOCK-CATEGORY","BLOCKED",0,0,["CATEGORY_BLOCKED"])

    def test_x22_schema_extra(self):
        r=run("CSV-BASIC");r["extra"]="SYN-X"
        with self.assertRaisesRegex(ContractError,"EXTRACTION_SCHEMA"):
            ex.validate_envelope(r)

    def test_x22_duplicate_and_nonfinite_json(self):
        for payload,code in [(b'{"x":1,"x":2}',"DUPLICATE_JSON_KEY"),(b'{"x":NaN}',"NON_FINITE")]:
            with self.subTest(code=code),self.assertRaisesRegex(ContractError,code):
                ex.decode_envelope(payload)

    def test_x22_altered_enum_flags_and_types(self):
        for key,value in (("canApply",True),("network_requests",1),("classification","C1"),("scientific_approval",True),("scientific_write",True),("publicReleaseAuthorized",True)):
            r=run("CSV-BASIC");r["flags"][key]=value
            with self.subTest(key=key),self.assertRaisesRegex(ContractError,"EXTRACTION_SCHEMA"):
                ex.validate_envelope(r)
        r=run("CSV-BASIC");r["status"]="APPROVED"
        with self.assertRaisesRegex(ContractError,"EXTRACTION_SCHEMA"):ex.validate_envelope(r)
        r=run("CSV-BASIC");r["candidates"][0]["typed_candidate"]=True
        with self.assertRaisesRegex(ContractError,"EXTRACTION_SCHEMA"):ex.validate_envelope(r)

    def test_x22_valid_shape_bad_provenance(self):
        for mutation in ("hash","locator","literal","source","candidate","counts"):
            r=run("CSV-BASIC")
            if mutation=="hash":r["fragments"][2]["digest"]="0"*64
            elif mutation=="locator":r["fragments"][2]["locator"]["line_start"]=1
            elif mutation=="literal":r["fragments"][2]["raw"]="SYN-CHANGED"
            elif mutation=="source":r["source"]["logical_context"]="SYN-CONTEXT-CHANGED"
            elif mutation=="candidate":r["candidates"][0]["typed_candidate"]=8
            else:r["diagnostics"]["candidate_count"]=1
            with self.subTest(mutation=mutation),self.assertRaisesRegex(ContractError,"EXTRACTION_REPLAY_MISMATCH"):
                ex.validate_envelope(r)

    def test_x23_repeat_replay(self):
        a=run("CSV-BASIC");b=run("CSV-BASIC")
        self.assertEqual(canonical_bytes(a),canonical_bytes(b))
        self.assertEqual(digest(a),digest(b))
        self.assertEqual(ex.decode_envelope(canonical_bytes(a)),a)
        self.assertEqual(len(ex.checkpoint_manifest([ex.manifest_entry(a),ex.manifest_entry(b)])["entries"]),1)

    def test_x24_observed_legacy_registry_schema(self):
        self.assertEqual(registry_hash(),"bdf96ea608600c1f10cd669f637ebc94c1c3a3e68d5be0db7e26e407de2b473e")
        self.assertEqual(CURRENT,5)
        legacy=json.loads((ROOT/"docs/imp06-readback.json").read_text())
        self.assertEqual(legacy["readback"]["storage"]["schema"],5)
        self.assertTrue(legacy["backup_equal"])

    def test_x25_preserved_scientific_gates(self):
        r=Registry()
        self.assertEqual(r.digest,"41c3bd7e8473a8bdb74c970409436cce19af873428e50a33166d4f45486dc0d5")
        self.assertEqual(len(KINDS),10);self.assertNotIn("extraction",KINDS)
        self.assertEqual(r.data["gates"]["PL003"],"BLOQUEADO")
        self.assertEqual(r.data["gates"]["PL012"],"PENDENTE")
        cat=json.loads((ROOT/"contracts/scientific-metrics.json").read_text())
        cases=json.loads((ROOT/"fixtures/scientific_cases.json").read_text())
        for mid in ["MT001","MT026","MT027","MT028","MT029","MT030"]:
            req=next(c["request"] for c in cases if c["request"].get("metric")==mid and c["expected"]["status"]=="BLOCKED")
            out=evaluate(req,cat)
            self.assertEqual(out["status"],"BLOCKED")
            self.assertFalse(out["canApply"])

    def test_x26_no_unit_correction(self):
        r=run("HTML-BASIC")
        self.assertEqual(r["candidates"][0]["target"]["field"],"quantidade_vagas")
        self.assertEqual(r["candidates"][0]["typed_candidate"],7)
        self.assertEqual(r["candidates"][0]["quality"],"QD06")
        self.assertFalse(r["flags"]["scientific_approval"])
        cat=json.loads((ROOT/"contracts/scientific-metrics.json").read_text())
        self.assertIn("MT001",cat["unit_conflicts"])

    def test_x27_partial_locator(self):
        r=self.check("LOC-PARTIAL","PARTIAL",4,1,["LOCATOR_MISSING"])
        self.assertEqual(r["diagnostics"]["rejected_mappings"],1)
        self.assertEqual(r["candidates"][0]["fragment_id"],r["fragments"][3]["fragment_id"])

    def test_x28_conflict(self):
        a=ex.manifest_entry(run("CSV-BASIC","SYN-EXTRACTION-SAME"))
        b=ex.manifest_entry(run("CSV-MIRROR","SYN-EXTRACTION-SAME"))
        with self.assertRaisesRegex(ContractError,"EXTRACTION_ID_CONFLICT"):ex.checkpoint_manifest([a,b])
        for change in ({"parser_version":"2.0.0"},{"corpus_version":"C0-EXTRACTION-2"},{"result_digest":"1"*64}):
            with self.subTest(change=change),self.assertRaisesRegex(ContractError,"EXTRACTION_ID_CONFLICT"):
                ex.checkpoint_manifest([a,{**a,**change}])
        self.assertFalse(ex.checkpoint_manifest([a])["persistent"])

    def test_csv_crlf(self):
        r=self.check("CSV-CRLF","EXTRACTED",4,0)
        self.assertEqual(r["fragments"][3]["locator"]["line_start"],2)
        self.assertEqual(r["fragments"][3]["raw"],"7")

    def test_csv_empty(self):
        self.check("CSV-EMPTY","NO_EXTRACTABLE_CONTENT",0,0,["NO_CONTENT"])

    def test_html_no_inferred_header(self):
        r=self.check("HTML-NO-HEADER","EXTRACTED",2,0)
        self.assertEqual([f["role"] for f in r["fragments"]],["DATA","DATA"])

    def test_html_full_layout(self):
        r=self.check("HTML-LAYOUT","EXTRACTED",2,0,["OUTSIDE_TEXT_IGNORED"])
        self.assertEqual([f["raw"] for f in r["fragments"]],["Vagas","7"])
        self.assertEqual([f["role"] for f in r["fragments"]],["HEADER","DATA"])

    def test_limit_boundaries(self):
        self.check("CSV-BOUNDARY","EXTRACTED",20,0)
        self.assertEqual(len(self.check("CSV-TEXT-BOUNDARY","EXTRACTED",2,0)["fragments"][-1]["raw"]),512)
        self.assertEqual(self.check("CSV-COUNT-BOUNDARY","EXTRACTED",2,1)["candidates"][0]["typed_candidate"],1000000000)

    def test_no_socket(self):
        with patch("socket.socket",side_effect=AssertionError("no socket")),patch("socket.getaddrinfo",side_effect=AssertionError("no DNS")):
            run("HTML-BASIC");run("CSV-BASIC")

    def test_html_malformed_closing(self):
        with self.assertRaisesRegex(ContractError,"HTML_STRUCTURE"):
            html._parse("<table><tr><td>7</td></tr junk></table>")

    def test_complete_catalog(self):
        for key in sorted(co._catalog()):
            with self.subTest(case=key):
                r=run(key.removeprefix("SYN-CASE-"))
                self.assertTrue(ex.validate_envelope(r))
                self.assertEqual(r["source"]["artifact_sha256"],hashlib.sha256(co._BODIES[key]).hexdigest())
                self.assertLessEqual(len(canonical_bytes(r)),150000)

# One unittest per negative fixture, with independent expected diagnostic code.
NEGATIVES = {
    "x07_utf8":("CSV-INVALID","UTF8_INVALID"),
    "x08_short":("CSV-SHORT","CSV_STRUCTURE"),"x08_long":("CSV-LONG","CSV_STRUCTURE"),
    "x09_quote":("CSV-BAD-QUOTE","CSV_QUOTING"),"x09_bare_quote":("CSV-BARE-QUOTE","CSV_QUOTING"),
    "x11_nested":("HTML-NESTED","HTML_STRUCTURE"),"x11_rowspan":("HTML-SPAN","HTML_FORBIDDEN"),
    "x11_colspan":("HTML-COLSPAN","HTML_FORBIDDEN"),"x11_multi_header":("HTML-HEADER","HTML_STRUCTURE"),
    "x15_negative":("CSV-NEG","FORMULA_LIKE_TEXT"),
    "x18_media":("CSV-MEDIA","PROFILE_MISMATCH"),
    "x19_bytes":("LIMIT-BYTES","INPUT_BYTE_LIMIT"),"x19_rows":("LIMIT-ROWS","ROW_LIMIT"),
    "x19_cols":("LIMIT-COLS","COLUMN_LIMIT"),"x19_fragments":("LIMIT-FRAG","FRAGMENT_LIMIT"),
    "x19_candidates":("LIMIT-CAND","CANDIDATE_LIMIT"),"x19_text":("LIMIT-TEXT","LITERAL_LIMIT"),
    "x19_json":("LIMIT-JSON","ENVELOPE_LIMIT"),
    "x20_script":("HTML-SCRIPT","HTML_FORBIDDEN"),"x20_iframe":("HTML-IFRAME","HTML_FORBIDDEN"),
    "x20_link":("HTML-LINK","HTML_FORBIDDEN"),"x20_attr":("HTML-ATTR","HTML_FORBIDDEN"),
    "x20_formula":("CSV-FORMULA","FORMULA_LIKE_TEXT"),"x20_style":("HTML-STYLE","HTML_FORBIDDEN"),
    "x27_blocked":("LOC-BLOCKED","LOCATOR_MISSING"),
    "html_broken":("HTML-BROKEN","HTML_STRUCTURE"),"html_comment":("HTML-COMMENT","HTML_FORBIDDEN"),
    "html_bad_markup":("HTML-BAD-MARKUP","HTML_STRUCTURE"),"csv_dup_header":("CSV-DUP-HEADER","CSV_STRUCTURE"),
}
def negative(case,code):
    def test(self):self.check(case,"BLOCKED",0,0,[code])
    return test
for key,(case,code) in NEGATIVES.items():
    setattr(ExtractionTests,"test_"+key,negative(case,code))
