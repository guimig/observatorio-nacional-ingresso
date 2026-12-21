"""IMP-010 local immutable observation store; no scientific document creation or merge."""
import json
from .storage import Store,StoreError
from .monitor_store import MonitorStore
from .contracts import digest
from . import document_identity as ident
from .identity_persistence import row,verify_identity,next_head

class IdentityStore(MonitorStore):
    def __init__(self,path,*,timeout=5.0):
        Store.__init__(self,path,target=4,timeout=timeout)

    def observe_document(self,observation_id,source,case,logical,*,observed_at):
        req=ident.request(observation_id,source,case,logical,observed_at)
        with self._tx():
            self._verify(self._version())
            old=self.db.execute("SELECT request_hash,result FROM identity_observations WHERE observation_id=?",(observation_id,)).fetchone()
            if old:
                if old[0]!=digest(req):raise StoreError("IDENTITY_ID_CONFLICT")
                return {"status":"REPLAY","new_observations":0,"new_binary":0,"result":json.loads(old[1])}
            count=self.db.execute("SELECT count(*) FROM identity_observations").fetchone()[0]
            if count>=ident.MAX_OBSERVATIONS:raise StoreError("IDENTITY_LIMIT")
            previous=[json.loads(x[0]) for x in self.db.execute("SELECT result FROM identity_observations ORDER BY seq")]
            out=ident.project(req,previous)
            added=self.db.execute("INSERT INTO identity_blobs VALUES (?,?) ON CONFLICT(sha256) DO NOTHING",(out["sha256"],out["size_bytes"])).rowcount
            stored=row(count+1,req,out)
            self.db.execute("INSERT INTO identity_observations VALUES (?,?,?,?,?,?,?,?,?)",stored)
            head=self.db.execute("SELECT head_hash FROM identity_meta WHERE id=1").fetchone()[0]
            self.db.execute("UPDATE identity_meta SET head_seq=?,head_hash=? WHERE id=1",(count+1,next_head(head,stored)))
            self._verify(self._version())
            return {"status":"COMMITTED","new_observations":1,"new_binary":added,"result":out}

    def identity_readback(self):
        with self._tx(False):
            storage=self._verify(self._version())
            summary=verify_identity(self.db)
            observations=[{"request":json.loads(q),"result":json.loads(r)} for q,r in self.db.execute("SELECT request,result FROM identity_observations ORDER BY seq")]
            return {"storage":storage,"identity":summary,"observations":observations,
                    "network_requests":0,**ident.GUARDS}

    def declared_hash_candidates(self,sha256):
        """F01 SHA is declared metadata alone; do not count as verified binary content."""
        import re
        if type(sha256) is not str or not re.fullmatch(r"[0-9a-f]{64}",sha256):raise ValueError("IDENTITY_HASH")
        with self._tx(False):
            self._verify(self._version())
            rows=self.db.execute("SELECT record_key FROM records WHERE kind='document' AND json_extract(payload,'$.sha256')=? ORDER BY record_key",(sha256,)).fetchall()
            return {"status":"DECLARED_ONLY","document_ids":[x[0] for x in rows],**ident.GUARDS}
