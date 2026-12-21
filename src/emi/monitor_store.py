"""Local simulated TMO-008 monitor integrated with IMP-008 Store."""
import json
from .storage import Store, StoreError
from . import monitor as m
from .monitor_persistence import encode, receipt, event_rows, state_rows, verify_monitor
from .contracts import digest

class MonitorStore(Store):
    def __init__(self,path,*,timeout=5.0):
        super().__init__(path,target=3,timeout=timeout)

    def run_cycle(self,cycle_id,checked_at,source_ids,*,allow_index=False,cases):
        req=m.intent(cycle_id,checked_at,source_ids,allow_index,cases)
        with self._tx():
            self._verify(self._version())
            old=self.db.execute("SELECT request_hash,receipt FROM monitor_cycles WHERE cycle_id=?",(cycle_id,)).fetchone()
            if old:
                if old[0]!=digest(req):raise StoreError("MON_CYCLE_CONFLICT")
                return {"status":"REPLAY","receipt":json.loads(old[1]),"new_attempts":0}
            meta= self.db.execute("SELECT count(*) FROM monitor_cycles").fetchone()[0]
            if meta>=m.MAX_CYCLES:raise StoreError("MON_CYCLE_LIMIT")
            last=self.db.execute("SELECT request FROM monitor_cycles ORDER BY seq DESC LIMIT 1").fetchone()
            if last and json.loads(last[0])["checked_at"]>checked_at:raise StoreError("MON_CLOCK_ROLLBACK")
            states={(source,mode):json.loads(payload) for source,mode,payload,_ in self.db.execute("SELECT * FROM monitor_state")}
            due_count=sum(m.due(states.get((i,m.mode_for(i,allow_index)),{}),checked_at) for i in req["sources"])
            if self.db.execute("SELECT count(*) FROM monitor_events").fetchone()[0]+due_count>m.MAX_EVENTS:raise StoreError("MON_EVENT_LIMIT")
            events,skipped=m.project(req,states)
            rec=receipt(req,events,skipped)
            self.db.execute("INSERT INTO monitor_cycles VALUES (?,?,?,?,?,?)",(meta+1,cycle_id,encode(req),digest(req),encode(rec),digest(rec)))
            self.db.executemany("INSERT INTO monitor_events VALUES (?,?,?,?,?,?)",event_rows(req,events))
            self.db.executemany("INSERT INTO monitor_state VALUES (?,?,?,?) ON CONFLICT(source_id,mode) DO UPDATE SET payload=excluded.payload,payload_hash=excluded.payload_hash",state_rows(states))
            self._verify(self._version())
            return {"status":"COMMITTED","receipt":rec,"new_attempts":len(events)}

    def monitor_readback(self):
        with self._tx(False):
            scientific=self._verify(self._version())
            summary=verify_monitor(self.db)
            return {"storage":scientific,"monitor":summary,
                    "events":[json.loads(row[0]) for row in self.db.execute("SELECT e.payload FROM monitor_events e JOIN monitor_cycles c USING(cycle_id) ORDER BY c.seq,e.ordinal")],
                    "states":[{"source_id":i,"mode":mode,**json.loads(p)} for i,mode,p,_ in self.db.execute("SELECT * FROM monitor_state ORDER BY source_id,mode")],
                    "canApply":False,"scientific_approval":False,"publicReleaseAuthorized":False,"network_requests":0}
