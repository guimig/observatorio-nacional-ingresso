"""Independent goldens and adversarial synthetic checks for IMP-015."""
import copy,hashlib,inspect,runpy,unittest
from pathlib import Path
from unittest.mock import patch
from subprocess import TimeoutExpired,SubprocessError
from importlib.metadata import PackageNotFoundError
from emi import extraction_ocr as ex,ocr_corpus as co,ocr_profile as pr,ocr_adapter as ad,ocr_tsv as tsv
from emi.contracts import Registry,canonical_bytes
from emi.security import ContractError
from emi.storage import CURRENT
ROOT=Path(__file__).resolve().parents[1]
def run(case,eid=None,adapter="TESSERACT_LOCAL"):
    return ex.extract_ocr_fixture("SYN-OCR-"+case,extraction_id=eid or "SYN-EXTRACTION-OCR-"+case,adapter=adapter)
def body(case="CLEAN"):return co._case("SYN-OCR-"+case)[1]
def words(r):return [f["raw"] for f in r["fragments"]]
def fixture_tsv(conf="89.999999",text="SYN",box=(10,20,30,40)):
    x,y,w,h=box
    rows=[tsv.HEADER,"1\t1\t0\t0\t0\t0\t0\t0\t720\t208\t-1\t",
          "2\t1\t1\t0\t0\t0\t10\t20\t30\t40\t-1\t",
          "3\t1\t1\t1\t0\t0\t10\t20\t30\t40\t-1\t",
          "4\t1\t1\t1\t1\t0\t10\t20\t30\t40\t-1\t",
          f"5\t1\t1\t1\t1\t1\t{x}\t{y}\t{w}\t{h}\t{conf}\t{text}"]
    return ("\n".join(rows)+"\n").encode()
