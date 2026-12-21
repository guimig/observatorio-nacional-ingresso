"""Deterministically generate closed Draft 2020-12 schemas. No external refs."""
import json
from pathlib import Path
S = {"type": "string", "minLength": 1, "maxLength": 512}
ID = {"type":"string","pattern":"^SYN-[A-Z0-9][A-Z0-9-]{0,63}$"}
HASH = {"type":"string","pattern":"^[0-9a-f]{64}$"}
DATE = {"type":"string","format":"date"}
BOOL_FALSE = {"const":False}
def enum(*a): return {"enum":list(a)}
def obj(properties): return {"type":"object","properties":properties,"required":list(properties),"additionalProperties":False}
def arr(items, max_items=25): return {"type":"array","items":items,"maxItems":max_items,"uniqueItems":True}
def nullable(s): return {"anyOf":[s,{"type":"null"}]}
VALUE = {"anyOf":[S,{"type":"integer","minimum":0,"maximum":1000000000},{"type":"number","minimum":0,"maximum":1000000000},{"type":"null"}]}
BASE = {"synthetic":{"const":True},"classification":{"const":"C0"},"canApply":BOOL_FALSE}
T = enum("Documentos","Evidencias","Processos","Ofertas","Campi","Cursos","Cotas_modalidade","Demanda_modalidade","Documento_relacao","Evidencia_alvo")
TARGET=obj({"table":T,"record_id":ID,"field":S})
REF=obj({"content_version":S,"schema_version":S,"version_id":ID,"reversal_checkpoint":ID,"environment":{"const":"SYNTHETIC"},"approval":{"const":"NOT_APPROVED"},"registry_digest":HASH})
SCHEMAS={
"reference": {"reference":REF},
"manifest":{"run_id":ID,"reference":REF,"network":BOOL_FALSE,"ai":BOOL_FALSE,"publication":BOOL_FALSE,"external_write":BOOL_FALSE},
"document":{"document_id":ID,"sha256":HASH,"source": {"type":"string","pattern":"^https://example\\.invalid/[a-zA-Z0-9/_-]{1,100}$"},"media_type":enum("application/pdf","text/html","text/csv","application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"),"document_kind":enum("EDITAL","RETIFICACAO","PPC","OUTRO"),"classification_status":{"const":"SYNTHETIC_ONLY"}},
"relation":{"relation_id":ID,"origin_id":ID,"destination_id":ID,"relation_type":enum("RETIFICA_PARCIAL","VERSAO_POSTERIOR","ANEXO","DIVERGENCIA","REPUBLICACAO"),"scope":S},
"evidence":{"evidence_id":ID,"document_id":ID,"target":TARGET,"raw":nullable(S),"normalized":VALUE,"locator":S,"quality":enum(*[f"QD{i:02d}" for i in range(1,13)]),"document_level":enum(*[f"D{i}" for i in range(6)]),"scope":S,"limitation":S},
"proposal":{"proposal_id":ID,"target":TARGET,"operation":enum("CREATE_CANDIDATE","UPDATE_CANDIDATE"),"before":VALUE,"after":VALUE,"evidence_ids":{**arr(ID),"minItems":1},"status":{"const":"PENDING_REVIEW"},"reference":REF},
"validation":{"validation_id":ID,"subject_id":ID,"result":enum("STRUCTURE_OK","BLOCKED"),"codes":arr(S,100),"scientific_approval":BOOL_FALSE},
"batch":{"batch_id":ID,"reference":REF,"proposal_ids":{**arr(ID),"minItems":1},"state":{"const":"CANDIDATE_ONLY"}},
"receipt":{"receipt_id":ID,"batch_id":ID,"status":{"const":"SIMULATED"},"digest":HASH,"scientific_write":BOOL_FALSE},
"checkpoint":{"checkpoint_id":ID,"run_id":ID,"digest":HASH,"state":{"const":"SYNTHETIC_ONLY"}}
}
def main():
    root=Path(__file__).resolve().parent
    for kind, fields in SCHEMAS.items():
        schema={"$schema":"https://json-schema.org/draft/2020-12/schema","$id":f"urn:emi:imp01:{kind}:draft1",**obj({"contract":{"const":("emi.operational-checkpoint.v1-draft" if kind=="checkpoint" else f"emi.{kind}.v1-draft")},**BASE,**fields})}
        (root/f"{kind}.schema.json").write_text(json.dumps(schema,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
if __name__=="__main__": main()
