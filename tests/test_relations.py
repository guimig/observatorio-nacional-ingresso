import json
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from concurrent.futures import ThreadPoolExecutor
from emi.relation_store import RelationStore
from emi.identity_store import IdentityStore
from emi.storage import StoreError
from emi import document_relations as r
ROOT=Path(__file__).resolve().parents[1]
STAMP="2024-02-01T00:00:00+00:00"
LATER="2024-02-02T00:00:00+00:00"
A="SYN-OBS-A";B="SYN-OBS-B";C="SYN-OBS-C";D="SYN-OBS-D";E="SYN-OBS-E"
META=dict(institution="SYN-IF-A",act_type="EDITAL",act_number="SYN-A",act_year=2024,version="SYN-V1",scope="SYN-SCOPE",temporal="2024-01-01")
SCOPE={"context":"SYN-CONTEXT","fields":["SYN-VAGAS"]}
PROV={"SYN-VAGAS":{"origin_locator":"SYN-PAGE-B","destination_locator":"SYN-PAGE-A"}}
CLAIMS={"SYN-VAGAS":{"origin":36,"destination":40}}
EXPLICIT="REFERENCIA_EXPLICITA_SINTETICA"
def seed(s):
    for oid,case,meta in [
        (A,"PDF_A",META),
        (B,"PDF_B",{**META,"act_type":"RETIFICACAO","act_number":"SYN-B","temporal":"2024-01-02"}),
        (C,"PDF_A_REENCODED",{**META,"version":"SYN-V2","temporal":"2024-01-03"}),
        (D,"PDF_A",{**META,"version":"SYN-V3","temporal":"2024-01-04"}),
        (E,"HTML_A",{**META,"act_type":"OUTRO","temporal":None}),
    ]:s.observe_document(oid,"https://example.invalid/"+oid,case,meta,observed_at=STAMP)
class RelTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.path=Path(self.tmp.name)/"test.sqlite"
        with IdentityStore(self.path) as s:seed(s)
    def prop(self,s,n=1,origin=B,dest=A,kind="RETIFICA_PARCIAL",scope=SCOPE,basis=EXPLICIT,prov=PROV,claims=None,stamp=STAMP,effective=None):
        return s.propose_relation("SYN-REL-"+str(n),origin,dest,kind,scope,basis,stamp,provenance=prov,claims=claims,effective_on=effective)
    def review(self,s,n=1,rid="SYN-REL-1",decision="CONFIRMAR_SIMULACAO",prev=None,stamp=LATER):
        return s.review_relation("SYN-REV-"+str(n),rid,decision,"SYN-REVIEWER","SYN-REASON",stamp,previous_review=prev)
    def test_pending_provenance(self):
        with RelationStore(self.path) as s:
            o=self.prop(s)["result"];self.assertEqual(o["state"],"PENDENTE_REVISAO");self.assertEqual(o["quality"],"QD06")
            self.assertEqual(o["origin"]["observation_id"],B);self.assertEqual(o["destination"]["observation_id"],A)
            self.assertEqual(s.relation_readback()["history"][0]["request"]["provenance"],PROV)
            self.assertFalse(o["same_binary_proves_relation"])
    def test_confirmation(self):
        with RelationStore(self.path) as s:
            self.prop(s);o=self.review(s)["result"];self.assertEqual(o["state"],"CONFIRMADA_SIMULACAO")
            for k in ("scientific_write","effective_document_selected","canApply","scientific_approval","publicReleaseAuthorized"):self.assertIs(o[k],False)
    def test_reject(self):
        with RelationStore(self.path) as s:
            self.prop(s);self.review(s,decision="REJEITAR");self.assertEqual(s.relation_readback()["relations"]["rejected_simulated"],1)
    def test_supersede_review(self):
        with RelationStore(self.path) as s:
            self.prop(s);self.review(s);self.review(s,2,decision="MANTER_PENDENTE",prev="SYN-REV-1")
            r=s.relation_readback();self.assertEqual(r["relations"]["pending"],1);self.assertEqual(r["relations"]["reviews"],2)
            self.assertEqual(r["history"][1]["result"]["state"],"CONFIRMADA_SIMULACAO")
    def test_stale_review(self):
        with RelationStore(self.path) as s:
            self.prop(s);self.review(s)
            with self.assertRaisesRegex(ValueError,"STALE"):self.review(s,2)
    def test_review_before_proposal(self):
        with RelationStore(self.path) as s:
            self.prop(s)
            with self.assertRaisesRegex(ValueError,"CLOCK"):self.review(s,stamp="2024-01-31T00:00:00+00:00")
    def test_exact_replay(self):
        with RelationStore(self.path) as s:a=self.prop(s);b=self.review(s)
        with RelationStore(self.path) as s:
            self.assertEqual(self.prop(s)["result"],a["result"]);self.assertEqual(self.review(s)["result"],b["result"])
            self.assertEqual(self.prop(s)["new_events"],0)
    def test_id_conflict(self):
        with RelationStore(self.path) as s:
            self.prop(s)
            with self.assertRaisesRegex(StoreError,"ID_CONFLICT"):self.prop(s,basis="INSUFICIENTE")
    def test_duplicate_candidate(self):
        with RelationStore(self.path) as s:
            self.prop(s)
            with self.assertRaisesRegex(ValueError,"DUPLICATE"):self.prop(s,2)
    def test_distinct_evidence_preserved(self):
        with RelationStore(self.path) as s:
            self.prop(s)
            out=self.prop(s,2,prov={"SYN-VAGAS":{"origin_locator":"SYN-PAGE-X","destination_locator":"SYN-PAGE-A"}})["result"]
            self.assertEqual(out["overlapping_candidates"],["SYN-REL-1"])
            self.assertEqual(s.relation_readback()["relations"]["candidates"],2)
    def test_divergence(self):
        with RelationStore(self.path) as s:
            o=self.prop(s,kind="DIVERGENCIA",basis="COMPARACAO_SINTETICA",claims=CLAIMS)["result"];self.assertEqual(o["quality"],"QD08")
            x=self.review(s)["result"];self.assertFalse(x["conflict_resolved"])
            self.assertEqual(s.relation_readback()["history"][0]["request"]["claims"],CLAIMS)
    def test_null_not_zero(self):
        with RelationStore(self.path) as s:
            claims={"SYN-VAGAS":{"origin":None,"destination":0}}
            self.prop(s,kind="DIVERGENCIA",claims=claims)
            self.assertEqual(s.relation_readback()["history"][0]["request"]["claims"],claims)
    def test_symmetric_duplicate(self):
        with RelationStore(self.path) as s:
            self.prop(s,kind="DIVERGENCIA",claims=CLAIMS)
            with self.assertRaisesRegex(ValueError,"DUPLICATE"):
                self.prop(s,2,origin=A,dest=B,kind="DIVERGENCIA",claims={"SYN-VAGAS":{"origin":40,"destination":36}},prov={"SYN-VAGAS":{"origin_locator":"SYN-PAGE-A","destination_locator":"SYN-PAGE-B"}})
    def test_republication_same_binary_not_inferred(self):
        with RelationStore(self.path) as s:
            self.assertEqual(s.relation_readback()["relations"]["candidates"],0)
            o=self.prop(s,origin=D,kind="REPUBLICACAO")["result"];self.assertTrue(o["same_binary"]);self.assertEqual(o["state"],"PENDENTE_REVISAO")
            self.review(s)
    def test_version(self):
        with RelationStore(self.path) as s:
            self.prop(s,origin=C,kind="VERSAO_POSTERIOR");self.review(s)
    def test_annex(self):
        with RelationStore(self.path) as s:
            self.prop(s,origin=E,kind="ANEXO");self.review(s)
    def test_consolidation_candidate_only(self):
        with RelationStore(self.path) as s:
            o=self.prop(s,origin=C,kind="CONSOLIDACAO_CANDIDATA")["result"];self.assertIn("CONSOLIDACAO_NAO_AUTORIZADA",o["confirmation_blockers"])
            with self.assertRaisesRegex(ValueError,"BLOCKED"):self.review(s)
    def test_cycle(self):
        with RelationStore(self.path) as s:
            self.prop(s,origin=E,kind="ANEXO");self.review(s)
            self.prop(s,2,origin=A,dest=E,kind="ANEXO")
            with self.assertRaisesRegex(ValueError,"CYCLE"):self.review(s,2,rid="SYN-REL-2")
    def test_long_cycle(self):
        with RelationStore(self.path) as s:
            for n,orig,dest in [(1,A,B),(2,B,C),(3,C,A)]:self.prop(s,n,orig,dest,"ANEXO")
            self.review(s);self.review(s,2,rid="SYN-REL-2")
            with self.assertRaisesRegex(ValueError,"CYCLE"):self.review(s,3,rid="SYN-REL-3")
    def test_migration_preserves_prior(self):
        with IdentityStore(self.path) as s:
            bundle=json.loads((ROOT/"fixtures/integrated.json").read_text());s.ingest(bundle)
            s.run_cycle("SYN-CYCLE-1",STAMP,["MON-SYN-HEAD"],cases={"MON-SYN-HEAD":"HEAD_A"});before=s.identity_readback();monitor=s.monitor_readback()
        with RelationStore(self.path) as s:
            self.assertEqual(s.identity_readback(),{**before,"storage":{**before["storage"],"schema":5}})
            self.assertEqual(s.monitor_readback(),{**monitor,"storage":{**monitor["storage"],"schema":5}})
            self.prop(s);self.review(s);self.assertEqual(s.read("SYN-RUN"),bundle)
            s.observe_document("SYN-OBS-NEW","https://example.invalid/new","CSV_A",META,observed_at=STAMP)
            self.assertEqual(s.relation_readback()["relations"]["events"],2)
        with self.assertRaisesRegex(StoreError,"DOWNGRADE"):IdentityStore(self.path)
    def test_rollback(self):
        with RelationStore(self.path) as s:
            original=s._verify
            def fail(v):
                if s.db.execute("SELECT count(*) FROM relation_events").fetchone()[0]:raise RuntimeError("simulated")
                return original(v)
            with patch.object(s,"_verify",side_effect=fail):
                with self.assertRaises(RuntimeError):self.prop(s)
            self.assertEqual(s.relation_readback()["relations"]["candidates"],0)
    def test_migration_rollback(self):
        import emi.storage as storage
        with IdentityStore(self.path) as s:before=s.identity_readback()
        with patch.dict(storage.DDL,{5:storage.DDL[5]+("CREATE TABLE broken(",)}):
            with self.assertRaises(sqlite3.OperationalError):RelationStore(self.path)
        with IdentityStore(self.path) as s:self.assertEqual(s.identity_readback(),before)
    def test_concurrency(self):
        def job(_):
            with RelationStore(self.path) as s:return self.prop(s)["status"]
        with ThreadPoolExecutor(2) as pool:self.assertEqual(sorted(pool.map(job,range(2))),["COMMITTED","REPLAY"])
    def test_backup(self):
        with RelationStore(self.path) as s:
            self.prop(s);self.review(s);before=s.relation_readback();copy=self.path.with_name("copy.sqlite")
            with sqlite3.connect(copy) as c:s.db.backup(c)
        with RelationStore(copy) as s:self.assertEqual(s.relation_readback(),before)
    def test_limit(self):
        with RelationStore(self.path) as s,patch.object(r,"MAX_EVENTS",1):
            self.prop(s)
            with self.assertRaisesRegex(StoreError,"LIMIT"):self.review(s)
            self.assertEqual(self.prop(s)["status"],"REPLAY")
    def test_no_network(self):
        with patch("socket.socket",side_effect=AssertionError("network forbidden")),RelationStore(self.path) as s:self.prop(s);self.review(s)
    def test_review_unknown(self):
        with RelationStore(self.path) as s:
            with self.assertRaisesRegex(ValueError,"MISSING"):self.review(s)

