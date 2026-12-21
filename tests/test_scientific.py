import json,subprocess,unittest
from pathlib import Path
from emi.scientific import evaluate
ROOT=Path(__file__).resolve().parents[1]
CAT=json.loads((ROOT/"contracts/scientific-metrics.json").read_text())
CASES=json.loads((ROOT/"fixtures/scientific_cases.json").read_text())
class ScientificTests(unittest.TestCase):
    def test_schema_positive(self):
        from jsonschema import Draft202012Validator,FormatChecker
        schema=json.loads((ROOT/"contracts/scientific-request.schema.json").read_text())
        Draft202012Validator.check_schema(schema)
        v=Draft202012Validator(schema,format_checker=FormatChecker())
        for c in CASES:
            if c["expected"]["status"]!="BLOCKED":
                with self.subTest(case=c["id"]): self.assertTrue(v.is_valid(c["request"]))
    def test_registry(self):
        reg=json.loads((ROOT/"contracts/reference-registry.json").read_text())
        self.assertEqual({k:v["operator"] for k,v in CAT["metrics"].items()},reg["metric_operators"])
        self.assertEqual(CAT["gates"],reg["gates"])
        self.assertFalse(CAT["release"])
    def test_full_parity(self):
        result=subprocess.run(["node",str(ROOT/"javascript/run_scientific.cjs")],capture_output=True,text=True,check=True,timeout=30)
        js=json.loads(result.stdout)
        self.assertEqual(len(js),len(CASES))
        for c,j in zip(CASES,js):
            with self.subTest(c=c["id"]):self.assertEqual(evaluate(c["request"],CAT),j)
    def test_literal_preserved(self):
        c=next(c for c in CASES if c["id"]=="literal-format-preserved")
        self.assertEqual(evaluate(c["request"],CAT)["literal"],"2.500")
    def test_quality_provisional_and_excluded(self):
        for q in ["QD06","QD07","QD08","QD09","QD10","QD11"]:
            c=next(c for c in CASES if c["id"]=="quality-"+q)
            result=evaluate(c["request"],CAT)
            self.assertIsNone(result["value"])
            self.assertEqual(result["excluded"],[{"id":"SYN-R1","reason":q}])
            self.assertEqual(len(result["observed"]),0 if q=="QD10" else 1)
def make(c):
    def test(self):
        r=evaluate(c["request"],CAT)
        self.assertEqual({k:r[k] for k in c["expected"]},c["expected"])
        self.assertFalse(r["canApply"]);self.assertFalse(r["scientific_approval"]);self.assertFalse(r["publicReleaseAuthorized"])
        self.assertEqual(sum(r["coverage"][x] for x in ["included","excluded","not_used"]),r["coverage"]["requested"])
    return test
for i,c in enumerate(CASES):
    setattr(ScientificTests,"test_case_%03d_%s"%(i,c["id"].replace("-","_")),make(c))
