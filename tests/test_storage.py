import copy
import json
import sqlite3
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch
from emi.contracts import ROOT,digest
from emi.storage import Store,StoreError,APPLICATION_ID,DDL
from emi.security import ContractError

BUNDLE=json.loads((ROOT/"fixtures/integrated.json").read_text())
CASES=json.loads((ROOT/"fixtures/scientific_cases.json").read_text())
def bykind(records,kind):
    return next(r for r in records if r["contract"]==f"emi.{kind}.v1-draft")
def resign(records):
    for r in records:
        if r["contract"]=="emi.operational-checkpoint.v1-draft":
            r["digest"]=digest([x for x in records if x["contract"]!="emi.operational-checkpoint.v1-draft"])
    return records
def second():
    x=copy.deepcopy(BUNDLE)
    bykind(x,"manifest")["run_id"]="SYN-RUN-2"
    cp=bykind(x,"operational-checkpoint");cp.update(run_id="SYN-RUN-2",checkpoint_id="SYN-CHECK-2")
    return resign(x)
def request():
    r=copy.deepcopy(next(c["request"] for c in CASES if c["id"]=="MT001-unit-block"))
    r["rows"][0].update(source="SYN-DOC-A",evidence="SYN-EV-A",value="40")
    return r
class StorageTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.path=Path(self.tmp.name)/"test.sqlite"
    def open(self,**kw):return Store(self.path,**kw)
    def seed(self):
        with self.open() as s:s.ingest(BUNDLE)
    def test_create(self):
        with self.open() as s:
            self.assertEqual(s.verify()["schema"],2)
            self.assertEqual(s.verify()["records"],0)
            self.assertEqual(s.db.execute("PRAGMA application_id").fetchone(),(APPLICATION_ID,))
            self.assertEqual(s.db.execute("PRAGMA foreign_keys").fetchone(),(1,))
    def test_bundle_readback(self):
        with self.open() as s:
            self.assertEqual(s.ingest(BUNDLE)["added"],14)
            self.assertEqual(s.read("SYN-RUN"),BUNDLE)
            self.assertEqual(s.verify(),{"schema":2,"runs":1,"records":14,"memberships":14,"events":1,"links":12,"evaluations":0,"canApply":False,"scientific_approval":False})
    def test_reopen(self):
        self.seed()
        with self.open() as s:self.assertEqual(s.read("SYN-RUN"),BUNDLE)
    def test_exact_replay(self):
        with self.open() as s:
            s.ingest(BUNDLE);old=s.verify()
            self.assertEqual(s.ingest(BUNDLE)["status"],"REPLAY");self.assertEqual(s.verify(),old)
    def test_reference_shared_across_runs(self):
        with self.open() as s:
            s.ingest(BUNDLE);self.assertEqual(s.ingest(second())["added"],2)
            self.assertEqual(s.verify()["records"],16)
            self.assertEqual(s.verify()["memberships"],28)
            self.assertEqual(s.verify()["events"],2)
    def test_run_conflict(self):
        with self.open() as s:
            s.ingest(BUNDLE);x=copy.deepcopy(BUNDLE);bykind(x,"document")["source"]="https://example.invalid/changed";resign(x)
            with self.assertRaisesRegex(StoreError,"RUN_CONFLICT"):s.ingest(x)
            self.assertEqual(s.read("SYN-RUN"),BUNDLE)
    def test_cross_run_identity_conflict(self):
        with self.open() as s:
            s.ingest(BUNDLE);x=second();bykind(x,"document")["source"]="https://example.invalid/changed";resign(x)
            with self.assertRaisesRegex(StoreError,"IDENTITY_CONFLICT"):s.ingest(x)
            self.assertEqual(s.verify()["runs"],1)
    def test_document_alias_not_silently_merged(self):
        # Equal declared content fingerprint is not identity; F03 dedup remains later.
        x=copy.deepcopy(BUNDLE);docs=[r for r in x if r["contract"]=="emi.document.v1-draft"];docs[1]["sha256"]=docs[0]["sha256"];resign(x)
        with self.open() as s:
            s.ingest(x);self.assertEqual(s.verify()["records"],14)
            self.assertEqual(s.db.execute("SELECT count(*) FROM records WHERE kind='document'").fetchone()[0],3)
    def test_real_classification_rejected(self):
        x=copy.deepcopy(BUNDLE);bykind(x,"document")["classification"]="C1";resign(x)
        with self.open() as s:
            with self.assertRaises(ContractError):s.ingest(x)
            self.assertEqual(s.verify()["runs"],0)
    def test_apply_rejected(self):
        x=copy.deepcopy(BUNDLE);bykind(x,"proposal")["canApply"]=True;resign(x)
        with self.open() as s:
            with self.assertRaises(ContractError):s.ingest(x)
            self.assertEqual(s.verify()["records"],0)
    def test_orphan_evidence_rejected(self):
        x=copy.deepcopy(BUNDLE);bykind(x,"evidence")["document_id"]="SYN-UNKNOWN";resign(x)
        with self.open() as s:
            with self.assertRaises(ContractError):s.ingest(x)
            self.assertEqual(s.verify()["records"],0)
    def test_foreign_key(self):
        self.seed()
        with self.open() as s:
            with self.assertRaises(sqlite3.IntegrityError):
                s.db.execute("INSERT INTO run_records VALUES('SYN-RUN',99,'SYN-MISSING','document')")
    def test_typed_link_constraint(self):
        self.seed()
        with self.open() as s:
            with self.assertRaises(sqlite3.IntegrityError):
                s.db.execute("INSERT INTO links VALUES('SYN-RUN','SYN-EV-A','evidence','document','SYN-PROP','proposal')")
    def test_cross_run_link_rejected(self):
        self.seed()
        with self.open() as s:
            s.ingest(second())
            with self.assertRaises(sqlite3.IntegrityError):
                s.db.execute("INSERT INTO links VALUES('SYN-RUN','SYN-CHECK','checkpoint','run','SYN-RUN-2','manifest')")
    def test_transaction_rollback(self):
        with self.open() as s:
            with patch.object(s,"_insert_links",side_effect=RuntimeError("synthetic fault")):
                with self.assertRaises(RuntimeError):s.ingest(BUNDLE)
            self.assertEqual(s.verify()["records"],0)
            self.assertEqual(s.ingest(BUNDLE)["status"],"STORED")
    def test_rollback_at_commit_verification(self):
        with self.open() as s:
            original=s._verify;calls=[0]
            def fail(v):
                calls[0]+=1
                if calls[0]==2:raise RuntimeError("synthetic fault")
                return original(v)
            with patch.object(s,"_verify",side_effect=fail):
                with self.assertRaises(RuntimeError):s.ingest(BUNDLE)
            self.assertEqual(s.verify()["runs"],0)
    def test_v1_to_v2_with_data(self):
        with self.open(target=1) as s:
            s.ingest(BUNDLE);self.assertIsNone(s.verify()["links"])
        with self.open() as s:
            self.assertEqual(s.verify()["links"],12);self.assertEqual(s.read("SYN-RUN"),BUNDLE)
    def test_migration_rollback(self):
        with self.open(target=1) as s:s.ingest(BUNDLE)
        with patch.object(Store,"_insert_links",side_effect=RuntimeError("synthetic migration failure")):
            with self.assertRaises(RuntimeError):self.open()
        with self.open(target=1) as s:
            self.assertEqual(s.verify()["schema"],1);self.assertEqual(s.read("SYN-RUN"),BUNDLE)
        with self.open() as s:self.assertEqual(s.verify()["schema"],2)
    def test_no_downgrade(self):
        self.seed()
        with self.assertRaisesRegex(StoreError,"DOWNGRADE"):self.open(target=1)
    def test_future_schema(self):
        self.seed()
        with sqlite3.connect(self.path) as c:c.execute("PRAGMA user_version=99")
        with self.assertRaisesRegex(StoreError,"DOWNGRADE_OR_FUTURE"):self.open()
    def test_foreign_db_no_overwrite(self):
        with sqlite3.connect(self.path) as c:c.execute("CREATE TABLE unrelated(id INTEGER)")
        with self.assertRaisesRegex(StoreError,"FOREIGN_DATABASE"):self.open()
        with sqlite3.connect(self.path) as c:self.assertEqual(c.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall(),[("unrelated",)])
    def test_bad_registry(self):
        self.seed()
        with sqlite3.connect(self.path) as c:c.execute("UPDATE metadata SET registry_hash=?",("0"*64,))
        with self.assertRaisesRegex(StoreError,"REFERENCE_MISMATCH"):self.open()
    def test_bad_migration_hash(self):
        self.seed()
        with sqlite3.connect(self.path) as c:c.execute("UPDATE migrations SET ddl_hash=?",("0"*64,))
        with self.assertRaisesRegex(StoreError,"MIGRATION_HISTORY"):self.open()
    def test_schema_tamper(self):
        self.seed()
        with sqlite3.connect(self.path) as c:c.execute("DROP INDEX records_kind")
        with self.assertRaisesRegex(StoreError,"SCHEMA_INTEGRITY"):self.open()
    def test_payload_hash_tamper(self):
        self.seed()
        with sqlite3.connect(self.path) as c:c.execute("UPDATE records SET payload_hash=? WHERE kind='document'",("0"*64,))
        with self.assertRaisesRegex(StoreError,"RECORD_INTEGRITY"):self.open()
    def test_removed_link(self):
        self.seed()
        with sqlite3.connect(self.path) as c:c.execute("DELETE FROM links WHERE role='document'")
        with self.assertRaisesRegex(StoreError,"LINK_INTEGRITY"):self.open()
    def test_event_tamper(self):
        self.seed()
        with sqlite3.connect(self.path) as c:c.execute("DELETE FROM events")
        with self.assertRaisesRegex(StoreError,"EVENT_INTEGRITY"):self.open()
    def test_evaluation_linked(self):
        with self.open() as s:
            s.ingest(BUNDLE);r=s.save_evaluation("SYN-EVAL-A","SYN-RUN",request())
            self.assertEqual(r["result"]["code"],"UNIT_CONFLICT_MC001")
            self.assertFalse(r["result"]["canApply"])
            self.assertEqual(s.read_evaluation("SYN-EVAL-A")["request"],request())
            self.assertEqual(s.verify()["evaluations"],1)
    def test_eval_replay(self):
        with self.open() as s:
            s.ingest(BUNDLE);s.save_evaluation("SYN-EVAL-A","SYN-RUN",request())
            self.assertEqual(s.save_evaluation("SYN-EVAL-A","SYN-RUN",request())["status"],"REPLAY")
    def test_eval_conflict(self):
        with self.open() as s:
            s.ingest(BUNDLE);s.save_evaluation("SYN-EVAL-A","SYN-RUN",request())
            r=request();r["rows"][0]["value"]="41"
            with self.assertRaisesRegex(StoreError,"EVALUATION_CONFLICT"):s.save_evaluation("SYN-EVAL-A","SYN-RUN",r)
            self.assertEqual(s.read_evaluation("SYN-EVAL-A")["request"],request())
    def test_eval_wrong_source(self):
        with self.open() as s:
            s.ingest(BUNDLE);r=request();r["rows"][0]["source"]="SYN-DOC-B"
            with self.assertRaisesRegex(StoreError,"EVALUATION_SOURCE_LINK"):s.save_evaluation("SYN-EVAL-A","SYN-RUN",r)
            self.assertEqual(s.verify()["evaluations"],0)
    def test_eval_invalid_input(self):
        with self.open() as s:
            s.ingest(BUNDLE);r=request();r["classification"]="C1"
            with self.assertRaisesRegex(StoreError,"SCIENTIFIC_REQUEST_SCHEMA"):s.save_evaluation("SYN-EVAL-A","SYN-RUN",r)
    def test_eval_tamper(self):
        self.seed()
        with self.open() as s:s.save_evaluation("SYN-EVAL-A","SYN-RUN",request())
        with sqlite3.connect(self.path) as c:c.execute("UPDATE evaluations SET result_hash=?",("0"*64,))
        with self.assertRaisesRegex(StoreError,"EVALUATION_INTEGRITY"):self.open()
    def test_missing_eval_link(self):
        self.seed()
        with self.open() as s:s.save_evaluation("SYN-EVAL-A","SYN-RUN",request())
        with sqlite3.connect(self.path) as c:c.execute("DELETE FROM evaluation_sources")
        with self.assertRaisesRegex(StoreError,"EVALUATION_INTEGRITY"):self.open()
    def test_concurrent_replay(self):
        def writer():
            with self.open() as s:return s.ingest(BUNDLE)["status"]
        with ThreadPoolExecutor(max_workers=2) as pool:
            self.assertEqual(sorted(pool.map(lambda _:writer(),range(2))),["REPLAY","STORED"])
        with self.open() as s:self.assertEqual(s.verify()["events"],1)
    def test_busy_writer(self):
        self.seed()
        with sqlite3.connect(self.path,isolation_level=None) as c:
            c.execute("BEGIN IMMEDIATE")
            with self.assertRaises(sqlite3.OperationalError):self.open(timeout=0.01)
            c.execute("ROLLBACK")
        with self.open() as s:self.assertEqual(s.verify()["runs"],1)
    def test_path_symlink(self):
        self.seed();link=self.path.with_name("link.sqlite");link.symlink_to(self.path)
        with self.assertRaisesRegex(StoreError,"INVALID_PATH"):Store(link)
    def test_unknown_run(self):
        with self.open() as s:
            with self.assertRaisesRegex(StoreError,"UNKNOWN_RUN"):s.read("SYN-NOTFOUND")
    def test_missing_eval_run(self):
        with self.open() as s:
            with self.assertRaisesRegex(StoreError,"UNKNOWN_RUN"):s.save_evaluation("SYN-EVAL-A","SYN-UNKNOWN",request())
    def test_eval_id_namespace(self):
        with self.open() as s:
            with self.assertRaisesRegex(StoreError,"EVALUATION_ID"):s.save_evaluation("SYN-RUN","SYN-RUN",request())
    def test_no_network(self):
        with patch("socket.socket",side_effect=AssertionError("network disabled")):
            with self.open() as s:s.ingest(BUNDLE);s.save_evaluation("SYN-EVAL-A","SYN-RUN",request())
    def test_abrupt_process_exit_before_commit(self):
        import subprocess,sys,os
        self.seed()
        # Kill a child during its uncommitted DIFFERENT run after records/links
        # begin to be written. Existing committed run must survive unchanged.
        payload=Path(self.tmp.name)/"fixture.json";payload.write_text(json.dumps(second()))
        code="""import json,os,sys
from emi.storage import Store
with Store(sys.argv[1]) as s:
    s._insert_links=lambda *args: os._exit(77)
    s.ingest(json.load(open(sys.argv[2])))
"""
        env=dict(os.environ,PYTHONPATH=str(ROOT/"src"))
        r=subprocess.run([sys.executable,"-c",code,str(self.path),str(payload)],env=env,timeout=15)
        self.assertEqual(r.returncode,77)
        with self.open() as s:
            self.assertEqual(s.verify()["runs"],1)
            self.assertEqual(s.read("SYN-RUN"),BUNDLE)
            self.assertEqual(s.ingest(second())["status"],"STORED")
    def test_local_backup_readback(self):
        self.seed();backup=self.path.with_name("copy.sqlite")
        with self.open() as s:
            s.save_evaluation("SYN-EVAL-A","SYN-RUN",request())
            with sqlite3.connect(backup) as dest:s.db.backup(dest)
        with Store(backup) as recovered:
            self.assertEqual(recovered.read("SYN-RUN"),BUNDLE)
            self.assertEqual(recovered.read_evaluation("SYN-EVAL-A")["result"]["code"],"UNIT_CONFLICT_MC001")
            self.assertEqual(recovered.verify()["evaluations"],1)
    def test_orphan_record_detected(self):
        self.seed()
        with sqlite3.connect(self.path) as c:
            c.execute("INSERT INTO records SELECT 'SYN-ORPHAN',kind,payload,payload_hash FROM records WHERE record_key='SYN-DOC-A'")
        with self.assertRaisesRegex(StoreError,"ORPHAN_RECORD"):self.open()
    def test_corrupt_file_not_overwritten(self):
        raw=b"not a sqlite database";self.path.write_bytes(raw)
        with self.assertRaises(sqlite3.DatabaseError):self.open()
        self.assertEqual(self.path.read_bytes(),raw)