def reject(kw):
    def test(self):
        with RelationStore(self.path) as s:
            with self.assertRaises(ValueError):self.prop(s,**kw)
            self.assertEqual(s.relation_readback()["relations"]["events"],0)
    return test
for i,kw in enumerate([
 {"origin":A},{"origin":"SYN-ABSENT"},{"kind":"UNKNOWN"},{"basis":"UNKNOWN"},{"scope":{"context":"SYN-X","fields":[]}},
 {"scope":{"context":"SYN-X","fields":["SYN-ALL"]}},{"scope":{"context":"SYN-X","fields":["SYN-VAGAS","SYN-VAGAS"]}},
 {"scope":{"context":"REAL","fields":["SYN-VAGAS"]}},{"prov":{}},{"prov":{"SYN-VAGAS":{"origin_locator":"REAL","destination_locator":"SYN-A"}}},
 {"claims":CLAIMS},{"kind":"DIVERGENCIA"},{"kind":"DIVERGENCIA","claims":{"SYN-VAGAS":{"origin":1,"destination":1}}},
 {"kind":"DIVERGENCIA","claims":{"SYN-VAGAS":{"origin":True,"destination":0}}},
 {"stamp":"2024-01-01T00:00:00+00:00"},{"stamp":"2024-02-01"},{"effective":"2024-02-30"},
 {"scope":{"context":"SYN-X","fields":["SYN-ALL","SYN-VAGAS"]}},
]):
    setattr(RelTests,f"test_invalid_{i:02}",reject(kw))
