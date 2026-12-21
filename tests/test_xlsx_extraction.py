"""Independent C0 expectations and rejection tests for IMP-014."""
import copy,hashlib,inspect,json,runpy,struct,unittest
from pathlib import Path
from unittest.mock import patch
from emi import extraction_xlsx as ex,xlsx_corpus as co,xlsx_profile as pr
from emi.contracts import Registry,canonical_bytes
from emi.security import ContractError
from emi.storage import CURRENT
ROOT=Path(__file__).resolve().parents[1]

def run(case,eid=None):
    return ex.extract_xlsx_fixture("SYN-XLSX-"+case,extraction_id=eid or "SYN-EXTRACTION-XLSX-"+case)
def body(case="BASIC"):
    return co._case("SYN-XLSX-"+case)[1]
def frag(r,address,sheet=1):
    return next(f for f in r["fragments"] if f["locator"]["cell"]==address and f["locator"]["sheet_index"]==sheet)

class XLSXTests(unittest.TestCase):
    def check(self,case,status,sheets,cells,merges=0,codes=()):
        r=run(case)
        self.assertEqual((r["status"],len(r["sheets"]),len(r["fragments"])),(status,sheets,cells))
        self.assertEqual(r["diagnostics"]["codes"],sorted(codes))
        self.assertEqual(r["diagnostics"]["merge_count"],merges)
        self.assertEqual(r["diagnostics"]["cell_count"],cells)
        self.assertEqual(r["diagnostics"]["sheet_count"],sheets)
        self.assertEqual(r["diagnostics"]["blocked_document"],int(status=="BLOCKED"))
        self.assertEqual(r["diagnostics"]["blank_count"],sum(f["type"]=="BLANK" for f in r["fragments"]))
        self.assertEqual(r["candidates"],[])
        self.assertEqual(r["flags"],{"synthetic":True,"classification":"C0","canApply":False,"scientific_approval":False,
              "publicReleaseAuthorized":False,"scientific_write":False,"network_requests":0,"human_review_required":True,"ocr_performed":False,
              "formula_evaluated":False,"external_links_followed":0})
        self.assertEqual(r["reference"]["registry_digest"],Registry().digest)
        self.assertEqual(r["source"]["artifact_sha256"],hashlib.sha256(body(case)).hexdigest())
        self.assertEqual(r["source"]["bytes"],len(body(case)))
        self.assertEqual([s["sheet_index"] for s in r["sheets"]],list(range(1,sheets+1)))
        self.assertEqual(len({f["fragment_id"] for f in r["fragments"]}),cells)
        keys=[tuple(f["locator"][k] for k in ("sheet_index","row","column")) for f in r["fragments"]]
        self.assertEqual(keys,sorted(set(keys)))
        for s in r["sheets"]:
            fs=[f for f in r["fragments"] if f["locator"]["sheet_index"]==s["sheet_index"]]
            self.assertEqual(len(fs),s["cell_count"])
            for f in fs:
                self.assertEqual((f["locator"]["sheet_id"],f["locator"]["sheet_name"],f["locator"]["part"]),
                                 (s["sheet_id"],s["name"],s["part"]))
        self.assertTrue(ex.validate_xlsx_envelope(r))
        return r
    def test_basic_address(self):
        r=self.check("BASIC","EXTRACTED",1,2)
        self.assertEqual(frag(r,"A1")["locator"],{"kind":"XLSX","sheet_index":1,"sheet_id":1,"sheet_name":"SYN-A",
          "part":"xl/worksheets/sheet1.xml","cell":"A1","row":1,"column":1,"shared_index":None,"merge_role":"NONE","merge_range":None})
        self.assertEqual(frag(r,"A1")["literal"],"SYN-CURSO")
        self.assertEqual(frag(r,"B1")["literal"],{"sign":"NONE","magnitude":"7"})
    def test_types_lexemes(self):
        r=self.check("TYPES","EXTRACTED",1,11)
        expected=[("TEXT","0007"),("NUMBER",{"sign":"NONE","magnitude":"0.00"}),
                  ("NUMBER",{"sign":"MINUS","magnitude":"12.3400"}),("NUMBER",{"sign":"PLUS","magnitude":"2.00E-2"}),
                  ("BOOLEAN","1"),("BOOLEAN","0"),("ERROR","#N/A"),("DATE","2024-02-29"),("BLANK",None),
                  ("TEXT",""),("NUMBER",{"sign":"NONE","magnitude":"45351"})]
        self.assertEqual([(f["type"],f["literal"]) for f in r["fragments"]],expected)
        self.assertEqual([f["ooxml_type"] for f in r["fragments"]],["inlineStr","n","n","n","b","b","e","d","n","inlineStr","n"])
    def test_multi_sheet_visibility_identity(self):
        r=self.check("MULTISHEET","EXTRACTED",3,2)
        self.assertEqual([(s["name"],s["visibility"],s["cell_count"]) for s in r["sheets"]],
                         [("SYN-Público","visible",1),("SYN-OCULTO","hidden",1),("SYN-RESTRITO","veryHidden",0)])
        self.assertEqual(frag(r,"B2")["literal"],"Formação & Arte")
        self.assertEqual(frag(r,"A1",2)["literal"],{"sign":"NONE","magnitude":"9"})
    def test_merge_no_fill(self):
        r=self.check("MERGED","EXTRACTED",1,3,1)
        self.assertEqual(r["sheets"][0]["merges"],[{"range":"A1:C2","anchor":"A1","end":"C2","top":1,"left":1,"bottom":2,"right":3}])
        self.assertEqual([(f["locator"]["cell"],f["locator"]["merge_role"],f["locator"]["merge_range"]) for f in r["fragments"]],
                         [("A1","ANCHOR","A1:C2"),("B1","COVERED","A1:C2"),("D3","NONE",None)])
        self.assertEqual(frag(r,"B1")["type"],"BLANK")
        self.assertIsNone(frag(r,"B1")["literal"])
        self.assertEqual(frag(r,"D3")["literal"],{"sign":"NONE","magnitude":"0"})
    def test_absent_merge_anchor(self):
        r=self.check("MERGE-ABSENT-ANCHOR","EXTRACTED",1,1,1)
        self.assertEqual(r["sheets"][0]["merges"][0]["anchor"],"A1")
        self.assertEqual([f["locator"]["cell"] for f in r["fragments"]],["C3"])
    def test_shared_strings(self):
        r=self.check("SHARED","EXTRACTED",1,3)
        self.assertEqual([(f["literal"],f["locator"]["shared_index"]) for f in r["fragments"]],
                         [("Formação",0),(" SYN ",1),("Formação",0)])
    def test_empty_sheet_retained(self):
        r=self.check("EMPTY","NO_EXTRACTABLE_CONTENT",1,0)
        self.assertEqual(r["sheets"][0]["cell_count"],0)
    def test_explicit_blank_vs_absent(self):
        r=self.check("BLANK","EXTRACTED",1,1)
        self.assertEqual(frag(r,"B1")["type"],"BLANK");self.assertIsNone(frag(r,"B1")["literal"])
    def test_literality(self):
        r=self.check("LITERAL","EXTRACTED",1,3)
        self.assertEqual([f["literal"] for f in r["fragments"]],["  SYN  ","-","A & B"])
    def test_grid_bound(self):
        r=self.check("GRID-BOUNDARY","EXTRACTED",1,1)
        self.assertEqual((r["fragments"][0]["locator"]["row"],r["fragments"][0]["locator"]["column"]),(100,32))
    def test_literal_bound(self):
        self.assertEqual(self.check("TEXT-BOUNDARY","EXTRACTED",1,1)["fragments"][0]["literal"],"A"*512)
    def test_mirror_separate_context(self):
        a=run("BASIC");b=self.check("MIRROR","EXTRACTED",1,2)
        self.assertEqual(a["source"]["artifact_sha256"],b["source"]["artifact_sha256"])
        self.assertNotEqual(a["source"]["route"],b["source"]["route"])
        self.assertNotEqual(a["source"]["logical_context"],b["source"]["logical_context"])
        self.assertNotEqual(a["fragments"][0]["fragment_id"],b["fragments"][0]["fragment_id"])
    def test_closed_api(self):
        self.assertEqual(list(inspect.signature(ex.extract_xlsx_fixture).parameters),["case_id","extraction_id"])
        with self.assertRaisesRegex(ContractError,"XLSX_ID"):ex.extract_xlsx_fixture("../real.xlsx",extraction_id="SYN-EXTRACTION-XLSX-A")
        with self.assertRaisesRegex(ContractError,"XLSX_UNKNOWN_CASE"):run("NEVER-REGISTERED")
        with self.assertRaises(TypeError):ex.extract_xlsx_fixture("SYN-XLSX-BASIC",extraction_id="SYN-EXTRACTION-XLSX-A",path="/tmp/file.xlsx")
    def test_denied_before_parser(self):
        with patch.object(pr,"parse",side_effect=AssertionError("parse prohibited")) as p:
            for case,code in [("DENIED-CLASS","CLASSIFICATION_BLOCKED"),("DENIED-CATEGORY","CATEGORY_BLOCKED"),("WRONG-MEDIA","PROFILE_MISMATCH"),("ZIP-BYTES","INPUT_BYTE_LIMIT")]:
                self.assertEqual(run(case)["diagnostics"]["codes"],[code])
            p.assert_not_called()
    def test_archive_limits_before_xml(self):
        with patch.object(pr,"_xml",side_effect=AssertionError("xml prohibited")) as p:
            for case in ["ZIP-RATIO","ZIP-MEMBER-LIMIT","ZIP-TRAVERSAL","ZIP-DUP","XLS-LEGACY","MACRO-PART","EXTERNAL-PART"]:
                self.assertEqual(run(case)["status"],"BLOCKED")
            p.assert_not_called()
    def test_formula_no_cells_or_cache(self):
        for c in ["FORMULA-CACHE","FORMULA-NO-CACHE","FORMULA-SHARED","FORMULA-STRING","DEFINED-NAME"]:
            r=run(c);self.assertEqual(r["sheets"],[]);self.assertEqual(r["fragments"],[])
            self.assertEqual(r["diagnostics"]["codes"],["XLSX_FORMULA"])
    def test_no_network_or_subprocess(self):
        with patch("socket.socket",side_effect=AssertionError("network")) as s,patch("subprocess.run",side_effect=AssertionError("process")) as p,patch("builtins.eval",side_effect=AssertionError("formula")) as e:
            # No eval in extraction. Avoid jsonschema/registry lazy initialization under patch.
            self.assertEqual(pr.parse(body("TYPES"))[0]["cells"][2]["literal"],{"sign":"MINUS","magnitude":"12.3400"})
            s.assert_not_called();p.assert_not_called();e.assert_not_called()
    def test_tampered_catalog(self):
        with patch.object(co,"_read_manifest",return_value=b"{}"):
            with self.assertRaisesRegex(ContractError,"XLSX_CORPUS_MANIFEST"):run("BASIC")
    def test_tampered_body(self):
        with patch.object(co,"_read_body",return_value=b"synthetic altered"):
            with self.assertRaisesRegex(ContractError,"XLSX_CORPUS_HASH"):run("BASIC")
    def test_tampered_parameters(self):
        cat=co._catalog();cat["SYN-XLSX-BASIC"]["profile"]["max_rows"]=999
        with patch.object(co,"_catalog",return_value=cat):
            with self.assertRaisesRegex(ContractError,"XLSX_CORPUS_PROFILE"):run("BASIC")
    def test_unsafe_path(self):
        with self.assertRaisesRegex(ContractError,"XLSX_CORPUS_PATH"):co._read_body({"file":"../basic.xlsx"})
    def test_local_zip_header_mismatch(self):
        b=bytearray(body());b[14:18]=b"\x00"*4
        with self.assertRaisesRegex(ContractError,"XLSX_ZIP"):pr._parts(bytes(b))
    def test_zip_trailing_content(self):
        with self.assertRaisesRegex(ContractError,"XLSX_ZIP"):pr._parts(body()+b"SYN")
    def test_member_count_guard(self):
        b=body()
        with patch.dict(pr.PROFILE,{"max_members":4}):
            with self.assertRaisesRegex(ContractError,"XLSX_ZIP_LIMIT"):pr._parts(b)
    def test_total_bytes_guard(self):
        b=body()
        with patch.dict(pr.PROFILE,{"max_total_bytes":100}):
            with self.assertRaisesRegex(ContractError,"XLSX_ZIP_LIMIT"):pr._parts(b)
    def test_depth_limit(self):
        b=body()
        with patch.dict(pr.PROFILE,{"max_xml_depth":2}):
            with self.assertRaisesRegex(ContractError,"XLSX_XML_LIMIT"):pr.parse(b)
    def test_node_limit(self):
        b=body()
        with patch.dict(pr.PROFILE,{"max_xml_nodes":2}):
            with self.assertRaisesRegex(ContractError,"XLSX_XML_LIMIT"):pr.parse(b)
    def test_shared_limit(self):
        b=body("SHARED")
        with patch.dict(pr.PROFILE,{"max_shared_strings":1}):
            with self.assertRaisesRegex(ContractError,"XLSX_SHARED_LIMIT"):pr.parse(b)
    def test_merge_count_guard(self):
        b=body("MERGED")
        with patch.dict(pr.PROFILE,{"max_merges":0}):
            with self.assertRaisesRegex(ContractError,"XLSX_MERGE_LIMIT"):pr.parse(b)
    def test_exact_cell_boundary(self):
        g=runpy.run_path(str(ROOT/"fixtures/generate_xlsx_corpus.py"))
        rows=''.join(g["row"](i,g["xcell"](f"A{i}","n","0")) for i in range(1,101))
        parsed=pr.parse(g["pack"](g["single"](rows)))
        self.assertEqual(len(parsed[0]["cells"]),100)
    def test_formula_on_later_sheet_blocks(self):
        g=runpy.run_path(str(ROOT/"fixtures/generate_xlsx_corpus.py"))
        valid=g["sheet"](g["row"](1,g["xcell"]("A1","n","7")))
        forbidden=g["sheet"](g["row"](1,'<c r="A1"><f>1+1</f><v>2</v></c>'))
        b=g["pack"](g["doc"]([("SYN-A","visible",valid),("SYN-B","hidden",forbidden)]))
        with self.assertRaisesRegex(ContractError,"XLSX_FORMULA"):pr.parse(b)
    def test_decode_and_replay(self):
        r=run("TYPES");self.assertEqual(ex.decode_xlsx_envelope(canonical_bytes(r)),r)
    def test_duplicate_keys(self):
        with self.assertRaisesRegex(ContractError,"DUPLICATE_JSON_KEY"):ex.decode_xlsx_envelope(b'{"x":1,"x":2}')
    def test_nonfinite(self):
        with self.assertRaisesRegex(ContractError,"NON_FINITE"):ex.decode_xlsx_envelope(b'{"x":NaN}')
    def test_json_limit(self):
        with self.assertRaisesRegex(ContractError,"ENVELOPE_LIMIT"):ex.decode_xlsx_envelope(b"x"*150001)
    def test_invalid_json(self):
        with self.assertRaisesRegex(ContractError,"XLSX_JSON"):ex.decode_xlsx_envelope(b"{")
    def test_checkpoint_idempotent_order(self):
        a=ex.manifest_entry(run("BASIC"));b=ex.manifest_entry(run("MIRROR"))
        self.assertEqual(ex.checkpoint_manifest([a,b]),ex.checkpoint_manifest([b,a,a]))
        self.assertFalse(ex.checkpoint_manifest([a])["persistent"])
    def test_checkpoint_id_conflict(self):
        a=ex.manifest_entry(run("BASIC"));b=ex.manifest_entry(run("MIRROR",a["extraction_id"]))
        with self.assertRaisesRegex(ContractError,"XLSX_EXTRACTION_ID_CONFLICT"):ex.checkpoint_manifest([a,b])
    def test_checkpoint_bound(self):
        with self.assertRaisesRegex(ContractError,"XLSX_CHECKPOINT_LIMIT"):ex.checkpoint_manifest([{}]*201)
    def test_checkpoint_shape(self):
        with self.assertRaisesRegex(ContractError,"XLSX_CHECKPOINT_ENTRY"):ex.checkpoint_manifest([{}])
    def test_corpus_reproduction(self):
        g=runpy.run_path(str(ROOT/"fixtures/generate_xlsx_corpus.py"))["cases"]()
        cat=co._catalog();self.assertEqual(len(g),55)
        for name,b in g.items():
            cid="SYN-XLSX-"+name.replace("_","-")
            self.assertEqual(b,co.XLSX_DIR.joinpath(cat[cid]["file"]).read_bytes())
    def test_compatibility_reference(self):
        self.assertEqual(CURRENT,5);self.assertEqual(Registry().digest,"41c3bd7e8473a8bdb74c970409436cce19af873428e50a33166d4f45486dc0d5")
    def test_replay_all(self):
        for cid in sorted(co._catalog()):
            case=cid.removeprefix("SYN-XLSX-")
            self.assertEqual(canonical_bytes(run(case)),canonical_bytes(run(case)),cid)

