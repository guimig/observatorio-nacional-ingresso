"""IMP-013 independent synthetic expectations; no collection, OCR or external data."""
import copy
import hashlib
import inspect
import json
import runpy
import unittest
from importlib.metadata import PackageNotFoundError
from pathlib import Path
from unittest.mock import patch
from emi import extraction_pdf as ex, pdf_corpus as co, extraction_pdf_profile as profile
from emi.contracts import Registry, canonical_bytes
from emi.security import ContractError
from emi.storage import CURRENT

ROOT=Path(__file__).resolve().parents[1]
def run(case, ident=None):
    return ex.extract_pdf_fixture("SYN-PDF-"+case,extraction_id=ident or "SYN-EXTRACTION-PDF-"+case)

class PDFTests(unittest.TestCase):
    def check(self,case,status,pages,blocks,codes=()):
        r=run(case)
        self.assertEqual((r["status"],len(r["pages"]),len(r["fragments"])),(status,pages,blocks))
        self.assertEqual(r["diagnostics"]["codes"],sorted(codes))
        self.assertEqual(r["diagnostics"]["blocked_document"],int(status=="BLOCKED"))
        self.assertEqual(r["diagnostics"]["block_count"],blocks)
        self.assertEqual(r["diagnostics"]["emitted_pages"],pages)
        self.assertEqual(r["flags"],{"synthetic":True,"classification":"C0","canApply":False,
            "scientific_approval":False,"publicReleaseAuthorized":False,"scientific_write":False,
            "network_requests":0,"human_review_required":True,"ocr_performed":False})
        self.assertEqual(r["candidates"],[])
        self.assertEqual(r["reference"]["registry_digest"],Registry().digest)
        self.assertEqual(r["reference"]["content_version"],"0.0.0")
        self.assertEqual(r["reference"]["schema_version"],"1.0-rc11")
        self.assertEqual(r["parser"]["order"],"PARSER_EMISSION")
        cat=co._catalog()["SYN-PDF-"+case];body=(co.PDF_DIR/cat["file"]).read_bytes()
        self.assertEqual(r["source"]["artifact_sha256"],hashlib.sha256(body).hexdigest())
        self.assertEqual(r["source"]["bytes"],len(body))
        self.assertIsNone(r["source"]["observed_at"])
        self.assertEqual([p["page"] for p in r["pages"]],list(range(1,pages+1)))
        for p in r["pages"]:
            fs=[f for f in r["fragments"] if f["locator"]["page"]==p["page"]]
            self.assertEqual(len(fs),p["block_count"])
            self.assertEqual([f["locator"]["block"] for f in fs],list(range(1,len(fs)+1)))
            prev=0
            for f in fs:
                l=f["locator"];b=l["bbox_mpt"]
                self.assertEqual(l["glyph_start"],prev+1)
                self.assertGreaterEqual(l["glyph_end"],l["glyph_start"])
                prev=l["glyph_end"]
                self.assertTrue(0<=b["x0"]<b["x1"]<=p["width_mpt"])
                self.assertTrue(0<=b["top"]<b["bottom"]<=p["height_mpt"])
                self.assertEqual(l["coordinate_system"],"PAGE_TOP_LEFT_MPT")
                self.assertEqual(l["order"],"PARSER_EMISSION")
            self.assertEqual(prev,p["glyph_count"])
        self.assertTrue(ex.validate_pdf_envelope(r))
        return r

    def test_basic_and_known_boxes(self):
        r=self.check("BASIC","EXTRACTED",1,2)
        self.assertEqual([f["raw"] for f in r["fragments"]],["SYN-CURSO-A 7","SYN-CURSO-B 0"])
        self.assertEqual(r["pages"],[{"page":1,"width_mpt":612000,"height_mpt":792000,"state":"TEXT",
                                     "glyph_count":26,"block_count":2,"image_objects":0}])
        boxes=[f["locator"]["bbox_mpt"] for f in r["fragments"]]
        self.assertEqual(boxes,[{"x0":72000,"top":62484,"x1":166008,"bottom":74484},
                                {"x0":72000,"top":86484,"x1":166008,"bottom":98484}])
        self.assertEqual([(f["locator"]["glyph_start"],f["locator"]["glyph_end"]) for f in r["fragments"]],[(1,13),(14,26)])

    def test_accent(self):
        r=self.check("ACCENT","EXTRACTED",1,1)
        self.assertEqual(r["fragments"][0]["raw"],"Formação & Arte")
    def test_multipage(self):
        r=self.check("MULTIPAGE","EXTRACTED",2,3)
        self.assertEqual([f["raw"] for f in r["fragments"]],["SYN-PAGINA-1","SYN-PAGINA-2","SYN-BLOCO-2"])
        self.assertEqual([tuple(f["locator"][k] for k in ("page","block","glyph_start","glyph_end")) for f in r["fragments"]],
                         [(1,1,1,12),(2,1,1,12),(2,2,13,23)])
    def test_multi_stream(self):
        r=self.check("MULTISTREAM","EXTRACTED",1,2)
        self.assertEqual([f["raw"] for f in r["fragments"]],["SYN-STREAM-1","SYN-STREAM-2"])
    def test_order_not_semantic(self):
        r=self.check("ORDER","EXTRACTED",1,3)
        self.assertEqual([f["raw"] for f in r["fragments"]],["SYN-DIREITA","SYN-ESQUERDA","SYN-ABAIXO"])
        self.assertEqual([f["locator"]["bbox_mpt"]["x0"] for f in r["fragments"]],[330000,72000,72000])
    def test_gap_no_join(self):
        r=self.check("GAP","EXTRACTED",1,2)
        self.assertEqual([f["raw"] for f in r["fragments"]],["SYN-A","SYN-B"])
        self.assertEqual([f["locator"]["bbox_mpt"]["x0"] for f in r["fragments"]],[72000,220000])
    def test_contiguous(self):
        self.assertEqual(self.check("CONTIG","EXTRACTED",1,1)["fragments"][0]["raw"],"SYN-A 0")
    def test_space_literal(self):
        self.assertEqual(self.check("SPACE","EXTRACTED",1,1)["fragments"][0]["raw"],"SYN-A  0 ")
    def test_numeric_no_candidates(self):
        r=self.check("NUMERIC","EXTRACTED",1,3)
        self.assertEqual([f["raw"] for f in r["fragments"]],["7","0","80%"])
    def test_dash_no_imputation(self):
        self.assertEqual(self.check("DASH","EXTRACTED",1,1)["fragments"][0]["raw"],"-")
    def test_blank(self):
        r=self.check("BLANK","NO_EXTRACTABLE_CONTENT",1,0,["PAGE_NO_TEXT"])
        self.assertEqual(r["pages"][0]["glyph_count"],0)
        self.assertEqual(r["pages"][0]["image_objects"],0)
    def test_image_no_ocr(self):
        r=self.check("IMAGE","NO_EXTRACTABLE_CONTENT",1,0,["PAGE_IMAGE_NO_TEXT"])
        self.assertEqual(r["pages"][0]["image_objects"],1)
    def test_mixed_partial_preserve_pages(self):
        r=self.check("MIXED","PARTIAL",4,2,["PAGE_NO_TEXT","PAGE_IMAGE_NO_TEXT"])
        self.assertEqual([p["state"] for p in r["pages"]],["TEXT","NO_TEXT","NO_TEXT","TEXT"])
        self.assertEqual([p["image_objects"] for p in r["pages"]],[0,0,1,0])
        self.assertEqual([f["locator"]["page"] for f in r["fragments"]],[1,4])
        self.assertEqual([f["raw"] for f in r["fragments"]],["SYN-TEXTO-1","SYN-TEXTO-4"])
    def test_literal_boundary(self):
        self.assertEqual(self.check("BOUNDARY-LITERAL","EXTRACTED",1,1)["fragments"][0]["raw"],"A"*512)
    def test_page_boundary(self):
        self.check("BOUNDARY-PAGES","NO_EXTRACTABLE_CONTENT",10,0,["PAGE_NO_TEXT"])
    def test_mirror_no_context_collapse(self):
        a=run("BASIC");b=self.check("MIRROR","EXTRACTED",1,2)
        self.assertEqual(a["source"]["artifact_sha256"],b["source"]["artifact_sha256"])
        for key in ("route","logical_context"):
            self.assertNotEqual(a["source"][key],b["source"][key])
        self.assertNotEqual(a["fragments"][0]["fragment_id"],b["fragments"][0]["fragment_id"])

    def test_byte_limit_pre_parse(self):
        with patch.object(ex,"_parse",side_effect=AssertionError("parser unexpectedly invoked")) as p:
            r=run("LIMIT-BYTES");p.assert_not_called()
        self.assertEqual(r["diagnostics"]["codes"],["INPUT_BYTE_LIMIT"])

    def test_denied_cases_pre_parse(self):
        with patch.object(ex,"_parse",side_effect=AssertionError("parser unexpectedly invoked")) as p:
            for case,code in [("DENIED-CLASS","CLASSIFICATION_BLOCKED"),("DENIED-CATEGORY","CATEGORY_BLOCKED"),("WRONG-MEDIA","PROFILE_MISMATCH")]:
                self.assertEqual(run(case)["diagnostics"]["codes"],[code])
            p.assert_not_called()

    def test_malformed_preflight_before_pdfplumber(self):
        with patch("pdfplumber.open",side_effect=AssertionError("parser unexpectedly invoked")) as p:
            for case in ("BAD-HEADER","BAD-XREF","BAD-COUNT","TRUNCATED","ACTIVE","ANNOT","FILTER","ROTATED","INVISIBLE","LIMIT-PAGES"):
                self.assertEqual(run(case)["status"],"BLOCKED")
            p.assert_not_called()
    def test_object_guard(self):
        with patch.object(profile,"MAX_OBJECTS",2):
            self.assertEqual(run("BASIC")["diagnostics"]["codes"],["PDF_OBJECT_LIMIT"])
    def test_stream_guard(self):
        with patch.object(profile,"MAX_STREAMS_PER_PAGE",1):
            self.assertEqual(run("MULTISTREAM")["diagnostics"]["codes"],["PDF_STREAM_LIMIT"])
    def test_operation_guard(self):
        with patch.object(profile,"MAX_OPERATIONS",1):
            self.assertEqual(run("BASIC")["diagnostics"]["codes"],["PDF_OPERATION_LIMIT"])
    def test_dimension_guard(self):
        with patch.object(profile,"MAX_PAGE_DIMENSION",500):
            self.assertEqual(run("BASIC")["diagnostics"]["codes"],["PDF_PAGE_BOX"])
    def test_closed_api(self):
        self.assertEqual(list(inspect.signature(ex.extract_pdf_fixture).parameters),["case_id","extraction_id"])
        with self.assertRaisesRegex(ContractError,"PDF_ID"): ex.extract_pdf_fixture("../other.pdf",extraction_id="SYN-EXTRACTION-PDF-TEST")
        with self.assertRaisesRegex(ContractError,"PDF_UNKNOWN_CASE"): run("UNREGISTERED")
        with self.assertRaises(TypeError): ex.extract_pdf_fixture("SYN-PDF-BASIC",extraction_id="SYN-EXTRACTION-PDF-TEST",path="/tmp/x.pdf")
    def test_corpus_manifest_pin(self):
        with patch.object(co,"_read_manifest",return_value=b'{}'):
            with self.assertRaisesRegex(ContractError,"PDF_CORPUS_MANIFEST"): run("BASIC")
    def test_corpus_body_pin(self):
        with patch.object(co,"_read_body",return_value=b"synthetic mutation"):
            with self.assertRaisesRegex(ContractError,"PDF_CORPUS_HASH"): run("BASIC")
    def test_corpus_profile_pin(self):
        cat=co._catalog();cat["SYN-PDF-BASIC"]["profile"]["max_pages"]=999
        with patch.object(co,"_catalog",return_value=cat):
            with self.assertRaisesRegex(ContractError,"PDF_CORPUS_PROFILE"): run("BASIC")
    def test_unsafe_filename(self):
        with self.assertRaisesRegex(ContractError,"PDF_CORPUS_PATH"): co._read_body({"file":"../basic.pdf"})
    def test_dependencies_wrong(self):
        with patch.object(ex,"version",return_value="0.0"):
            with self.assertRaisesRegex(ContractError,"PDF_DEPENDENCY_VERSION"): run("BASIC")
    def test_dependencies_missing(self):
        with patch.object(ex,"version",side_effect=PackageNotFoundError("synthetic")):
            with self.assertRaisesRegex(ContractError,"PDF_DEPENDENCY_MISSING"): run("BASIC")
    def test_no_socket_render_or_subprocess(self):
        with patch("socket.socket",side_effect=AssertionError("network")) as s, patch("pdfplumber.page.Page.to_image",side_effect=AssertionError("render")) as i, patch("subprocess.run",side_effect=AssertionError("process")) as p:
            self.assertEqual(run("MIXED")["status"],"PARTIAL")
            s.assert_not_called();i.assert_not_called();p.assert_not_called()
    def test_decode(self):
        r=run("BASIC")
        self.assertEqual(ex.decode_pdf_envelope(canonical_bytes(r)),r)
    def test_duplicate_keys(self):
        with self.assertRaisesRegex(ContractError,"DUPLICATE_JSON_KEY"): ex.decode_pdf_envelope(b'{"x":1,"x":2}')
    def test_nonfinite(self):
        with self.assertRaisesRegex(ContractError,"NON_FINITE"): ex.decode_pdf_envelope(b'{"x":NaN}')
    def test_decode_limit(self):
        with self.assertRaisesRegex(ContractError,"ENVELOPE_LIMIT"): ex.decode_pdf_envelope(b"x"*150001)
    def test_malformed_json(self):
        with self.assertRaisesRegex(ContractError,"PDF_JSON"): ex.decode_pdf_envelope(b'{')
    def test_compatibility_schema(self):
        self.assertEqual(CURRENT,5)
        self.assertEqual(Registry().digest,"41c3bd7e8473a8bdb74c970409436cce19af873428e50a33166d4f45486dc0d5")
    def test_checkpoint_idempotent(self):
        a=ex.manifest_entry(run("BASIC"));b=ex.manifest_entry(run("MIRROR"))
        self.assertEqual(ex.checkpoint_manifest([a,b]),ex.checkpoint_manifest([b,a,b,a]))
        self.assertFalse(ex.checkpoint_manifest([a])["persistent"])
    def test_checkpoint_same_id_conflict(self):
        a=ex.manifest_entry(run("BASIC"));b=ex.manifest_entry(run("MIRROR",a["extraction_id"]))
        with self.assertRaisesRegex(ContractError,"PDF_EXTRACTION_ID_CONFLICT"): ex.checkpoint_manifest([a,b])
    def test_checkpoint_parser_conflict(self):
        a=ex.manifest_entry(run("BASIC"));b=dict(a,parser_version="9.0.0")
        with self.assertRaisesRegex(ContractError,"PDF_EXTRACTION_ID_CONFLICT"): ex.checkpoint_manifest([a,b])
    def test_checkpoint_malformed(self):
        with self.assertRaisesRegex(ContractError,"PDF_CHECKPOINT_ENTRY"): ex.checkpoint_manifest([{"x":1}])
    def test_checkpoint_bound(self):
        with self.assertRaisesRegex(ContractError,"PDF_CHECKPOINT_LIMIT"): ex.checkpoint_manifest([{}]*201)
    def test_generator_matches_pinned_corpus(self):
        generated=runpy.run_path(str(ROOT/"fixtures/generate_pdf_corpus.py"))["cases"]()
        cat=co._catalog()
        self.assertEqual(len(generated),35)
        for name,body in generated.items():
            key="SYN-PDF-"+name.replace("_","-")
            self.assertEqual((co.PDF_DIR/cat[key]["file"]).read_bytes(),body,key)
            self.assertEqual(cat[key]["sha256"],hashlib.sha256(body).hexdigest(),key)
    def test_fresh_replay_all_cases(self):
        self.assertEqual(len(co._catalog()),35)
        for cid in sorted(co._catalog()):
            case=cid.removeprefix("SYN-PDF-")
            self.assertEqual(canonical_bytes(run(case)),canonical_bytes(run(case)),cid)

