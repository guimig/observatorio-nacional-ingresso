import json
import sqlite3
import tempfile
import unittest
from pathlib import Path
from datetime import datetime,timedelta,timezone
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch
from emi import monitor as m
from emi.monitor_store import MonitorStore
from emi.storage import Store,StoreError
ROOT=Path(__file__).resolve().parents[1]
H="MON-SYN-HEAD"; I="MON-SYN-INDEX"
def stamp(hour=0,second=0):return (datetime(2024,1,1,tzinfo=timezone.utc)+timedelta(hours=hour,seconds=second)).isoformat(timespec="seconds")

class MonitorTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.path=Path(self.tmp.name)/"test.sqlite"
    def run_one(self,s,n=1,hour=0,case="HEAD_A",source=H,index=False,second=0):
        return s.run_cycle("SYN-CYCLE-"+str(n),stamp(hour,second),[source],allow_index=index,cases={source:case})
    def event(self,s):return s.monitor_readback()["events"][-1]
    def test_migration_preserves_bundle(self):
        bundle=json.loads((ROOT/"fixtures/integrated.json").read_text())
        with Store(self.path) as s:s.ingest(bundle);before=s.verify()
        with MonitorStore(self.path) as s:
            self.assertEqual(s.read("SYN-RUN"),bundle)
            self.assertEqual(s.verify(),{**before,"schema":3})
            self.assertEqual(s.monitor_readback()["monitor"]["events"],0)
        with self.assertRaisesRegex(StoreError,"DOWNGRADE"):Store(self.path)
    def test_baseline(self):
        with MonitorStore(self.path) as s:
            r=self.run_one(s);self.assertEqual(r["new_attempts"],1)
            e=self.event(s);self.assertEqual(e["event"],"BASELINE");self.assertTrue(e["review_required"])
    def test_exact_replay(self):
        with MonitorStore(self.path) as s:a=self.run_one(s)
        with MonitorStore(self.path) as s:
            b=self.run_one(s);self.assertEqual(b["status"],"REPLAY");self.assertEqual(b["receipt"],a["receipt"]);self.assertEqual(b["new_attempts"],0)
    def test_conflict(self):
        with MonitorStore(self.path) as s:
            self.run_one(s)
            with self.assertRaisesRegex(StoreError,"CONFLICT"):self.run_one(s,case="HEAD_B")
            self.assertEqual(s.monitor_readback()["monitor"]["events"],1)
    def test_cadence_before_boundary(self):
        with MonitorStore(self.path) as s:
            self.run_one(s)
            r=self.run_one(s,2,5,second=3599);self.assertEqual(r["receipt"]["skipped"],[H]);self.assertEqual(r["new_attempts"],0)
    def test_cadence_exact_boundary(self):
        with MonitorStore(self.path) as s:
            self.run_one(s);self.run_one(s,2,6);self.assertEqual(self.event(s)["event"],"UNCHANGED")
    def test_change(self):
        with MonitorStore(self.path) as s:
            self.run_one(s);self.run_one(s,2,6,"HEAD_B")
            self.assertEqual(self.event(s)["event"],"CHANGE_CANDIDATE")
    def test_failure_preserves_baseline(self):
        with MonitorStore(self.path) as s:
            self.run_one(s);fp=self.event(s)["fingerprint"]
            self.run_one(s,2,6,"NETWORK_ERROR")
            self.assertEqual(s.monitor_readback()["states"][0]["last_good"],fp)
            self.run_one(s,3,12);self.assertEqual(self.event(s)["event"],"UNCHANGED")
    def test_failure_enforces_cadence(self):
        with MonitorStore(self.path) as s:
            self.run_one(s,case="HTTP_429")
            self.assertEqual(self.run_one(s,2,1)["new_attempts"],0)
            self.run_one(s,3,6);self.assertEqual(self.event(s)["event"],"BASELINE")
    def test_clock_rollback(self):
        with MonitorStore(self.path) as s:
            self.run_one(s,hour=6)
            with self.assertRaisesRegex(StoreError,"CLOCK"):self.run_one(s,2,0)
    def test_index_optin(self):
        with MonitorStore(self.path) as s:
            self.run_one(s,source=I)
            self.run_one(s,2,case="INDEX_A",source=I,index=True)
            self.assertEqual({x["mode"] for x in s.monitor_readback()["states"]},{"HEAD","INDEX"})
    def test_index_without_optin_rejected(self):
        with MonitorStore(self.path) as s:
            with self.assertRaisesRegex(ValueError,"CASES"):self.run_one(s,case="INDEX_A",source=I)
    def test_head_no_validator(self):
        with MonitorStore(self.path) as s:
            self.run_one(s,case="HEAD_NO_VALIDATOR")
            self.assertEqual(self.event(s)["event"],"NO_VALIDATOR");self.assertIsNone(self.event(s)["fingerprint"])
    def test_last_modified(self):
        with MonitorStore(self.path) as s:
            self.run_one(s,case="HEAD_MODIFIED");self.assertEqual(self.event(s)["event"],"BASELINE")
    def test_index_signal_duplicates(self):
        with MonitorStore(self.path) as s:
            self.run_one(s,case="INDEX_A",source=I,index=True)
            self.run_one(s,2,6,"INDEX_DUPLICATE",I,True)
            self.assertEqual(self.event(s)["event"],"UNCHANGED");self.assertEqual(self.event(s)["candidate_count"],1)
    def test_index_change(self):
        with MonitorStore(self.path) as s:
            self.run_one(s,case="INDEX_A",source=I,index=True)
            self.run_one(s,2,6,"INDEX_B",I,True)
            self.assertEqual(self.event(s)["event"],"CHANGE_CANDIDATE");self.assertEqual(self.event(s)["candidate_count"],2)
    def test_serial_multiple_sources(self):
        with MonitorStore(self.path) as s:
            s.run_cycle("SYN-CYCLE-A",stamp(),[I,H],allow_index=True,cases={H:"HEAD_A",I:"INDEX_A"})
            self.assertEqual([e["source_id"] for e in s.monitor_readback()["events"]],[I,H])
    def test_limits_atomic(self):
        with MonitorStore(self.path) as s,patch.object(m,"MAX_EVENTS",1):
            with self.assertRaisesRegex(StoreError,"EVENT_LIMIT"):
                s.run_cycle("SYN-CYCLE-A",stamp(),[H,I],cases={H:"HEAD_A",I:"HEAD_A"})
            self.assertEqual(s.monitor_readback()["monitor"]["cycles"],0)
    def test_cycle_cap(self):
        with MonitorStore(self.path) as s,patch.object(m,"MAX_CYCLES",1):
            self.run_one(s)
            with self.assertRaisesRegex(StoreError,"CYCLE_LIMIT"):self.run_one(s,2,1)
            self.assertEqual(self.run_one(s)["status"],"REPLAY")
    def test_unknown_source(self):
        with MonitorStore(self.path) as s:
            with self.assertRaisesRegex(ValueError,"SOURCES"):self.run_one(s,source="MON-REAL")
    def test_repeated_source(self):
        with MonitorStore(self.path) as s:
            with self.assertRaisesRegex(ValueError,"SOURCES"):s.run_cycle("SYN-CYCLE-A",stamp(),[H,H],cases={H:"HEAD_A"})
    def test_no_raw_transport(self):
        with MonitorStore(self.path) as s:
            with self.assertRaisesRegex(ValueError,"CASES"):self.run_one(s,case={"body":"synthetic"})
    def test_no_network(self):
        with patch("socket.socket",side_effect=AssertionError("network denied")),MonitorStore(self.path) as s:
            self.run_one(s,case="INDEX_A",source=I,index=True)
    def test_persisted_privacy(self):
        with MonitorStore(self.path) as s:
            self.run_one(s,case="INDEX_A",source=I,index=True);self.run_one(s,2,6)
            dump=" ".join(s.db.iterdump())
            for raw in ("edital-a.pdf","Edital ficticio A",'"synthetic-A"',"https://example.invalid","candidate_tokens"):
                self.assertNotIn(raw,dump)
            for e in s.monitor_readback()["events"]:
                self.assertFalse(e["canApply"]);self.assertFalse(e["scientific_approval"]);self.assertFalse(e["publicReleaseAuthorized"])
    def test_concurrent(self):
        def task(_):
            with MonitorStore(self.path) as s:return self.run_one(s)["status"]
        with ThreadPoolExecutor(2) as pool:self.assertEqual(sorted(pool.map(task,range(2))),["COMMITTED","REPLAY"])
    def test_rollback_after_event_insert(self):
        with MonitorStore(self.path) as s:
            orig=s._verify
            def fail(v):
                if s.db.execute("SELECT count(*) FROM monitor_events").fetchone()[0]:raise RuntimeError("synthetic failure")
                return orig(v)
            with patch.object(s,"_verify",side_effect=fail):
                with self.assertRaises(RuntimeError):self.run_one(s)
            self.assertEqual(s.monitor_readback()["monitor"]["cycles"],0)
            self.assertEqual(self.run_one(s)["status"],"COMMITTED")
    def test_backup(self):
        with MonitorStore(self.path) as s:
            self.run_one(s)
            before=s.monitor_readback()
            copy=Path(self.tmp.name)/"copy.sqlite"
            with sqlite3.connect(copy) as c:s.db.backup(c)
        with MonitorStore(copy) as s:self.assertEqual(s.monitor_readback(),before)
    def test_bad_timestamp(self):
        with MonitorStore(self.path) as s:
            with self.assertRaises(ValueError):s.run_cycle("SYN-CYCLE-A","2024-01-01",[H],cases={H:"HEAD_A"})
    def test_bad_cycle_id(self):
        with MonitorStore(self.path) as s:
            with self.assertRaises(ValueError):s.run_cycle("REAL",stamp(),[H],cases={H:"HEAD_A"})
    def test_no_source(self):
        with MonitorStore(self.path) as s:
            with self.assertRaises(ValueError):s.run_cycle("SYN-CYCLE-A",stamp(),[],cases={})
    def test_false_scope_rejected(self):
        with MonitorStore(self.path) as s:
            with self.assertRaises(ValueError):s.run_cycle("SYN-CYCLE-A",stamp(),[H],allow_index=1,cases={H:"HEAD_A"})