NEG={
 "BAD-REL":"XLSX_RELATION","BOOL-BAD":"XLSX_CELL_TYPE","CELL-LIMIT":"XLSX_CELL_LIMIT",
 "COVERED-VALUE":"XLSX_MERGE_CONFLICT","DATE-BAD":"XLSX_DATE","DEFINED-NAME":"XLSX_FORMULA",
 "DENIED-CATEGORY":"CATEGORY_BLOCKED","DENIED-CLASS":"CLASSIFICATION_BLOCKED","DTD":"XLSX_XML_UNSAFE",
 "DUP-CELL":"XLSX_CELL_ORDER","DUP-SHEET":"XLSX_SHEET_IDENTITY","ERROR-BAD":"XLSX_CELL_TYPE",
 "EXTERNAL-PART":"XLSX_EXTERNAL","EXTERNAL-REL":"XLSX_EXTERNAL","FORMULA-CACHE":"XLSX_FORMULA",
 "FORMULA-LITERAL":"FORMULA_LIKE_TEXT","FORMULA-NO-CACHE":"XLSX_FORMULA","FORMULA-SHARED":"XLSX_FORMULA",
 "FORMULA-STRING":"XLSX_FORMULA","HYPERLINK":"XLSX_EXTERNAL","LONG-TEXT":"LITERAL_LIMIT",
 "MACRO-PART":"XLSX_MACRO","MACRO-TYPE":"XLSX_MACRO","MERGE-LIMIT-AREA":"XLSX_MERGE",
 "NUMBER-BAD":"XLSX_NUMBER","ORPHAN":"XLSX_CONTENT_TYPE","OUT-OF-DIMENSION":"XLSX_DIMENSION",
 "OUT-OF-GRID":"XLSX_GRID_LIMIT","OVERLAP-MERGE":"XLSX_MERGE_OVERLAP","ROW-MISMATCH":"XLSX_CELL_ORDER",
 "SHARED-BAD-INDEX":"XLSX_SHARED","SHEET-LIMIT":"XLSX_SHEET_LIMIT","STYLES-UNSUPPORTED":"XLSX_PART_UNSUPPORTED",
 "TRUNCATED":"XLSX_ZIP","WRONG-MEDIA":"PROFILE_MISMATCH","XLS-LEGACY":"XLSX_ZIP","XML-BROKEN":"XLSX_XML",
 "XML-ENCODING":"XLSX_XML","ZIP-BYTES":"INPUT_BYTE_LIMIT","ZIP-DUP":"XLSX_ZIP_PATH",
 "ZIP-MEMBER-LIMIT":"XLSX_ZIP_LIMIT","ZIP-RATIO":"XLSX_ZIP_LIMIT","ZIP-TRAVERSAL":"XLSX_ZIP_PATH"}