NEGATIVES={
    "ACTIVE":"PDF_ACTIVE_OR_UNSUPPORTED","ANNOT":"PDF_ACTIVE_OR_UNSUPPORTED",
    "BAD-COUNT":"PDF_STRUCTURE","BAD-HEADER":"PDF_HEADER","BAD-XREF":"PDF_XREF",
    "DENIED-CATEGORY":"CATEGORY_BLOCKED","DENIED-CLASS":"CLASSIFICATION_BLOCKED",
    "FILTER":"PDF_FILTER","FORMULA":"FORMULA_LIKE_TEXT","INVISIBLE":"PDF_OPERATOR",
    "LIMIT-BLOCKS":"PDF_BLOCK_LIMIT","LIMIT-BYTES":"INPUT_BYTE_LIMIT","LIMIT-GLYPHS":"PDF_GLYPH_LIMIT",
    "LIMIT-LITERAL":"LITERAL_LIMIT","LIMIT-PAGES":"PDF_PAGE_LIMIT","OUTSIDE":"PDF_GLYPH_GEOMETRY",
    "ROTATED":"PDF_ROTATION","TRUNCATED":"PDF_EOF","WRONG-MEDIA":"PROFILE_MISMATCH"}
def negative(case,code):
    def test(self): self.check(case,"BLOCKED",0,0,[code])
    return test