def blocked(kw,flag):
    def test(self):
        with RelationStore(self.path) as s:
            o=self.prop(s,**kw)["result"];self.assertIn(flag,o["confirmation_blockers"])
            with self.assertRaisesRegex(ValueError,"BLOCKED"):self.review(s)
            self.assertEqual(s.relation_readback()["relations"]["pending"],1)
    return test
for key,kw,flag in [
 ("basis",{"basis":"INSUFICIENTE"},"FUNDAMENTO_INSUFICIENTE"),
 ("comparison",{"basis":"COMPARACAO_SINTETICA"},"REFERENCIA_EXPLICITA_AUSENTE"),
 ("order",{"origin":A,"dest":C,"kind":"VERSAO_POSTERIOR"},"ORDEM_TEMPORAL_INCOMPATIVEL"),
 ("reverse_order",{"origin":A,"dest":B,"kind":"VERSAO_POSTERIOR"},"ORDEM_TEMPORAL_INCOMPATIVEL"),
 ("unknown_date",{"origin":E,"kind":"VERSAO_POSTERIOR"},"TEMPORALIDADE_DESCONHECIDA"),
 ("act",{"origin":B,"kind":"REPUBLICACAO"},"ATO_DIVERGENTE"),
 ("retif_type",{"origin":C},"TIPO_RETIFICACAO_NAO_CONFIRMADO"),
 ("effect",{"effective":"2024-01-01"},"DATA_EFEITO_ANTERIOR_AO_ATO"),
]:
    setattr(RelTests,"test_block_"+key,blocked(kw,flag))
def tamper(sql):
    def test(self):
        with RelationStore(self.path) as s:self.prop(s);self.review(s)
        with sqlite3.connect(self.path) as c:c.execute(sql)
        with self.assertRaisesRegex(StoreError,"RELATION_INTEGRITY"):RelationStore(self.path)
    return test
for i,sql in enumerate([
 "UPDATE relation_events SET result_hash=printf('%064d',0)",
 "UPDATE relation_events SET request_hash=printf('%064d',0)",
 "DELETE FROM relation_events WHERE seq=2",
 "UPDATE relation_meta SET head_seq=0",
 "UPDATE relation_candidates SET origin='SYN-OBS-C'",
 "UPDATE relation_events SET seq=4 WHERE seq=2",
]):
    setattr(RelTests,f"test_tamper_{i:02}",tamper(sql))

