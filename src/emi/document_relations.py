"""IMP-011: synthetic relation candidates and simulated review, never scientific mutation."""
import re
from datetime import date,datetime
from .contracts import digest
from .document_identity import syn,GUARDS
from .security import walk

TYPES=("RETIFICA_PARCIAL","VERSAO_POSTERIOR","ANEXO","DIVERGENCIA","REPUBLICACAO","CONSOLIDACAO_CANDIDATA")
TEMPORAL=("RETIFICA_PARCIAL","VERSAO_POSTERIOR","REPUBLICACAO")
DECISIONS=("CONFIRMAR_SIMULACAO","REJEITAR","MANTER_PENDENTE")
BASIS=("REFERENCIA_EXPLICITA_SINTETICA","COMPARACAO_SINTETICA","INSUFICIENTE")
MAX_EVENTS=1000
MAX_FIELDS=20
def require(condition,code="REL_INVALID"):
    if not condition:raise ValueError(code)
def day(v):
    require(type(v) is str and re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}",v),"REL_DATE")
    date.fromisoformat(v)
    return v
def stamp(v):
    require(type(v) is str and re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}\+00:00",v),"REL_TIMESTAMP")
    datetime.fromisoformat(v)
    return v
def proposal(event_id,origin,destination,kind,scope,basis,recorded_at,effective_on,provenance,claims):
    require(all(syn(x) for x in (event_id,origin,destination)) and origin!=destination,"REL_IDS")
    require(type(kind) is str and kind in TYPES,"REL_TYPE")
    require(type(scope) is dict and set(scope)=={"context","fields"} and syn(scope["context"]),"REL_SCOPE")
    fields=scope["fields"]
    require(type(fields) is list and 1<=len(fields)<=MAX_FIELDS and all(syn(x) for x in fields) and len(set(fields))==len(fields),"REL_FIELDS")
    require("SYN-ALL" not in fields or fields==["SYN-ALL"],"REL_SCOPE_ALL")
    require(kind not in ("RETIFICA_PARCIAL","DIVERGENCIA") or "SYN-ALL" not in fields,"REL_PARTIAL_SCOPE")
    require(type(basis) is str and basis in BASIS,"REL_BASIS")
    stamp(recorded_at)
    if effective_on is not None:day(effective_on)
    require(type(provenance) is dict and set(provenance)==set(fields),"REL_PROVENANCE")
    for f,v in provenance.items():
        require(type(v) is dict and set(v)=={"origin_locator","destination_locator"} and all(syn(x) for x in v.values()),"REL_LOCATOR")
    require(type(claims) is dict,"REL_CLAIMS")
    if kind=="DIVERGENCIA":
        require(set(claims)==set(fields),"REL_DIVERGENCE_FIELDS")
        for f,v in claims.items():
            require(type(v) is dict and set(v)=={"origin","destination"},"REL_DIVERGENCE_VALUES")
            for x in v.values():
                require(x is None or (type(x) is int and 0<=x<=1000000) or syn(x),"REL_CLAIM_VALUE")
            require(type(v["origin"])!=type(v["destination"]) or v["origin"]!=v["destination"],"REL_NO_DIVERGENCE")
    else:require(not claims,"REL_CLAIMS_ONLY_DIVERGENCE")
    req={"schema":"emi-document-relation-event.c0/1","action":"PROPOSE","event_id":event_id,"origin":origin,"destination":destination,
         "kind":kind,"scope":scope,"basis":basis,"recorded_at":recorded_at,"effective_on":effective_on,
         "provenance":provenance,"claims":claims,**GUARDS}
    walk(req);return req
def review(event_id,relation_id,decision,reviewer,reason,recorded_at,previous_review):
    require(all(syn(x) for x in (event_id,relation_id,reviewer,reason)),"REL_REVIEW_IDS")
    require(decision in DECISIONS,"REL_DECISION")
    require(previous_review is None or syn(previous_review),"REL_PREVIOUS_REVIEW")
    stamp(recorded_at)
    req={"schema":"emi-document-relation-event.c0/1","action":"REVIEW","event_id":event_id,"relation_id":relation_id,
         "decision":decision,"reviewer":reviewer,"reason":reason,"recorded_at":recorded_at,"previous_review":previous_review,**GUARDS}
    walk(req);return req
def normalize(req):
    if req["action"]=="PROPOSE":
        keys=("event_id","origin","destination","kind","scope","basis","recorded_at","effective_on","provenance","claims")
        return proposal(*(req[k] for k in keys))
    if req["action"]=="REVIEW":
        keys=("event_id","relation_id","decision","reviewer","reason","recorded_at","previous_review")
        return review(*(req[k] for k in keys))
    raise ValueError("REL_ACTION")
def endpoint(obs):
    req,out=obs
    return {"observation_id":req["observation_id"],"source":req["source"],"sha256":out["sha256"],
            "observed_at":req["observed_at"],"logical":req["logical"],"observation_hash":digest([req,out])}
def semantic_key(req):
    a,b=req["origin"],req["destination"]
    if req["kind"]=="DIVERGENCIA":a,b=sorted((a,b))
    return (a,b,req["kind"],req["scope"]["context"],tuple(sorted(req["scope"]["fields"])))
def claim_key(req):
    # Duplicate only equivalent assertion; competing provenance/values remain separate.
    a,b,kind,context,fields=semantic_key(req)
    prov=req["provenance"]; claims=req["claims"]
    if kind=="DIVERGENCIA" and req["origin"]!=a:
        prov={f:{"origin_locator":v["destination_locator"],"destination_locator":v["origin_locator"]} for f,v in prov.items()}
        claims={f:{"origin":v["destination"],"destination":v["origin"]} for f,v in claims.items()}
    return digest([a,b,kind,context,fields,req["basis"],req["effective_on"],prov,claims])