def outcome_test(case,expected,source,idx):
    def test(self):
        with MonitorStore(self.path) as s:
            self.run_one(s,case=case,source=source,index=idx)
            e=self.event(s);self.assertEqual(e["event"],expected);self.assertIsNone(e["fingerprint"])
            self.assertFalse(e["review_required"])
            if expected=="NO_SAFE_CANDIDATE":self.assertEqual(e["candidate_count"],0)
    return test
for case,expected in {
 "INDEX_EMPTY":"NO_SAFE_CANDIDATE","INDEX_DENIED":"NO_SAFE_CANDIDATE","INDEX_EXTERNAL":"NO_SAFE_CANDIDATE",
 "INDEX_PATH":"NO_SAFE_CANDIDATE","INDEX_MIME":"CONTENT_BLOCKED","INDEX_ENCODING":"CONTENT_BLOCKED",
 "INDEX_SIZE_HEADER":"TOO_LARGE","INDEX_SIZE_BODY":"TOO_LARGE","INDEX_DECODE":"PARSE_ERROR","INDEX_PARSE":"PARSE_ERROR",
 "HTTP_404":"HTTP_ERROR","HTTP_429":"HTTP_ERROR","HTTP_503":"HTTP_ERROR","REDIRECT":"REDIRECT_BLOCKED",
 "NETWORK_ERROR":"NETWORK_ERROR"}.items():
    setattr(MonitorTests,"test_outcome_"+case,outcome_test(case,expected,I,True))