def negative(case,code):
    def test(self):self.check(case,"BLOCKED",0,0,0,[code])
    return test
for case,code in NEG.items():setattr(XLSXTests,"test_block_"+case.lower().replace("-","_"),negative(case,code))
def tamper(path,value,case):
    def test(self):
        r=copy.deepcopy(run(case));d=r
        for k in path[:-1]:d=d[k]
        d[path[-1]]=value
        with self.assertRaises(ContractError):ex.validate_xlsx_envelope(r)
    return test
for name,path,value,case in [
 ("literal",("fragments",0,"literal"),"SYN-FORGED","BASIC"),("address",("fragments",0,"locator","cell"),"Z5","BASIC"),
 ("row",("fragments",0,"locator","row"),9,"BASIC"),("sheet",("fragments",0,"locator","sheet_name"),"SYN-FAKE","BASIC"),
 ("part",("fragments",0,"locator","part"),"xl/worksheets/sheet9.xml","BASIC"),
 ("number",("fragments",1,"literal","magnitude"),"08","BASIC"),("sign",("fragments",1,"literal","sign"),"MINUS","BASIC"),
 ("type",("fragments",0,"type"),"DATE","BASIC"),("merge",("sheets",0,"merges",0,"anchor"),"B1","MERGED"),
 ("merge_role",("fragments",0,"locator","merge_role"),"COVERED","MERGED"),
 ("hidden",("sheets",1,"visibility"),"visible","MULTISHEET"),("shared",("fragments",0,"locator","shared_index"),1,"SHARED"),
 ("hash",("source","artifact_sha256"),"0"*64,"BASIC"),("digest",("fragments",0,"digest"),"0"*64,"BASIC"),
 ("apply",("flags","canApply"),True,"BASIC"),("formula",("flags","formula_evaluated"),True,"BASIC"),
 ("external",("flags","external_links_followed"),1,"BASIC"),("candidates",("candidates",),[{"x":1}],"BASIC"),
 ("count",("diagnostics","cell_count"),4,"BASIC"),("unknown",("unknown",),True,"BASIC")]:
    setattr(XLSXTests,"test_tamper_"+name,tamper(path,value,case))
if __name__=="__main__":unittest.main()