class OCRTests(unittest.TestCase):
    def check(self,case,status,pages,regions,codes=(),adapter="TESSERACT_LOCAL"):
        r=run(case,adapter=adapter)
        self.assertEqual((r["status"],len(r["pages"]),len(r["fragments"])),(status,pages,regions))
        self.assertEqual(r["diagnostics"]["codes"],sorted(codes));self.assertEqual(r["diagnostics"]["region_count"],regions)
        self.assertEqual(r["diagnostics"]["page_count"],pages)
        self.assertEqual(r["diagnostics"]["blocked_document"],int(status=="BLOCKED"))
        self.assertEqual(r["diagnostics"]["low_confidence_count"],sum(f["low_confidence"] for f in r["fragments"]))
        self.assertEqual(r["diagnostics"]["no_text_pages"],sum(p["state"]=="NO_TEXT_RECOGNIZED" for p in r["pages"]))
        self.assertEqual(r["flags"],{"synthetic":True,"classification":"C0","canApply":False,"scientific_approval":False,
          "publicReleaseAuthorized":False,"scientific_write":False,"network_requests":0,"human_review_required":True,
          "external_ai":False,"automatic_field_mapping":False})
        self.assertEqual(r["candidates"],[]);self.assertEqual(r["source"]["artifact_sha256"],hashlib.sha256(body(case)).hexdigest())
        self.assertEqual(r["reference"]["registry_digest"],Registry().digest)
        self.assertEqual([p["page"] for p in r["pages"]],list(range(1,pages+1)))
        self.assertEqual(len({f["fragment_id"] for f in r["fragments"]}),regions)
        for p in r["pages"]:
            fs=[f for f in r["fragments"] if f["locator"]["page"]==p["page"]]
            self.assertEqual(p["region_count"],len(fs));self.assertEqual([f["locator"]["region"] for f in fs],list(range(1,len(fs)+1)))
            for f in fs:
                self.assertEqual(f["quality"],"QD06");self.assertEqual(f["review_state"],"HUMAN_REVIEW_REQUIRED")
                self.assertEqual(f["low_confidence"],f["confidence_bp"]<9000)
                for key,dim in [("bbox_source_px","source_size_px"),("bbox_normalized_px","normalized_size_px")]:
                    x,y,xx,yy=f["locator"][key];w,h=p[dim];self.assertTrue(0<=x<xx<=w and 0<=y<yy<=h)
        self.assertTrue(ex.validate_ocr_envelope(r))
        return r
    def test_clean_golden(self):
        r=self.check("CLEAN","EXTRACTED_REVIEW_REQUIRED",1,3)
        self.assertEqual(words(r),["SYN","CURSO","7"])
        self.assertEqual([f["locator"]["bbox_normalized_px"] for f in r["fragments"]],[[39,29,115,61],[135,29,280,61],[298,30,318,61]])
        self.assertEqual([f["confidence_raw"] for f in r["fragments"]],["96.457176","96.581429","96.696861"])
        self.assertEqual([f["confidence_bp"] for f in r["fragments"]],[9645,9658,9669])
    def test_multiline_golden(self):
        r=self.check("MULTILINE","EXTRACTED_REVIEW_REQUIRED",1,6)
        self.assertEqual(words(r),["SYN","CURSO","7","SYN","VAGAS","0"])
        self.assertEqual([f["locator"]["word_key"] for f in r["fragments"]],[[1,1,1,1],[1,1,1,2],[1,1,1,3],[1,1,2,1],[1,1,2,2],[1,1,2,3]])
    def test_low_real(self):
        r=self.check("LOW","EXTRACTED_REVIEW_REQUIRED",1,3,["OCR_LOW_CONFIDENCE"])
        self.assertEqual(words(r),["SYN","CURSO","7"])
        self.assertEqual([f["low_confidence"] for f in r["fragments"]],[True,False,False])
        self.assertEqual(r["fragments"][0]["confidence_raw"],"63.263695")
        self.assertEqual(r["fragments"][0]["quality"],"QD06")
    def test_blank_not_nonexistence(self):
        r=self.check("BLANK","NO_EXTRACTABLE_CONTENT",1,0,["OCR_PAGE_NO_TEXT"])
        self.assertEqual(r["pages"][0]["state"],"NO_TEXT_RECOGNIZED")
    def test_pdf_blank(self):
        r=self.check("PDF-BLANK","NO_EXTRACTABLE_CONTENT",1,0,["OCR_PAGE_NO_TEXT"])
        self.assertEqual(r["pages"][0]["pdf_size_mpt"],[180000,52000])
    def test_pdf_scan(self):
        r=self.check("PDF-SCAN","EXTRACTED_REVIEW_REQUIRED",1,3)
        self.assertEqual(words(r),["SYN","CURSO","7"])
        self.assertEqual(r["fragments"][0]["locator"]["bbox_pdf_mpt"],[9750,7250,28750,15250])
        self.assertEqual(r["pages"][0]["pdf_size_mpt"],[180000,52000])
    def test_pdf_multi(self):
        r=self.check("PDF-MULTI","EXTRACTED_REVIEW_REQUIRED",2,6)
        self.assertEqual(words(r),["SYN","CURSO","7","SYN","VAGAS","0"])
        self.assertEqual([f["locator"]["page"] for f in r["fragments"]],[1,1,1,2,2,2])
    def test_pdf_mixed(self):
        r=self.check("PDF-MIXED","PARTIAL_REVIEW_REQUIRED",2,3,["OCR_PAGE_NO_TEXT"])
        self.assertEqual([p["state"] for p in r["pages"]],["REGIONS_RECOGNIZED","NO_TEXT_RECOGNIZED"])
    def test_rotated_90(self):
        r=self.check("ROT90","EXTRACTED_REVIEW_REQUIRED",1,3)
        self.assertEqual(words(r),["SYN","CURSO","7"])
        self.assertEqual(r["pages"][0]["rotation_cw"],270)
        self.assertEqual(r["pages"][0]["forward_affine"],[0,1,0,-1,0,208])
        self.assertEqual(r["fragments"][0]["locator"]["bbox_source_px"],[147,39,179,115])
    def test_rotated_180(self):
        r=self.check("ROT180","EXTRACTED_REVIEW_REQUIRED",1,3)
        self.assertEqual(words(r),["SYN","CURSO","7"])
        self.assertEqual(r["pages"][0]["rotation_cw"],180)
        self.assertEqual(r["fragments"][0]["locator"]["bbox_source_px"],[605,147,681,179])
    def test_rotated_270(self):
        r=self.check("ROT270","EXTRACTED_REVIEW_REQUIRED",1,3)
        self.assertEqual(words(r),["SYN","CURSO","7"])
        self.assertEqual(r["pages"][0]["rotation_cw"],90)
        self.assertEqual(r["fragments"][0]["locator"]["bbox_source_px"],[29,605,61,681])
    def test_pdf_rotated(self):
        r=self.check("PDF-ROT","EXTRACTED_REVIEW_REQUIRED",1,3)
        self.assertEqual(words(r),["SYN","CURSO","7"])
        self.assertEqual(r["fragments"][0]["locator"]["bbox_pdf_mpt"],[36750,9750,44750,28750])
        self.assertEqual(r["pages"][0]["pdf_size_mpt"],[52000,180000])
    def test_mirror_context(self):
        a=run("CLEAN");b=self.check("MIRROR","EXTRACTED_REVIEW_REQUIRED",1,3)
        self.assertEqual(a["source"]["artifact_sha256"],b["source"]["artifact_sha256"])
        self.assertNotEqual(a["source"]["logical_context"],b["source"]["logical_context"])
        self.assertNotEqual(a["fragments"][0]["fragment_id"],b["fragments"][0]["fragment_id"])
    def test_normalized_hash_matches_rotations(self):
        hashes=[run(c)["pages"][0]["normalized_png_sha256"] for c in ["CLEAN","ROT90","ROT180","ROT270","PDF-SCAN","PDF-ROT"]]
        self.assertEqual(len(set(hashes)),1)
    def test_default_disabled(self):
        with patch.object(ad,"run",side_effect=AssertionError("execution prohibited")) as p:
            r=ex.extract_ocr_fixture("SYN-OCR-CLEAN",extraction_id="SYN-EXTRACTION-OCR-CLEAN")
            self.assertEqual(r["diagnostics"]["codes"],["OCR_ENGINE_UNAVAILABLE"]);p.assert_not_called()
    def test_disabled_replay(self):
        r=self.check("CLEAN","BLOCKED",0,0,["OCR_ENGINE_UNAVAILABLE"],adapter="DISABLED");self.assertIsNone(r["parser"]["engine"])
    def test_unavailable_binary(self):
        with patch.object(ad,"BINARY",Path("/nonexistent/synthetic-ocr")),patch.object(ad,"run") as p:
            r=run("CLEAN");self.assertEqual(r["diagnostics"]["codes"],["OCR_ENGINE_UNAVAILABLE"]);p.assert_not_called()
    def test_unavailable_model(self):
        with patch.object(ad,"MODEL",Path("/nonexistent/synthetic-model")),patch.object(ad,"run") as p:
            r=run("CLEAN");self.assertEqual(r["diagnostics"]["codes"],["OCR_ENGINE_UNAVAILABLE"]);p.assert_not_called()
    def test_unexpected_binary_digest(self):
        with patch.object(ad,"BINARY_SHA","0"*64),patch.object(ad,"run") as p:
            self.assertEqual(run("CLEAN")["diagnostics"]["codes"],["OCR_ENGINE_VERSION"]);p.assert_not_called()
    def test_unexpected_model_digest(self):
        with patch.object(ad,"MODEL_SHA","0"*64),patch.object(ad,"run") as p:
            self.assertEqual(run("CLEAN")["diagnostics"]["codes"],["OCR_ENGINE_VERSION"]);p.assert_not_called()
    def test_unavailable_dependency(self):
        with patch.object(pr,"version",side_effect=PackageNotFoundError("synthetic")),patch.object(ad,"run") as p:
            self.assertEqual(run("CLEAN")["diagnostics"]["codes"],["OCR_DEPENDENCY_UNAVAILABLE"]);p.assert_not_called()
    def test_wrong_dependency(self):
        with patch.object(pr,"version",return_value="0"),patch.object(ad,"run") as p:
            self.assertEqual(run("CLEAN")["diagnostics"]["codes"],["OCR_DEPENDENCY_VERSION"]);p.assert_not_called()
    def test_timeout(self):
        with patch.object(ad,"run",side_effect=TimeoutExpired("synthetic",8)):
            self.assertEqual(run("CLEAN")["diagnostics"]["codes"],["OCR_ENGINE_TIMEOUT"])
    def test_exec_failure(self):
        with patch.object(ad,"run",side_effect=SubprocessError("synthetic")):
            self.assertEqual(run("CLEAN")["diagnostics"]["codes"],["OCR_ENGINE_FAILED"])
    def test_second_page_failure_is_atomic(self):
        with patch.object(ad.TesseractLocal,"recognize",side_effect=[fixture_tsv(),ContractError("OCR_ENGINE_FAILED")]):
            r=run("PDF-MULTI");self.assertEqual(r["status"],"BLOCKED");self.assertEqual(r["pages"],[]);self.assertEqual(r["fragments"],[])
    def test_substitute_adapter_private_boundary(self):
        class Alternate:
            def recognize(self,png):return fixture_tsv()
        with patch.object(ad,"resolve",return_value=Alternate()):
            r=run("CLEAN");self.assertEqual(r["fragments"][0]["raw"],"SYN")
            self.assertEqual(r["fragments"][0]["confidence_bp"],8999)
            self.assertTrue(r["fragments"][0]["low_confidence"])
    def test_preflight_before_any_engine(self):
        with patch.object(ad,"resolve",side_effect=AssertionError("engine prohibited")) as p:
            for case in NEG: self.assertEqual(run(case)["status"],"BLOCKED",case)
            p.assert_not_called()
    def test_limit_total_pixels_before_engine(self):
        b=body("PDF-MULTI")
        with patch.dict(pr.PROFILE,{"max_total_pixels":200000}):
            with self.assertRaisesRegex(ContractError,"OCR_PIXEL_LIMIT"):pr.load_rasters(b,pr.MEDIA_PDF,[0,0])
    def test_region_limit(self):
        with patch.dict(tsv.PROFILE,{"max_regions":0}):
            with self.assertRaisesRegex(ContractError,"OCR_(REGION_LIMIT|TSV)"):tsv.parse(fixture_tsv(),720,208)
    def test_tsv_confidence_boundary(self):
        r=tsv.parse(fixture_tsv("90.000000"),720,208)[0];self.assertFalse(r["low_confidence"]);self.assertEqual(r["confidence_bp"],9000)
    def test_tsv_malformed(self):
        with self.assertRaisesRegex(ContractError,"OCR_TSV"):tsv.parse(b"junk",720,208)
    def test_tsv_invalid_confidence(self):
        for v in ("NaN","101","-1","90.0000001"):
            with self.assertRaisesRegex(ContractError,"OCR_TSV"):tsv.parse(fixture_tsv(v),720,208)
    def test_tsv_bounds(self):
        with self.assertRaisesRegex(ContractError,"OCR_TSV_GEOMETRY"):tsv.parse(fixture_tsv(box=(710,20,30,40)),720,208)
    def test_tsv_formula(self):
        with self.assertRaisesRegex(ContractError,"FORMULA_LIKE_TEXT"):tsv.parse(fixture_tsv(text="=1+1"),720,208)
    def test_tsv_output_limit(self):
        with self.assertRaisesRegex(ContractError,"OCR_OUTPUT_LIMIT"):tsv.parse(b"x"*65537,720,208)
    def test_tsv_duplicate_word(self):
        b=fixture_tsv();b+=b.splitlines()[-1]+b"\n"
        with self.assertRaisesRegex(ContractError,"OCR_TSV"):tsv.parse(b,720,208)
    def test_tsv_missing_parent(self):
        b=fixture_tsv().splitlines();b=b"\n".join(b[:2]+b[3:])+b"\n"
        with self.assertRaisesRegex(ContractError,"OCR_TSV"):tsv.parse(b,720,208)
    def test_closed_api(self):
        self.assertEqual(list(inspect.signature(ex.extract_ocr_fixture).parameters),["case_id","extraction_id","adapter"])
        with self.assertRaisesRegex(ContractError,"OCR_ID"):ex.extract_ocr_fixture("../real.pdf",extraction_id="SYN-EXTRACTION-OCR-A")
        with self.assertRaisesRegex(ContractError,"OCR_UNKNOWN_CASE"):run("UNREGISTERED")
        with self.assertRaisesRegex(ContractError,"OCR_ADAPTER_UNKNOWN"):run("CLEAN",adapter="untrusted-command")
    def test_corpus_pin(self):
        with patch.object(co,"_read_manifest",return_value=b"{}"):
            with self.assertRaisesRegex(ContractError,"OCR_CORPUS_MANIFEST"):run("CLEAN")
    def test_body_pin(self):
        with patch.object(co,"_read_body",return_value=b"synthetic altered"):
            with self.assertRaisesRegex(ContractError,"OCR_CORPUS_HASH"):run("CLEAN")
    def test_unsafe_filename(self):
        with self.assertRaisesRegex(ContractError,"OCR_CORPUS_PATH"):co._read_body({"file":"../image.png"})
    def test_generator_reproduction(self):
        cases=runpy.run_path(str(ROOT/"fixtures/generate_ocr_corpus.py"))["cases"]();cat=co._catalog()
        self.assertEqual(len(cases),33)
        for name,(b,media,ori) in cases.items():
            x=cat["SYN-OCR-"+name];self.assertEqual(b,(co.OCR_DIR/x["file"]).read_bytes())
            self.assertEqual(x["orientations"],ori);self.assertEqual(x["media_type"],media)
    def test_decode_replay(self):
        r=run("CLEAN");self.assertEqual(ex.decode_ocr_envelope(canonical_bytes(r)),r)
    def test_duplicate_json(self):
        with self.assertRaisesRegex(ContractError,"DUPLICATE_JSON_KEY"):ex.decode_ocr_envelope(b'{"a":1,"a":2}')
    def test_nonfinite_json(self):
        with self.assertRaisesRegex(ContractError,"NON_FINITE"):ex.decode_ocr_envelope(b'{"x":NaN}')
    def test_json_limit(self):
        with self.assertRaisesRegex(ContractError,"ENVELOPE_LIMIT"):ex.decode_ocr_envelope(b"x"*150001)
    def test_checkpoint_idempotent(self):
        a=ex.manifest_entry(run("CLEAN"));b=ex.manifest_entry(run("MIRROR"))
        self.assertEqual(ex.checkpoint_manifest([a,b]),ex.checkpoint_manifest([b,a,a]))
    def test_checkpoint_conflict(self):
        a=ex.manifest_entry(run("CLEAN"));b=ex.manifest_entry(run("CLEAN",adapter="DISABLED"))
        with self.assertRaisesRegex(ContractError,"OCR_EXTRACTION_ID_CONFLICT"):ex.checkpoint_manifest([a,b])
    def test_compatibility(self):
        self.assertEqual(CURRENT,5);self.assertEqual(Registry().digest,"41c3bd7e8473a8bdb74c970409436cce19af873428e50a33166d4f45486dc0d5")
