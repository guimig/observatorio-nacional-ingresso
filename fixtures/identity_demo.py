"""Synthetic identity readback, including migration and preservation of prior data."""
import json
import sqlite3
from pathlib import Path
from tempfile import TemporaryDirectory
from emi.monitor_store import MonitorStore
from emi.identity_store import IdentityStore
ROOT=Path(__file__).resolve().parents[1]
stamp="2024-01-01T00:00:00+00:00"
meta=dict(institution="SYN-IF-A",act_type="EDITAL",act_number="SYN-A",act_year=2024,version="SYN-V1",scope="SYN-SCOPE",temporal="2024-01-01")
url="https://example.invalid/doc";mirror="https://mirror.example.invalid/doc"
with TemporaryDirectory() as tmp:
    path=Path(tmp)/"demo.sqlite";copy=Path(tmp)/"copy.sqlite"
    bundle=json.loads((ROOT/"fixtures/integrated.json").read_text())
    with MonitorStore(path) as s:
        s.ingest(bundle)
        s.run_cycle("SYN-CYCLE-A",stamp,["MON-SYN-HEAD"],cases={"MON-SYN-HEAD":"HEAD_A"})
        initial=s.monitor_readback()
    def obs(s,n,source,case,logical=meta):
        return s.observe_document(f"SYN-OBS-{n}",source,case,logical,observed_at=stamp)
    with IdentityStore(path) as s:
        migrated=s.monitor_readback()
        assert migrated=={**initial,"storage":{**initial["storage"],"schema":4}}
        receipts=[obs(s,1,url,"PDF_A"),obs(s,2,mirror,"PDF_A"),obs(s,3,url,"PDF_B"),
                  obs(s,4,url,"PDF_A_REENCODED",{**meta,"version":"SYN-V2"}),obs(s,5,mirror,"PDF_A",{**meta,"scope":None}),
                  obs(s,6,"https://example.invalid/alternative","PDF_A",{**meta,"institution":"SYN-IF-B"})]
    with IdentityStore(path) as s:
        replay=obs(s,1,url,"PDF_A")
        assert replay["status"]=="REPLAY" and replay["new_binary"]==0 and replay["new_observations"]==0
        readback=s.identity_readback()
        assert s.read("SYN-RUN")==bundle and s.monitor_readback()==migrated
        with sqlite3.connect(copy) as c:s.db.backup(c)
    with IdentityStore(copy) as s:assert s.identity_readback()==readback
    print(json.dumps({"initial":initial,"migrated":migrated,"receipts":receipts,"replay":replay,
        "readback":readback,"backup_equal":True},indent=2,sort_keys=True))
