"""IMP-008: local C0 operational persistence, not a canonical scientific database."""
import json
import re
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from .contracts import Registry, ROOT, canonical_bytes, digest, validate_bundle
from .security import MAX_BYTES, walk
from .scientific import evaluate
from . import monitor
from .monitor_persistence import MONITOR_DDL, registry_hash, verify_monitor
from .identity_persistence import IDENTITY_DDL, verify_identity, initial_head
from .document_identity import registry_hash as identity_registry_hash
from .relation_persistence import RELATION_DDL, replay as verify_relations, initial_head as relation_initial_head
from .document_relations import registry_hash as relation_registry_hash
from jsonschema import Draft202012Validator, FormatChecker

APPLICATION_ID=0x454D4933
CURRENT=5
MAX_RUNS=100
KEYS={"manifest":"run_id","document":"document_id","relation":"relation_id","evidence":"evidence_id","proposal":"proposal_id","validation":"validation_id","batch":"batch_id","receipt":"receipt_id","checkpoint":"checkpoint_id"}
DDL={
1:(
"""CREATE TABLE metadata (id INTEGER PRIMARY KEY CHECK(id=1), registry_hash TEXT NOT NULL CHECK(length(registry_hash)=64), scientific_hash TEXT NOT NULL CHECK(length(scientific_hash)=64), classification TEXT NOT NULL CHECK(classification='C0')) STRICT""",
"""CREATE TABLE migrations (version INTEGER PRIMARY KEY, ddl_hash TEXT NOT NULL CHECK(length(ddl_hash)=64)) STRICT""",
"""CREATE TABLE runs (run_id TEXT PRIMARY KEY, bundle_hash TEXT NOT NULL CHECK(length(bundle_hash)=64), record_count INTEGER NOT NULL CHECK(record_count BETWEEN 1 AND 250)) STRICT""",
"""CREATE TABLE records (record_key TEXT PRIMARY KEY, kind TEXT NOT NULL CHECK(kind IN ('reference','manifest','document','relation','evidence','proposal','validation','batch','receipt','checkpoint')), payload TEXT NOT NULL CHECK(json_valid(payload) AND json_extract(payload,'$.synthetic') IS 1 AND json_extract(payload,'$.classification') IS 'C0' AND json_type(payload,'$.canApply') IS 'false'), payload_hash TEXT NOT NULL CHECK(length(payload_hash)=64), UNIQUE(record_key,kind)) STRICT""",
"""CREATE TABLE run_records (run_id TEXT NOT NULL REFERENCES runs(run_id), ordinal INTEGER NOT NULL CHECK(ordinal>=0), record_key TEXT NOT NULL, kind TEXT NOT NULL, PRIMARY KEY(run_id,ordinal), UNIQUE(run_id,record_key), UNIQUE(run_id,record_key,kind), FOREIGN KEY(record_key,kind) REFERENCES records(record_key,kind)) STRICT""",
"""CREATE TABLE events (event_id TEXT PRIMARY KEY, run_id TEXT NOT NULL UNIQUE REFERENCES runs(run_id), event_type TEXT NOT NULL CHECK(event_type='BUNDLE_STORED'), bundle_hash TEXT NOT NULL CHECK(length(bundle_hash)=64)) STRICT""",
),
2:(
"""CREATE TABLE links (run_id TEXT NOT NULL, src TEXT NOT NULL, src_kind TEXT NOT NULL, role TEXT NOT NULL, dst TEXT NOT NULL, dst_kind TEXT NOT NULL,
PRIMARY KEY(run_id,src,role,dst),
FOREIGN KEY(run_id,src,src_kind) REFERENCES run_records(run_id,record_key,kind),
FOREIGN KEY(run_id,dst,dst_kind) REFERENCES run_records(run_id,record_key,kind),
CHECK((src_kind='relation' AND role IN ('origin','destination') AND dst_kind='document') OR (src_kind='evidence' AND role='document' AND dst_kind='document') OR (src_kind='proposal' AND role='evidence' AND dst_kind='evidence') OR (src_kind='validation' AND role='subject') OR (src_kind='batch' AND role='proposal' AND dst_kind='proposal') OR (src_kind='receipt' AND role='batch' AND dst_kind='batch') OR (src_kind='checkpoint' AND role='run' AND dst_kind='manifest'))) STRICT""",
"""CREATE TABLE evaluations (evaluation_id TEXT PRIMARY KEY, run_id TEXT NOT NULL REFERENCES runs(run_id), request TEXT NOT NULL CHECK(json_valid(request)), request_hash TEXT NOT NULL CHECK(length(request_hash)=64), result TEXT NOT NULL CHECK(json_valid(result) AND json_type(result,'$.canApply') IS 'false' AND json_type(result,'$.scientific_approval') IS 'false' AND json_type(result,'$.publicReleaseAuthorized') IS 'false'), result_hash TEXT NOT NULL CHECK(length(result_hash)=64), UNIQUE(evaluation_id,run_id)) STRICT""",
"""CREATE TABLE evaluation_sources (evaluation_id TEXT NOT NULL, run_id TEXT NOT NULL, row_id TEXT NOT NULL, document_id TEXT NOT NULL, document_kind TEXT NOT NULL CHECK(document_kind='document'), evidence_id TEXT NOT NULL, evidence_kind TEXT NOT NULL CHECK(evidence_kind='evidence'), PRIMARY KEY(evaluation_id,row_id), FOREIGN KEY(evaluation_id,run_id) REFERENCES evaluations(evaluation_id,run_id), FOREIGN KEY(run_id,document_id,document_kind) REFERENCES run_records(run_id,record_key,kind), FOREIGN KEY(run_id,evidence_id,evidence_kind) REFERENCES run_records(run_id,record_key,kind)) STRICT""",
"CREATE INDEX records_kind ON records(kind)",
"CREATE INDEX links_destination ON links(run_id,dst)",
"CREATE INDEX document_content ON records(json_extract(payload,'$.sha256')) WHERE kind='document'",
),
3:MONITOR_DDL,
4:IDENTITY_DDL,
5:RELATION_DDL,
}
class StoreError(ValueError): pass

