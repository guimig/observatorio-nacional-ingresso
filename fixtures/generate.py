"""No empirical data; every value is invented."""
from pathlib import Path
import json
from emi.contracts import Registry,digest
def record(kind,**kwargs):
    if kind=="checkpoint": kind="operational-checkpoint"
    return dict(contract=f"emi.{kind}.v1-draft",synthetic=True,classification="C0",canApply=False,**kwargs)
def main():
    r=Registry()
    ref=dict(content_version="0.0.0",schema_version="1.0-rc11",version_id="SYN-VERSION",reversal_checkpoint="SYN-REVERSAL",environment="SYNTHETIC",approval="NOT_APPROVED",registry_digest=r.digest)
    target=dict(table="Ofertas",record_id="SYN-OFFER-A",field="quantidade_vagas")
    def doc(i,k):
        return record("document",document_id=f"SYN-DOC-{i}",sha256=digest({"synthetic_document":i}),source=f"https://example.invalid/{i}",media_type="application/pdf",document_kind=k,classification_status="SYNTHETIC_ONLY")
    def evidence(i,doc_id,raw,val,q):
        return record("evidence",evidence_id=f"SYN-EV-{i}",document_id=f"SYN-DOC-{doc_id}",target=target,raw=raw,normalized=val,locator="pagina ficticia 1, linha A",quality=q,document_level="D3",scope="Oferta ficticia A",limitation="Exemplo sintetico, sem validade cientifica")
    records=[record("reference",reference=ref),record("manifest",run_id="SYN-RUN",reference=ref,network=False,ai=False,publication=False,external_write=False),
      doc("A","EDITAL"),doc("B","RETIFICACAO"),doc("C","OUTRO"),
      record("relation",relation_id="SYN-REL-A",origin_id="SYN-DOC-B",destination_id="SYN-DOC-A",relation_type="RETIFICA_PARCIAL",scope="Apenas quantidade de vagas da oferta ficticia"),
      evidence("A","A","40",40,"QD01"),evidence("B","B","36",36,"QD01"),evidence("C","C","38",38,"QD08"),
      record("proposal",proposal_id="SYN-PROP",target=target,operation="UPDATE_CANDIDATE",before=40,after=36,evidence_ids=["SYN-EV-A","SYN-EV-B","SYN-EV-C"],status="PENDING_REVIEW",reference=ref),
      record("validation",validation_id="SYN-VAL",subject_id="SYN-PROP",result="BLOCKED",codes=["PENDING_SCIENTIFIC_REVIEW","UNIT_CONFLICT_MC001"],scientific_approval=False)]
    batch=record("batch",batch_id="SYN-BATCH",reference=ref,proposal_ids=["SYN-PROP"],state="CANDIDATE_ONLY")
    records.extend([batch,record("receipt",receipt_id="SYN-RECEIPT",batch_id="SYN-BATCH",status="SIMULATED",digest=digest(batch),scientific_write=False)])
    records.append(record("checkpoint",checkpoint_id="SYN-CHECK",run_id="SYN-RUN",digest=digest(records),state="SYNTHETIC_ONLY"))
    Path(__file__).with_name("integrated.json").write_text(json.dumps(records,indent=2)+"\n")
if __name__=="__main__": main()