NEG={"DENIED-CATEGORY":"CATEGORY_BLOCKED","DENIED-CLASS":"CLASSIFICATION_BLOCKED","INPUT-LIMIT":"OCR_INPUT_LIMIT",
 "ORIENTATION-COUNT":"OCR_ORIENTATION_COUNT","PDF-ACTIVE":"OCR_PDF_PROFILE","PDF-FILTER":"OCR_PDF_PROFILE",
 "PDF-GEOMETRY":"OCR_PDF_GEOMETRY","PDF-ORIENTATION-COUNT":"OCR_ORIENTATION_COUNT","PDF-PAGE-LIMIT":"OCR_PAGE_LIMIT",
 "PDF-TEXT":"OCR_PDF_PROFILE","PDF-TRUNCATED":"OCR_PDF_STRUCTURE","PNG-COLOR":"OCR_PNG_PROFILE","PNG-CRC":"OCR_PNG_CRC",
 "PNG-INFLATION":"OCR_PNG_INFLATION","PNG-MAGIC":"OCR_PNG_HEADER","PNG-PIXEL-LIMIT":"OCR_PIXEL_LIMIT",
 "PNG-TRUNCATED":"OCR_PNG_STRUCTURE","SKEW":"OCR_ORIENTATION_UNSUPPORTED","UNKNOWN-ORIENTATION":"OCR_ORIENTATION_UNSUPPORTED","WRONG-MEDIA":"OCR_MEDIA"}