def overlaps(req,relations):
    answer=[]
    for rid,r in relations.items():
        p=r["request"]
        if p["destination"]!=req["destination"] or p["scope"]["context"]!=req["scope"]["context"]:continue
        x,y=set(p["scope"]["fields"]),set(req["scope"]["fields"])
        if "SYN-ALL" in x|y or x&y:answer.append(rid)
    return sorted(answer)

def blockers(req,a,b):
    x,y=a["logical"],b["logical"];kind=req["kind"];flags=[]
    if req["basis"]=="INSUFICIENTE":flags.append("FUNDAMENTO_INSUFICIENTE")
    if kind not in ("DIVERGENCIA","CONSOLIDACAO_CANDIDATA") and req["basis"]!="REFERENCIA_EXPLICITA_SINTETICA":flags.append("REFERENCIA_EXPLICITA_AUSENTE")
    if kind in TEMPORAL:
        if x["institution"] is None or y["institution"] is None:flags.append("INSTITUICAO_DESCONHECIDA")
        elif x["institution"]!=y["institution"]:flags.append("INSTITUICAO_DIVERGENTE")
        if x["temporal"] is None or y["temporal"] is None:flags.append("TEMPORALIDADE_DESCONHECIDA")
        elif x["temporal"]<y["temporal"] or (kind=="VERSAO_POSTERIOR" and x["temporal"]==y["temporal"]):flags.append("ORDEM_TEMPORAL_INCOMPATIVEL")
        if req["effective_on"] is not None and x["temporal"] is not None and req["effective_on"]<x["temporal"]:flags.append("DATA_EFEITO_ANTERIOR_AO_ATO")
    if kind in ("VERSAO_POSTERIOR","REPUBLICACAO"):
        keys=("act_type","act_number","act_year")
        if any(x[k] is None or y[k] is None for k in keys):flags.append("ATO_DESCONHECIDO")
        elif any(x[k]!=y[k] for k in keys):flags.append("ATO_DIVERGENTE")
    if kind=="RETIFICA_PARCIAL" and x["act_type"]!="RETIFICACAO":flags.append("TIPO_RETIFICACAO_NAO_CONFIRMADO")
    if kind=="CONSOLIDACAO_CANDIDATA":flags.append("CONSOLIDACAO_NAO_AUTORIZADA")
    return flags
def cycle(candidate,relations,exclude):
    if candidate["kind"] in ("DIVERGENCIA","CONSOLIDACAO_CANDIDATA"):return False
    edges={}
    for rid,r in relations.items():
        if rid==exclude or r["state"]!="CONFIRMADA_SIMULACAO" or r["request"]["kind"] in ("DIVERGENCIA","CONSOLIDACAO_CANDIDATA"):continue
        p=r["request"];edges.setdefault(p["origin"],set()).add(p["destination"])
    target=candidate["origin"];stack=[candidate["destination"]];seen=set()
    while stack:
        v=stack.pop()
        if v==target:return True
        if v not in seen:seen.add(v);stack.extend(edges.get(v,()))
    return False
def project(req,observations,relations):
    if req["action"]=="PROPOSE":
        require(req["origin"] in observations and req["destination"] in observations,"REL_MISSING_ENDPOINT")
        a,b=map(lambda x:endpoint(observations[x]),(req["origin"],req["destination"]))
        require(req["recorded_at"]>=max(a["observed_at"],b["observed_at"]),"REL_BEFORE_OBSERVATION")
        require(not any(claim_key(r["request"])==claim_key(req) for r in relations.values()),"REL_DUPLICATE_CANDIDATE")
        out={"relation_id":req["event_id"],"state":"PENDENTE_REVISAO","quality":"QD08" if req["kind"]=="DIVERGENCIA" else "QD06",
             "confirmation_blockers":blockers(req,a,b),"overlapping_candidates":overlaps(req,relations),"origin":a,"destination":b,"review_required":True,
             "same_binary":a["sha256"]==b["sha256"],"same_binary_proves_relation":False}
        relations[req["event_id"]]={"request":req,"proposal_result":out,"state":out["state"],"last_review":None,"last_at":req["recorded_at"]}
    else:
        rid=req["relation_id"];require(rid in relations,"REL_MISSING_CANDIDATE")
        r=relations[rid];require(req["previous_review"]==r["last_review"],"REL_STALE_REVIEW")
        require(req["recorded_at"]>=r["last_at"],"REL_REVIEW_CLOCK")
        if req["decision"]=="CONFIRMAR_SIMULACAO":
            require(not r["proposal_result"]["confirmation_blockers"],"REL_CONFIRMATION_BLOCKED")
            require(not cycle(r["request"],relations,rid),"REL_CYCLE")
        state={"CONFIRMAR_SIMULACAO":"CONFIRMADA_SIMULACAO","REJEITAR":"REJEITADA_SIMULACAO","MANTER_PENDENTE":"PENDENTE_REVISAO"}[req["decision"]]
        r.update(state=state,last_review=req["event_id"],last_at=req["recorded_at"])
        out={"relation_id":rid,"state":state,"previous_review":req["previous_review"],"review_required":state=="PENDENTE_REVISAO",
             "quality":r["proposal_result"]["quality"],"conflict_resolved":False}
    return {"schema":"emi-document-relation-result.c0/1","event_id":req["event_id"],**out,
            "network_requests":0,"scientific_write":False,"effective_document_selected":False,**GUARDS}

def registry_hash():return digest({"schema":"emi-document-relation-event.c0/1","types":TYPES,"basis":BASIS,"decisions":DECISIONS})