def extra_obs(s,oid,meta):
    s.observe_document(oid,"https://example.invalid/"+oid,"PDF_B",meta,observed_at=STAMP)
def test_same_day_version(self):
    with RelationStore(self.path) as s:
        extra_obs(s,"SYN-OBS-X",{**META,"version":"SYN-V2"})
        o=self.prop(s,origin="SYN-OBS-X",kind="VERSAO_POSTERIOR")["result"]
        self.assertIn("ORDEM_TEMPORAL_INCOMPATIVEL",o["confirmation_blockers"])
        with self.assertRaisesRegex(ValueError,"BLOCKED"):self.review(s)
def test_cross_institution(self):
    with RelationStore(self.path) as s:
        extra_obs(s,"SYN-OBS-X",{**META,"act_type":"RETIFICACAO","institution":"SYN-IF-B","temporal":"2024-01-02"})
        self.assertIn("INSTITUICAO_DIVERGENTE",self.prop(s,origin="SYN-OBS-X")["result"]["confirmation_blockers"])
        with self.assertRaisesRegex(ValueError,"BLOCKED"):self.review(s)
def test_unknown_institution(self):
    with RelationStore(self.path) as s:
        extra_obs(s,"SYN-OBS-X",{**META,"institution":None,"act_type":"RETIFICACAO","temporal":"2024-01-02"})
        self.assertIn("INSTITUICAO_DESCONHECIDA",self.prop(s,origin="SYN-OBS-X")["result"]["confirmation_blockers"])
def test_distinct_context(self):
    with RelationStore(self.path) as s:
        self.prop(s)
        x=self.prop(s,2,scope={**SCOPE,"context":"SYN-OTHER"})["result"]
        self.assertEqual(x["overlapping_candidates"],[])
def test_distinct_fields(self):
    with RelationStore(self.path) as s:
        self.prop(s)
        x=self.prop(s,2,scope={"context":"SYN-CONTEXT","fields":["SYN-DATA"]},prov={"SYN-DATA":PROV["SYN-VAGAS"]})["result"]
        self.assertEqual(x["overlapping_candidates"],[])
def test_multifield(self):
    with RelationStore(self.path) as s:
        scope={"context":"SYN-CONTEXT","fields":["SYN-VAGAS","SYN-DATA"]}
        prov={**PROV,"SYN-DATA":{"origin_locator":"SYN-LINE-C","destination_locator":"SYN-LINE-D"}}
        self.prop(s,scope=scope,prov=prov);self.review(s)
        self.assertEqual(s.relation_readback()["history"][0]["request"]["provenance"],prov)
def test_no_transitive_creation(self):
    with RelationStore(self.path) as s:
        self.prop(s,origin=C,dest=A,kind="VERSAO_POSTERIOR");self.review(s)
        self.prop(s,2,origin=D,dest=C,kind="VERSAO_POSTERIOR");self.review(s,2,rid="SYN-REL-2")
        self.assertEqual(s.relation_readback()["relations"]["candidates"],2)
def test_competing_divergence_values(self):
    with RelationStore(self.path) as s:
        self.prop(s,kind="DIVERGENCIA",claims=CLAIMS)
        other={"SYN-VAGAS":{"origin":35,"destination":40}}
        self.prop(s,2,kind="DIVERGENCIA",claims=other)
        hist=s.relation_readback()["history"];self.assertEqual([x["request"]["claims"] for x in hist],[CLAIMS,other])
def test_review_conflict_id(self):
    with RelationStore(self.path) as s:
        self.prop(s);self.review(s)
        with self.assertRaisesRegex(StoreError,"ID_CONFLICT"):self.review(s,decision="REJEITAR")
for t in (test_same_day_version,test_cross_institution,test_unknown_institution,test_distinct_context,test_distinct_fields,test_multifield,test_no_transitive_creation,test_competing_divergence_values,test_review_conflict_id):
    setattr(RelTests,t.__name__,t)
