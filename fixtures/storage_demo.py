"""Local synthetic readback demonstration; leaves no persistent database."""
import json
import sqlite3
import tempfile
from pathlib import Path
from emi.storage import Store
from emi.contracts import ROOT

def main():
    bundle=json.loads((ROOT/"fixtures/integrated.json").read_text())
    cases=json.loads((ROOT/"fixtures/scientific_cases.json").read_text())
    request=next(c["request"] for c in cases if c["id"]=="MT001-unit-block")
    request["rows"][0].update(source="SYN-DOC-A",evidence="SYN-EV-A",value="40")
    with tempfile.TemporaryDirectory() as d:
        p=Path(d)/"synthetic.sqlite"
        with Store(p,target=1) as s:
            first=s.ingest(bundle);v1=s.verify()
        with Store(p) as s:
            v2=s.verify();assert s.read("SYN-RUN")==bundle
            replay=s.ingest(bundle)
            evaluation=s.save_evaluation("SYN-EVAL-A","SYN-RUN",request)
            assert evaluation["result"]["code"]=="UNIT_CONFLICT_MC001"
            assert s.save_evaluation("SYN-EVAL-A","SYN-RUN",request)["status"]=="REPLAY"
            final=s.verify()
            backup=Path(d)/"isolated-copy.sqlite"
            with sqlite3.connect(backup) as dest:s.db.backup(dest)
        with Store(backup) as clone:
            assert clone.verify()==final
            assert clone.read("SYN-RUN")==bundle
            assert clone.read_evaluation("SYN-EVAL-A")["result"]==evaluation["result"]
        print(json.dumps({"first":first,"v1":v1,"v2":v2,"replay":replay,"evaluation_code":evaluation["result"]["code"],"final":final,"backup_readback":"OK","db_files_delivered":0},indent=2,sort_keys=True))
if __name__=="__main__":main()
