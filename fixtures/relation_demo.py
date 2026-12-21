"""Offline synthetic relation chain and review history, no scientific update."""
import json
import sqlite3
from tempfile import TemporaryDirectory
from pathlib import Path
from emi.identity_store import IdentityStore
from emi.relation_store import RelationStore
ROOT=Path(__file__).resolve().parents[1]
A,B,C,D,E=("SYN-OBS-"+x for x in "ABCDE")
STAMP="2024-02-01T00:00:00+00:00"; LATER="2024-02-02T00:00:00+00:00"
meta=dict(institution="SYN-IF-A",act_type="EDITAL",act_number="SYN-A",act_year=2024,version="SYN-V1",scope="SYN-SCOPE",temporal="2024-01-01")
scope={"context":"SYN-OFFER-A","fields":["SYN-VAGAS"]}
prov={"SYN-VAGAS":{"origin_locator":"SYN-PAGE-B","destination_locator":"SYN-PAGE-A"}}
with TemporaryDirectory() as d:
    path=Path(d)/"demo.sqlite";copy=Path(d)/"copy.sqlite"
    bundle=json.loads((ROOT/"fixtures/integrated.json").read_text())
    with IdentityStore(path) as s:
        s.ingest(bundle);s.run_cycle("SYN-CYCLE-1",STAMP,["MON-SYN-HEAD"],cases={"MON-SYN-HEAD":"HEAD_A"})
        for i,case,m in [(A,"PDF_A",meta),(B,"PDF_B",{**meta,"act_type":"RETIFICACAO","act_number":"SYN-B","temporal":"2024-01-02"}),
            (C,"PDF_A_REENCODED",{**meta,"version":"SYN-V2","temporal":"2024-01-03"}),
            (D,"PDF_A",{**meta,"version":"SYN-V3","temporal":"2024-01-04"}),(E,"HTML_A",{**meta,"act_type":"OUTRO","temporal":None})]:
            s.observe_document(i,"https://example.invalid/"+i,case,m,observed_at=STAMP)
        initial=s.identity_readback();monitor=s.monitor_readback()
    def prop(s,n,a,b,kind,claims=None,basis="REFERENCIA_EXPLICITA_SINTETICA"):
        return s.propose_relation("SYN-REL-"+str(n),a,b,kind,scope,basis,STAMP,provenance=prov,claims=claims)
    def rev(s,n,rid,dec="CONFIRMAR_SIMULACAO",prev=None):
        return s.review_relation("SYN-REV-"+str(n),"SYN-REL-"+str(rid),dec,"SYN-REVIEWER","SYN-REASON",LATER,previous_review=prev)
    with RelationStore(path) as s:
        migrated=s.identity_readback()
        assert migrated=={**initial,"storage":{**initial["storage"],"schema":5}}
        prop(s,1,B,A,"RETIFICA_PARCIAL");rev(s,1,1)
        prop(s,2,C,A,"VERSAO_POSTERIOR");rev(s,2,2)
        prop(s,3,D,C,"REPUBLICACAO");rev(s,3,3)
        prop(s,4,E,A,"ANEXO");rev(s,4,4,"REJEITAR")
        prop(s,5,B,A,"DIVERGENCIA",{"SYN-VAGAS":{"origin":36,"destination":40}},"COMPARACAO_SINTETICA");rev(s,5,5)
        prop(s,6,D,A,"CONSOLIDACAO_CANDIDATA");rev(s,6,6,"MANTER_PENDENTE")
        rev(s,7,3,"MANTER_PENDENTE",prev="SYN-REV-3")
    with RelationStore(path) as s:
        replay=prop(s,1,B,A,"RETIFICA_PARCIAL");assert replay["new_events"]==0
        readback=s.relation_readback();assert s.identity_readback()==migrated
        assert s.read("SYN-RUN")==bundle
        assert s.monitor_readback()=={**monitor,"storage":{**monitor["storage"],"schema":5}}
        with sqlite3.connect(copy) as c:s.db.backup(c)
    with RelationStore(copy) as s:assert s.relation_readback()==readback
    print(json.dumps({"initial":initial,"migrated":migrated,"readback":readback,"replay":replay,"backup_equal":True},indent=2,sort_keys=True))