def tamper_test(sql):
    def test(self):
        with MonitorStore(self.path) as s:self.run_one(s)
        with sqlite3.connect(self.path) as db:db.execute(sql)
        with self.assertRaisesRegex(StoreError,"MONITOR_INTEGRITY"):MonitorStore(self.path)
    return test
for key,sql in {
 "event":"DELETE FROM monitor_events","state":"DELETE FROM monitor_state",
 "receipt":"UPDATE monitor_cycles SET receipt_hash=printf('%064d',0)",
 "request":"UPDATE monitor_cycles SET request_hash=printf('%064d',0)",
 "registry":"UPDATE monitor_meta SET registry_hash=printf('%064d',0)",
 "sequence":"UPDATE monitor_cycles SET seq=2"}.items():
    setattr(MonitorTests,"test_tamper_"+key,tamper_test(sql))

def test_migration_rollback(self):
    import emi.storage as storage
    with Store(self.path) as s:before=s.verify()
    original=storage.DDL[3]
    with patch.dict(storage.DDL,{3:original+("CREATE TABLE broken(",)}):
        with self.assertRaises(sqlite3.OperationalError):MonitorStore(self.path)
    with Store(self.path) as s:self.assertEqual(s.verify(),before)
    with MonitorStore(self.path) as s:self.assertEqual(s.verify()["schema"],3)

def test_process_crash(self):
    import subprocess,sys,os
    with MonitorStore(self.path) as s:self.run_one(s)
    program="""import os,sys
from emi.monitor_store import MonitorStore
s=MonitorStore(sys.argv[1])
original=s._verify
def crash(v):
    if s.db.execute('SELECT count(*) FROM monitor_events').fetchone()[0]==2:os._exit(77)
    return original(v)
s._verify=crash
s.run_cycle('SYN-CYCLE-2','2024-01-01T06:00:00+00:00',['MON-SYN-HEAD'],cases={'MON-SYN-HEAD':'HEAD_B'})
"""
    proc=subprocess.run([sys.executable,"-B","-c",program,str(self.path)],env={**os.environ,"PYTHONPATH":str(ROOT/"src")},capture_output=True,timeout=20)
    self.assertEqual(proc.returncode,77)
    with MonitorStore(self.path) as s:
        self.assertEqual(s.monitor_readback()["monitor"]["events"],1)
        self.run_one(s,2,6,"HEAD_B")
        self.assertEqual(self.event(s)["event"],"CHANGE_CANDIDATE")

def test_scientific_isolation(self):
    bundle=json.loads((ROOT/"fixtures/integrated.json").read_text())
    with MonitorStore(self.path) as s:
        s.ingest(bundle);before=s.verify()
        self.run_one(s)
        self.assertEqual(s.verify(),before)
        self.assertEqual(s.read("SYN-RUN"),bundle)

MonitorTests.test_migration_rollback=test_migration_rollback
MonitorTests.test_process_crash=test_process_crash
MonitorTests.test_scientific_isolation=test_scientific_isolation
