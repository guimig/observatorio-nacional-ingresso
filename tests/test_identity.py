import hashlib
import json
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from concurrent.futures import ThreadPoolExecutor
from emi import document_identity as d
from emi.identity_store import IdentityStore
from emi.monitor_store import MonitorStore
from emi.storage import Store,StoreError
ROOT=Path(__file__).resolve().parents[1]
URL="https://example.invalid/doc"
MIRROR="https://mirror.example.invalid/doc"
STAMP="2024-01-01T00:00:00+00:00"
META=dict(institution="SYN-IF",act_type="EDITAL",act_number="SYN-A",act_year=2024,version="SYN-V1",scope="SYN-SCOPE",temporal="2024-01-01")
class IdentityTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.path=Path(self.tmp.name)/"test.sqlite"
    def obs(self,s,n=1,url=URL,case="PDF_A",meta=None,stamp=STAMP):
        return s.observe_document(f"SYN-OBS-{n}",url,case,META if meta is None else meta,observed_at=stamp)
    def pair(self,s,**kw):
        self.obs(s);return self.obs(s,2,**kw)
    def test_sha_raw(self):
        with IdentityStore(self.path) as s:
            r=self.obs(s)["result"];self.assertEqual(r["sha256"],hashlib.sha256(d.CASES["PDF_A"][1]).hexdigest())
            self.assertEqual(r["size_bytes"],len(d.CASES["PDF_A"][1]))
    def test_new(self):
        with IdentityStore(self.path) as s:
            r=self.obs(s);self.assertEqual(r["new_binary"],1);self.assertEqual(r["result"]["flags"],["NEW_BINARY"])
    def test_same_url_binary(self):
        with IdentityStore(self.path) as s:
            r=self.pair(s);self.assertEqual(r["new_binary"],0);self.assertEqual(r["result"]["matches"]["same_url_same_binary"],["SYN-OBS-1"])
    def test_mirror(self):
        with IdentityStore(self.path) as s:
            r=self.pair(s,url=MIRROR);self.assertEqual(r["new_binary"],0);self.assertEqual(r["result"]["matches"]["same_binary"],["SYN-OBS-1"])
            self.assertEqual(s.identity_readback()["identity"],{"observations":2,"unique_binary":1,"routes":2,"complete_logical_keys":1})
    def test_same_url_changed(self):
        with IdentityStore(self.path) as s:
            r=self.pair(s,case="PDF_B");self.assertEqual(r["new_binary"],1)
            self.assertIn("POSSIBLE_NEW_VERSION",r["result"]["flags"]);self.assertTrue(r["result"]["review_required"])
            self.assertIn("LOGICAL_CONTENT_CONFLICT",r["result"]["flags"]);self.assertEqual(s.identity_readback()["identity"]["unique_binary"],2)
    def test_same_logical_other_url(self):
        with IdentityStore(self.path) as s:
            r=self.pair(s,url=MIRROR,case="PDF_B")["result"];self.assertIn("LOGICAL_CONTENT_CONFLICT",r["flags"]);self.assertNotIn("POSSIBLE_NEW_VERSION",r["flags"])
    def test_encoding_change(self):
        with IdentityStore(self.path) as s:
            r=self.pair(s,case="PDF_A_REENCODED");self.assertEqual(r["new_binary"],1);self.assertIn("LOGICAL_CONTENT_CONFLICT",r["result"]["flags"])
    def test_incomplete(self):
        with IdentityStore(self.path) as s:
            m={**META,"scope":None};self.obs(s,meta=m)
            r=self.obs(s,2,meta=m)["result"];self.assertIsNone(r["logical_key"]);self.assertIn("INCOMPLETE_LOGICAL_IDENTITY",r["flags"])
            self.assertEqual(r["matches"]["same_logical_same_binary"],[])
    def test_version_not_overwrite(self):
        with IdentityStore(self.path) as s:
            r=self.pair(s,case="PDF_B",meta={**META,"version":"SYN-V2"})["result"]
            self.assertEqual(r["flags"],["NEW_BINARY","POSSIBLE_NEW_VERSION"])
            self.assertEqual(len(s.identity_readback()["observations"]),2)
    def test_binary_different_logical(self):
        with IdentityStore(self.path) as s:
            r=self.pair(s,meta={**META,"institution":"SYN-OTHER"})["result"]
            self.assertIn("BINARY_LOGICAL_DIVERGENCE",r["flags"]);self.assertTrue(r["review_required"])
    def test_replay(self):
        with IdentityStore(self.path) as s:a=self.obs(s)
        with IdentityStore(self.path) as s:
            b=self.obs(s);self.assertEqual(b["status"],"REPLAY");self.assertEqual(b["result"],a["result"]);self.assertEqual(b["new_binary"],0);self.assertEqual(b["new_observations"],0)
    def test_replay_after_new_observation(self):
        with IdentityStore(self.path) as s:
            a=self.obs(s);self.obs(s,2,case="PDF_B");self.assertEqual(self.obs(s)["result"],a["result"])
    def test_conflict(self):
        with IdentityStore(self.path) as s:
            self.obs(s)
            with self.assertRaisesRegex(StoreError,"ID_CONFLICT"):self.obs(s,case="PDF_B")
            self.assertEqual(s.identity_readback()["identity"]["observations"],1)
    def test_conflict_observed_time(self):
        with IdentityStore(self.path) as s:
            self.obs(s)
            with self.assertRaisesRegex(StoreError,"ID_CONFLICT"):self.obs(s,stamp="2024-01-02T00:00:00+00:00")
    def test_url_normalization(self):
        with IdentityStore(self.path) as s:
            r=self.pair(s,url="HTTPS://EXAMPLE.INVALID:443/doc")["result"];self.assertEqual(r["matches"]["same_url_same_binary"],["SYN-OBS-1"])
    def test_path_case(self):
        with IdentityStore(self.path) as s:
            self.assertEqual(self.pair(s,url="https://example.invalid/Doc")["result"]["matches"]["same_url_same_binary"],[])
    def test_trailing_slash(self):
        with IdentityStore(self.path) as s:
            self.assertEqual(self.pair(s,url=URL+"/")["result"]["matches"]["same_url_same_binary"],[])
    def test_no_network(self):
        with patch("socket.socket",side_effect=AssertionError("network forbidden")),IdentityStore(self.path) as s:self.obs(s)
    def test_no_raw_body(self):
        with IdentityStore(self.path) as s:
            self.obs(s);self.assertNotIn("%PDF-SYNTHETIC", " ".join(s.db.iterdump()))
    def test_guard(self):
        with IdentityStore(self.path) as s:
            r=self.obs(s)["result"]
            for k in ("canApply","scientific_approval","publicReleaseAuthorized"):self.assertIs(r[k],False)
            self.assertEqual(r["classification"],"C0")
    def test_migration_preserves_monitor(self):
        with MonitorStore(self.path) as s:
            bundle=json.loads((ROOT/"fixtures/integrated.json").read_text());s.ingest(bundle)
            s.run_cycle("SYN-CYCLE-1",STAMP,["MON-SYN-HEAD"],cases={"MON-SYN-HEAD":"HEAD_A"});a=s.monitor_readback()
        with IdentityStore(self.path) as s:
            self.assertEqual(s.monitor_readback(),{**a,"storage":{**a["storage"],"schema":4}})
            self.obs(s);self.assertEqual(s.read("SYN-RUN"),bundle)
            self.assertEqual(s.run_cycle("SYN-CYCLE-1",STAMP,["MON-SYN-HEAD"],cases={"MON-SYN-HEAD":"HEAD_A"})["status"],"REPLAY")
            self.assertEqual(s.run_cycle("SYN-CYCLE-2","2024-01-01T06:00:00+00:00",["MON-SYN-HEAD"],cases={"MON-SYN-HEAD":"HEAD_B"})["status"],"COMMITTED")
        with self.assertRaisesRegex(StoreError,"DOWNGRADE"):MonitorStore(self.path)
    def test_declared_hash_not_verified(self):
        bundle=json.loads((ROOT/"fixtures/integrated.json").read_text())
        with IdentityStore(self.path) as s:
            s.ingest(bundle);a=next(r for r in bundle if r.get("document_id")=="SYN-DOC-A" and "sha256" in r)
            self.assertEqual(s.declared_hash_candidates(a["sha256"])["document_ids"],["SYN-DOC-A"])
            self.assertEqual(s.declared_hash_candidates(a["sha256"])["status"],"DECLARED_ONLY")
            self.assertEqual(s.identity_readback()["identity"]["unique_binary"],0)
    def test_concurrency(self):
        def work(_):
            with IdentityStore(self.path) as s:return self.obs(s)["status"]
        with ThreadPoolExecutor(2) as pool:self.assertEqual(sorted(pool.map(work,range(2))),["COMMITTED","REPLAY"])
    def test_backup(self):
        with IdentityStore(self.path) as s:
            self.obs(s);a=s.identity_readback();p=self.path.with_name("copy.sqlite")
            with sqlite3.connect(p) as b:s.db.backup(b)
        with IdentityStore(p) as s:self.assertEqual(s.identity_readback(),a)
    def test_rollback(self):
        with IdentityStore(self.path) as s:
            orig=s._verify
            def fail(v):
                if s.db.execute("SELECT count(*) FROM identity_observations").fetchone()[0]:raise RuntimeError("simulated")
                return orig(v)
            with patch.object(s,"_verify",side_effect=fail):
                with self.assertRaises(RuntimeError):self.obs(s)
            self.assertEqual(s.identity_readback()["identity"]["unique_binary"],0)
    def test_limit(self):
        with IdentityStore(self.path) as s,patch.object(d,"MAX_OBSERVATIONS",1):
            self.obs(s)
            with self.assertRaisesRegex(StoreError,"LIMIT"):self.obs(s,2)
            self.assertEqual(self.obs(s)["status"],"REPLAY")
    def test_max_bytes(self):
        with IdentityStore(self.path) as s,patch.object(d,"MAX_BYTES",1):
            with self.assertRaisesRegex(ValueError,"SIZE"):self.obs(s)
            self.assertEqual(s.identity_readback()["identity"]["observations"],0)
    def test_migration_failure(self):
        import emi.storage as st
        with MonitorStore(self.path) as s:before=s.verify()
        with patch.dict(st.DDL,{4:st.DDL[4]+("CREATE TABLE broken(",)}):
            with self.assertRaises(sqlite3.OperationalError):IdentityStore(self.path)
        with MonitorStore(self.path) as s:self.assertEqual(s.verify(),before)
    def test_order_of_matches(self):
        with IdentityStore(self.path) as s:
            self.obs(s,3);self.obs(s,1);r=self.obs(s,2)["result"]
            self.assertEqual(r["matches"]["same_binary"],["SYN-OBS-1","SYN-OBS-3"])