for case,code in NEGATIVES.items():
    setattr(PDFTests,"test_block_"+case.lower().replace("-","_"),negative(case,code))

def replace(path,value):
    def test(self):
        r=copy.deepcopy(run("BASIC"));dest=r
        for k in path[:-1]:dest=dest[k]
        dest[path[-1]]=value
        with self.assertRaises(ContractError): ex.validate_pdf_envelope(r)
    return test
for name,path,v in [
    ("raw",("fragments",0,"raw"),"SYN-FORGED"),("page",("fragments",0,"locator","page"),2),
    ("block",("fragments",0,"locator","block"),2),("glyphs",("fragments",0,"locator","glyph_end"),12),
    ("bbox",("fragments",0,"locator","bbox_mpt","x0"),72001),
    ("artifact",("source","artifact_sha256"),"0"*64),("digest",("fragments",0,"digest"),"0"*64),
    ("flag",("flags","canApply"),True),("ocr",("flags","ocr_performed"),True),
    ("release",("flags","publicReleaseAuthorized"),True),("status",("status",),"PARTIAL"),
    ("candidate",("candidates",),[{"value":7}]),("diagnostics",("diagnostics","glyph_count"),25),
    ("registry",("reference","registry_digest"),"0"*64),("unknown",("new_property",),True)]:
    setattr(PDFTests,"test_tamper_"+name,replace(path,v))

if __name__=="__main__":unittest.main()