def kind_key(r,registry):
    kind=registry.validate(r)
    return kind, ("@reference:"+digest(r) if kind=="reference" else r[KEYS[kind]])
def encoded(x): return canonical_bytes(x).decode("ascii")
def project_links(run, entries):
    by_key={key:kind for kind,key,r in entries}
    result=[]
    for kind,key,r in entries:
        pairs=[]
        if kind=="relation":pairs=[("origin",r["origin_id"]),("destination",r["destination_id"])]
        elif kind=="evidence":pairs=[("document",r["document_id"])]
        elif kind=="proposal":pairs=[("evidence",i) for i in r["evidence_ids"]]
        elif kind=="validation":pairs=[("subject",r["subject_id"])]
        elif kind=="batch":pairs=[("proposal",i) for i in r["proposal_ids"]]
        elif kind=="receipt":pairs=[("batch",r["batch_id"])]
        elif kind=="checkpoint":pairs=[("run",r["run_id"])]
        for role,dst in pairs:
            if dst not in by_key: raise StoreError("LINK_TARGET_MISSING")
            result.append((run,key,kind,role,dst,by_key[dst]))
    return sorted(result)

class Store:
    """Local-only store. All methods accept only controlled synthetic bundles."""
    def __init__(self,path,*,target=2,timeout=5.0):
        if type(target) is not int or not 1<=target<=CURRENT: raise StoreError("SCHEMA_TARGET")
        p=Path(path)
        if p.name==":memory:" or p.suffix not in (".sqlite",".sqlite3",".db") or p.is_symlink() or not p.parent.is_dir(): raise StoreError("INVALID_PATH")
        self.registry=Registry()
        self.catalog=json.loads((ROOT/"contracts/scientific-metrics.json").read_text())
        self.scientific_hash=digest(self.catalog)
        schema=json.loads((ROOT/"contracts/scientific-request.schema.json").read_text())
        Draft202012Validator.check_schema(schema)
        self.scientific_validator=Draft202012Validator(schema,format_checker=FormatChecker())
        self.db=sqlite3.connect(p,timeout=timeout,isolation_level=None)
        try:
            self.db.execute("PRAGMA foreign_keys=ON")
            self.db.execute("PRAGMA synchronous=FULL")
            self.db.execute("PRAGMA trusted_schema=OFF")
            self._migrate(target)
        except BaseException:
            self.db.close();raise
    def close(self):self.db.close()
    def __enter__(self):return self
    def __exit__(self,*args):self.close()
    @contextmanager
    def _tx(self,write=True):
        self.db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
        try:
            yield
            self.db.execute("COMMIT")
        except BaseException:
            if self.db.in_transaction:self.db.execute("ROLLBACK")
            raise
    def _version(self):return self.db.execute("PRAGMA user_version").fetchone()[0]
    def _migrate(self,target):
        with self._tx():
            version=self._version()
            app=self.db.execute("PRAGMA application_id").fetchone()[0]
            if version==0:
                if app!=0 or self.db.execute("SELECT name FROM sqlite_master WHERE name NOT LIKE 'sqlite_%'").fetchone():raise StoreError("FOREIGN_DATABASE")
                self.db.execute(f"PRAGMA application_id={APPLICATION_ID}")
            elif app!=APPLICATION_ID:raise StoreError("FOREIGN_DATABASE")
            if version>target:raise StoreError("DOWNGRADE_OR_FUTURE_SCHEMA")
            if version:self._verify(version)
            for v in range(version+1,target+1):
                for sql in DDL[v]:self.db.execute(sql)
                if v==1:
                    self.db.execute("INSERT INTO metadata VALUES (1,?,?,'C0')",(self.registry.digest,self.scientific_hash))
                if v==2:
                    for run, in self.db.execute("SELECT run_id FROM runs ORDER BY run_id").fetchall():
                        self._insert_links(run,self._entries(self._read(run)))
                if v==3:
                    self.db.execute("INSERT INTO monitor_meta VALUES (1,?)",(registry_hash(),))
                if v==4:
                    self.db.execute("INSERT INTO identity_meta VALUES (1,?,0,?)",(identity_registry_hash(),initial_head()))
                if v==5:
                    self.db.execute("INSERT INTO relation_meta VALUES (1,?,0,?)",(relation_registry_hash(),relation_initial_head()))
                self.db.execute("INSERT INTO migrations VALUES (?,?)",(v,digest(DDL[v])))
                self.db.execute(f"PRAGMA user_version={v}")
                self._verify(v)
    def _entries(self,records):
        return [(*kind_key(r,self.registry),r) for r in records]
    def _read(self,run):
        rows=self.db.execute("""SELECT m.ordinal,m.record_key,m.kind,r.payload,r.payload_hash FROM run_records m JOIN records r USING(record_key,kind) WHERE m.run_id=? ORDER BY m.ordinal""",(run,)).fetchall()
        output=[]
        for i,(ordinal,key,kind,payload,h) in enumerate(rows):
            try:r=json.loads(payload)
            except ValueError as exc:raise StoreError("PAYLOAD_CORRUPT") from exc
            if ordinal!=i or encoded(r)!=payload or digest(r)!=h or kind_key(r,self.registry)!=(kind,key):raise StoreError("RECORD_INTEGRITY")
            output.append(r)
        return output
    def _insert_links(self,run,entries):
        self.db.executemany("INSERT INTO links VALUES (?,?,?,?,?,?)",project_links(run,entries))
    def _verify(self,version):
        if not 1<=version<=CURRENT or self.db.execute("PRAGMA application_id").fetchone()!=(APPLICATION_ID,):raise StoreError("SCHEMA_INTEGRITY")
        if self.db.execute("PRAGMA foreign_keys").fetchone()!=(1,):raise StoreError("FOREIGN_KEYS_DISABLED")
        if self.db.execute("PRAGMA integrity_check").fetchall()!=[("ok",)] or self.db.execute("PRAGMA foreign_key_check").fetchone():raise StoreError("DATABASE_INTEGRITY")
        if self.db.execute("SELECT * FROM metadata").fetchall()!=[(1,self.registry.digest,self.scientific_hash,"C0")]:raise StoreError("REFERENCE_MISMATCH")
        if self.db.execute("SELECT * FROM migrations ORDER BY version").fetchall()!=[(v,digest(DDL[v])) for v in range(1,version+1)]:raise StoreError("MIGRATION_HISTORY")
        expected_tables={"metadata","migrations","runs","records","run_records","events"}|({"links","evaluations","evaluation_sources"} if version>=2 else set())
        if version>=3:expected_tables.update({"monitor_meta","monitor_cycles","monitor_events","monitor_state"})
        if version>=4:expected_tables.update({"identity_meta","identity_blobs","identity_observations"})
        if version>=5:expected_tables.update({"relation_meta","relation_candidates","relation_events"})
        tables={x[0] for x in self.db.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")}
        if tables!=expected_tables:raise StoreError("SCHEMA_INTEGRITY")
        # Compare declared DDL (including indexes and constraints) to actual SQLite schema.
        expected_sql={sql for v in range(1,version+1) for sql in DDL[v]}
        actual_sql={x[0] for x in self.db.execute("SELECT sql FROM sqlite_master WHERE sql IS NOT NULL AND name NOT LIKE 'sqlite_%'")}
        if actual_sql!=expected_sql:raise StoreError("SCHEMA_INTEGRITY")
        runs=self.db.execute("SELECT * FROM runs ORDER BY run_id").fetchall()
        if len(runs)>MAX_RUNS:raise StoreError("STORE_LIMIT")
        if self.db.execute("SELECT 1 FROM records r WHERE NOT EXISTS (SELECT 1 FROM run_records m WHERE m.record_key=r.record_key)").fetchone():raise StoreError("ORPHAN_RECORD")
        expected_events=[]
        for run,h,n in runs:
            records=self._read(run)
            validate_bundle(records,self.registry)
            entries=self._entries(records)
            manifest=next(r for k,i,r in entries if k=="manifest")
            if manifest["run_id"]!=run or n!=len(records) or h!=digest(records):raise StoreError("BUNDLE_INTEGRITY")
            expected_events.append(("SYN-EVENT-"+digest({"run":run,"bundle":h}),run,"BUNDLE_STORED",h))
            if version>=2:
                actual=self.db.execute("SELECT * FROM links WHERE run_id=? ORDER BY src,role,dst",(run,)).fetchall()
                if sorted(actual)!=project_links(run,entries):raise StoreError("LINK_INTEGRITY")
        if sorted(self.db.execute("SELECT * FROM events").fetchall())!=sorted(expected_events):raise StoreError("EVENT_INTEGRITY")
        if version>=2:
            if self.db.execute("SELECT count(*) FROM evaluations").fetchone()[0]>MAX_RUNS*10:raise StoreError("STORE_LIMIT")
            for eid,run,req,rh,result,oh in self.db.execute("SELECT * FROM evaluations"):
                request=json.loads(req); output=json.loads(result)
                if not self._eval_id(eid) or encoded(request)!=req or digest(request)!=rh or encoded(output)!=result or digest(output)!=oh:raise StoreError("EVALUATION_INTEGRITY")
                actual, refs=self._evaluate(eid,run,request)
                if actual!=output or sorted(refs)!=sorted(self.db.execute("SELECT * FROM evaluation_sources WHERE evaluation_id=?",(eid,)).fetchall()):raise StoreError("EVALUATION_INTEGRITY")
        if version>=3:
            try:verify_monitor(self.db)
            except (ValueError,TypeError,KeyError) as exc:raise StoreError("MONITOR_INTEGRITY") from exc
        if version>=4:
            try:verify_identity(self.db)
            except (ValueError,TypeError,KeyError) as exc:raise StoreError("IDENTITY_INTEGRITY") from exc
        if version>=5:
            try:verify_relations(self.db)
            except (ValueError,TypeError,KeyError) as exc:raise StoreError("RELATION_INTEGRITY") from exc
        return {"schema":version,"runs":len(runs),"records":self.db.execute("SELECT count(*) FROM records").fetchone()[0],"memberships":self.db.execute("SELECT count(*) FROM run_records").fetchone()[0],"events":len(expected_events),"links":self.db.execute("SELECT count(*) FROM links").fetchone()[0] if version>=2 else None,"evaluations":self.db.execute("SELECT count(*) FROM evaluations").fetchone()[0] if version>=2 else None,"canApply":False,"scientific_approval":False}
    def verify(self):
        with self._tx(False):return self._verify(self._version())
    def read(self,run):
        with self._tx(False):
            self._verify(self._version())
            if not self.db.execute("SELECT 1 FROM runs WHERE run_id=?",(run,)).fetchone():raise StoreError("UNKNOWN_RUN")
            return self._read(run)
    def ingest(self,records):
        # Freeze caller input once, before transaction: no mutable references retained.
        walk(records)
        raw=canonical_bytes(records)
        if len(raw)>MAX_BYTES:raise StoreError("BUNDLE_LIMIT")
        records=json.loads(raw)
        validate_bundle(records,self.registry)
        entries=self._entries(records)
        run=next(r["run_id"] for k,i,r in entries if k=="manifest")
        h=digest(records)
        with self._tx():
            v=self._version();self._verify(v)
            old=self.db.execute("SELECT bundle_hash FROM runs WHERE run_id=?",(run,)).fetchone()
            if old:
                if old!=(h,) or self._read(run)!=records:raise StoreError("RUN_CONFLICT")
                return {"status":"REPLAY","run_id":run,"added":0,"canApply":False,"scientific_approval":False}
            if self.db.execute("SELECT count(*) FROM runs").fetchone()[0]>=MAX_RUNS:raise StoreError("STORE_LIMIT")
            self.db.execute("INSERT INTO runs VALUES (?,?,?)",(run,h,len(records)))
            added=0
            for pos,(kind,key,r) in enumerate(entries):
                if v>=2 and self.db.execute("SELECT 1 FROM evaluations WHERE evaluation_id=?",(key,)).fetchone():raise StoreError("IDENTITY_CONFLICT")
                payload=encoded(r);sig=digest(r)
                existing=self.db.execute("SELECT kind,payload,payload_hash FROM records WHERE record_key=?",(key,)).fetchone()
                if existing:
                    if existing!=(kind,payload,sig):raise StoreError("IDENTITY_CONFLICT")
                else:
                    self.db.execute("INSERT INTO records VALUES (?,?,?,?)",(key,kind,payload,sig));added+=1
                self.db.execute("INSERT INTO run_records VALUES (?,?,?,?)",(run,pos,key,kind))
            if v>=2:self._insert_links(run,entries)
            self.db.execute("INSERT INTO events VALUES (?,?,?,?)",("SYN-EVENT-"+digest({"run":run,"bundle":h}),run,"BUNDLE_STORED",h))
            self._verify(v)
            return {"status":"STORED","run_id":run,"added":added,"canApply":False,"scientific_approval":False}

    @staticmethod
    def _eval_id(eid):
        return isinstance(eid,str) and re.fullmatch(r"SYN-EVAL-[A-Z0-9][A-Z0-9-]{0,48}",eid) is not None
    def _evaluate(self,eid,run,request):
        if not self.scientific_validator.is_valid(request):raise StoreError("SCIENTIFIC_REQUEST_SCHEMA")
        if self.db.execute("SELECT 1 FROM records WHERE record_key=?",(eid,)).fetchone():raise StoreError("IDENTITY_CONFLICT")
        entries={key:(kind,r) for kind,key,r in self._entries(self._read(run))}
        refs=[]; seen=set()
        for row in request["rows"]:
            source=row["source"];ev=row["evidence"];rid=row["id"]
            if rid in seen:raise StoreError("EVALUATION_DUPLICATE_ROW")
            seen.add(rid)
            if source not in entries or entries[source][0]!="document" or ev not in entries or entries[ev][0]!="evidence" or entries[ev][1]["document_id"]!=source:raise StoreError("EVALUATION_SOURCE_LINK")
            refs.append((eid,run,rid,source,"document",ev,"evidence"))
        return evaluate(request,self.catalog),refs
    def save_evaluation(self,eid,run,request):
        """Persist a C0 request and deterministically recomputed output, never a caller-supplied result."""
        if not self._eval_id(eid):raise StoreError("EVALUATION_ID")
        # Schema is closed; signed decimal strings are intentionally allowed by F02.
        try:raw=canonical_bytes(request)
        except (ValueError,TypeError,RecursionError) as exc:raise StoreError("SCIENTIFIC_REQUEST_SCHEMA") from exc
        if len(raw)>MAX_BYTES:raise StoreError("BUNDLE_LIMIT")
        request=json.loads(raw)
        with self._tx():
            v=self._version();self._verify(v)
            if v<2:raise StoreError("SCHEMA_TARGET")
            if not self.db.execute("SELECT 1 FROM runs WHERE run_id=?",(run,)).fetchone():raise StoreError("UNKNOWN_RUN")
            output,refs=self._evaluate(eid,run,request)
            h=digest(request)
            old=self.db.execute("SELECT run_id, request_hash,request FROM evaluations WHERE evaluation_id=?",(eid,)).fetchone()
            if old:
                if old!=(run,h,encoded(request)):raise StoreError("EVALUATION_CONFLICT")
                return {"status":"REPLAY","result":output,"canApply":False}
            if self.db.execute("SELECT count(*) FROM evaluations").fetchone()[0]>=MAX_RUNS*10:raise StoreError("STORE_LIMIT")
            self.db.execute("INSERT INTO evaluations VALUES (?,?,?,?,?,?)",(eid,run,encoded(request),h,encoded(output),digest(output)))
            self.db.executemany("INSERT INTO evaluation_sources VALUES (?,?,?,?,?,?,?)",refs)
            self._verify(v)
            return {"status":"STORED","result":output,"canApply":False}
    def read_evaluation(self,eid):
        with self._tx(False):
            v=self._version();self._verify(v)
            if v<2:raise StoreError("SCHEMA_TARGET")
            row=self.db.execute("SELECT request,result FROM evaluations WHERE evaluation_id=?",(eid,)).fetchone()
            if row is None:raise StoreError("UNKNOWN_EVALUATION")
            return {"request":json.loads(row[0]),"result":json.loads(row[1])}