def reject_test(kw):
    def test(self):
        with IdentityStore(self.path) as s:
            with self.assertRaises(ValueError):self.obs(s,**kw)
            self.assertEqual(s.identity_readback()["identity"]["observations"],0)
    return test
for i,kw in enumerate([
 {"url":"https://real.example/doc"},{"url":"http://example.invalid/doc"},{"url":URL+"?x=1"},{"url":URL+"#a"},
 {"url":"https://example.invalid/a/../doc"},{"url":"https://example.invalid/%2Fdoc"},{"url":"https://example.invalid//doc"},
 {"url":"https://user@example.invalid/doc"},{"url":"https://example.invalid:444/doc"},{"case":"RAW"},{"case":b"synthetic"},
 {"meta":{**META,"institution":"REAL"}},{"meta":{**META,"act_year":True}},{"meta":{**META,"temporal":"2024-02-30"}},
 {"meta":{**META,"scope":"unknown"}},{"meta":{**META,"extra":"SYN-X"}},{"meta":{**META,"act_type":"REAL"}},
 {"stamp":"2024-01-01T00:00:00-03:00"},{"stamp":"2024-01-01"},{"stamp":"2024-02-30T00:00:00+00:00"},
]):
    setattr(IdentityTests,f"test_reject_{i:02}",reject_test(kw))