def negative(case,code):
    def test(self): self.check(case,"BLOCKED",0,0,[code])
    return test
for c,k in NEG.items():setattr(OCRTests,"test_block_"+c.lower().replace("-","_"),negative(c,k))
def tamper(path,value,case):
    def test(self):
        r=copy.deepcopy(run(case));d=r
        for k in path[:-1]:d=d[k]
        d[path[-1]]=value
        with self.assertRaises(ContractError):ex.validate_ocr_envelope(r)
    return test
for n,p,v,c in [
 ("raw",("fragments",0,"raw"),"SYN-FORGED","CLEAN"),("source_box",("fragments",0,"locator","bbox_source_px"),[1,1,2,2],"ROT90"),
 ("normalized_box",("fragments",0,"locator","bbox_normalized_px"),[1,1,2,2],"CLEAN"),
 ("pdf_box",("fragments",0,"locator","bbox_pdf_mpt"),[1,1,2,2],"PDF-SCAN"),("rotation",("pages",0,"rotation_cw"),0,"ROT90"),
 ("matrix",("pages",0,"forward_affine"),[1,0,0,0,1,0],"ROT90"),("confidence",("fragments",0,"confidence_bp"),10000,"LOW"),
 ("quality",("fragments",0,"quality"),"QD01","LOW"),("low",("fragments",0,"low_confidence"),False,"LOW"),
 ("review",("fragments",0,"review_state"),"APPROVED","LOW"),("artifact",("source","artifact_sha256"),"0"*64,"CLEAN"),
 ("apply",("flags","canApply"),True,"CLEAN"),("ai",("flags","external_ai"),True,"CLEAN"),("candidate",("candidates",),[{"v":7}],"CLEAN"),
 ("engine",("parser","engine","model_sha256"),"0"*64,"CLEAN"),("page_hash",("pages",0,"normalized_png_sha256"),"0"*64,"CLEAN")]:
    setattr(OCRTests,"test_tamper_"+n,tamper(p,v,c))
if __name__=="__main__":unittest.main()
