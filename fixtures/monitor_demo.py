"""Offline synthetic scenario; no static DB distributed."""
import json
import sqlite3
from pathlib import Path
from tempfile import TemporaryDirectory
from emi.storage import Store
from emi.monitor_store import MonitorStore
ROOT=Path(__file__).resolve().parents[1]
H,I="MON-SYN-HEAD","MON-SYN-INDEX"
with TemporaryDirectory() as d:
    p=Path(d)/"synthetic.sqlite"; backup=Path(d)/"backup.sqlite"
    bundle=json.loads((ROOT/"fixtures/integrated.json").read_text())
    with Store(p) as s:
        s.ingest(bundle); initial=s.verify()
    def cycle(s,n,h,cases,index=False):
        return s.run_cycle(f"SYN-CYCLE-{n}",f"2024-01-01T{h:02}:00:00+00:00",list(cases),allow_index=index,cases=cases)
    with MonitorStore(p) as s:
        migrated=s.verify()
        first=cycle(s,1,0,{H:"HEAD_A",I:"INDEX_A"},True)
        skip=cycle(s,2,1,{H:"HEAD_B"})
        failure=cycle(s,3,6,{H:"HTTP_429",I:"INDEX_DUPLICATE"},True)
    with MonitorStore(p) as s:
        change=cycle(s,4,12,{H:"HEAD_B"})
        replay=cycle(s,4,12,{H:"HEAD_B"})
        read=s.monitor_readback()
        assert s.read("SYN-RUN")==bundle
        with sqlite3.connect(backup) as b:s.db.backup(b)
    with MonitorStore(backup) as s:assert s.monitor_readback()==read
    print(json.dumps({"initial":initial,"migrated":migrated,"first":first,"skip":skip,"failure":failure,"change":change,"replay":replay,"readback":read,"backup_equal":True},indent=2,sort_keys=True))