def tamper_test(sql):
    def test(self):
        with IdentityStore(self.path) as s:self.obs(s)
        with sqlite3.connect(self.path) as c:c.execute(sql)
        with self.assertRaisesRegex(StoreError,"IDENTITY_INTEGRITY"):IdentityStore(self.path)
    return test
for i,sql in enumerate([
 "UPDATE identity_observations SET result_hash=printf('%064d',0)",
 "UPDATE identity_observations SET request_hash=printf('%064d',0)",
 "UPDATE identity_observations SET source_key='https://example.invalid/other'",
 "UPDATE identity_observations SET seq=2","UPDATE identity_blobs SET size_bytes=0",
 "DELETE FROM identity_observations","UPDATE identity_meta SET registry_hash=printf('%064d',0)",
]):
    setattr(IdentityTests,f"test_tamper_{i:02}",tamper_test(sql))
def dimension_test(key,value):
    def test(self):
        with IdentityStore(self.path) as s:
            r=self.pair(s,meta={**META,key:value})["result"]
            self.assertIn("BINARY_LOGICAL_DIVERGENCE",r["flags"]);self.assertEqual(r["matches"]["same_logical_same_binary"],[])
    return test
for key,val in {"act_type":"RETIFICACAO","act_number":"SYN-B","act_year":2025,"version":"SYN-V2","scope":"SYN-B","temporal":"2024-01-02"}.items():
    setattr(IdentityTests,"test_dimension_"+key,dimension_test(key,val))

