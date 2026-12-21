"""IMP-011: append-only synthetic proposals and simulated review decisions."""
import json
from .storage import Store,StoreError
from .identity_store import IdentityStore
from .contracts import canonical_bytes,digest
from . import document_relations as r
from .relation_persistence import replay,row,next_head,observations

class RelationStore(IdentityStore):
    def __init__(self,path,*,timeout=5.0):
        Store.__init__(self,path,target=5,timeout=timeout)

    def propose_relation(self,event_id,origin,destination,kind,scope,basis,recorded_at,*,effective_on=None,provenance,claims=None):
        return self._record(r.proposal(event_id,origin,destination,kind,scope,basis,recorded_at,effective_on,provenance,{} if claims is None else claims))

    def review_relation(self,event_id,relation_id,decision,reviewer,reason,recorded_at,*,previous_review=None):
        return self._record(r.review(event_id,relation_id,decision,reviewer,reason,recorded_at,previous_review))

    def _record(self,req):
        req=json.loads(canonical_bytes(req))
        with self._tx():
            self._verify(5)
            old=self.db.execute("SELECT request_hash,result FROM relation_events WHERE event_id=?",(req["event_id"],)).fetchone()
            if old:
                if old[0]!=digest(req):raise StoreError("REL_ID_CONFLICT")
                return {"status":"REPLAY","new_events":0,"result":json.loads(old[1])}
            rel,rows=replay(self.db)
            if len(rows)>=r.MAX_EVENTS:raise StoreError("REL_LIMIT")
            out=r.project(req,observations(self.db),rel)
            if req["action"]=="PROPOSE":
                self.db.execute("INSERT INTO relation_candidates VALUES (?,?,?)",(req["event_id"],req["origin"],req["destination"]))
            stored=row(len(rows)+1,req,out)
            self.db.execute("INSERT INTO relation_events VALUES (?,?,?,?,?,?,?,?)",stored)
            head=self.db.execute("SELECT head_hash FROM relation_meta WHERE id=1").fetchone()[0]
            self.db.execute("UPDATE relation_meta SET head_seq=?,head_hash=? WHERE id=1",(len(rows)+1,next_head(head,stored)))
            self._verify(5)
            return {"status":"COMMITTED","new_events":1,"result":out}

    def relation_readback(self):
        with self._tx(False):
            storage=self._verify(5)
            rel,rows=replay(self.db)
            summary={"candidates":len(rel),"events":len(rows),"reviews":sum(x[3]=="REVIEW" for x in rows),
                     "pending":sum(x["state"]=="PENDENTE_REVISAO" for x in rel.values()),
                     "confirmed_simulated":sum(x["state"]=="CONFIRMADA_SIMULACAO" for x in rel.values()),
                     "rejected_simulated":sum(x["state"]=="REJEITADA_SIMULACAO" for x in rel.values())}
            return {"storage":storage,"relations":summary,"states":rel,
                    "history":[{"request":json.loads(x[4]),"result":json.loads(x[6])} for x in rows],
                    "network_requests":0,**r.GUARDS}