def tail_test(self):
    with IdentityStore(self.path) as s:
        self.obs(s);self.obs(s,2)
    with sqlite3.connect(self.path) as c:c.execute("DELETE FROM identity_observations WHERE seq=2")
    with self.assertRaisesRegex(StoreError,"IDENTITY_INTEGRITY"):IdentityStore(self.path)
IdentityTests.test_tail_delete=tail_test
IdentityTests.test_reject_sensitive_pattern=reject_test({"url":"https://example.invalid/12345678901"})

def media_test(case):
    def test(self):
        with IdentityStore(self.path) as s:
            r=self.obs(s,case=case)["result"]
            self.assertEqual(r["media_type"],d.CASES[case][0]);self.assertEqual(r["sha256"],hashlib.sha256(d.CASES[case][1]).hexdigest())
    return test
for case in ("HTML_A","CSV_A","XLSX_A"):
    setattr(IdentityTests,"test_media_"+case,media_test(case))

def declared_equal_test(self):
    from emi.contracts import digest
    bundle=json.loads((ROOT/"fixtures/integrated.json").read_text())
    sha=hashlib.sha256(d.CASES["PDF_A"][1]).hexdigest()
    a=next(r for r in bundle if r.get("document_id")=="SYN-DOC-A" and "sha256" in r)
    a["sha256"]=sha
    bundle[-1]["digest"]=digest(bundle[:-1])
    with IdentityStore(self.path) as s:
        s.ingest(bundle)
        self.assertEqual(self.obs(s)["new_binary"],1)
        self.assertEqual(s.declared_hash_candidates(sha)["document_ids"],["SYN-DOC-A"])
        self.assertEqual(s.declared_hash_candidates(sha)["status"],"DECLARED_ONLY")
        self.assertEqual(s.read("SYN-RUN"),bundle)
IdentityTests.test_declared_equal_binary_does_not_merge=declared_equal_test
