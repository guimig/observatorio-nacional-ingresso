"""Pure synthetic scientific candidate engine. No I/O or external adapters."""
import re
from fractions import Fraction
from datetime import date

OPS={"SOMA_DISJUNTA","EXIBIR_LITERAL","RAZAO_SOMAS","MEDIANA_OFERTAS","RAZAO_REGISTRO","BLOQUEIO_FICHA_OFICIAL"}
MULTI={"SOMA_DISJUNTA","RAZAO_SOMAS","MEDIANA_OFERTAS"}
TOKEN=re.compile(r"SYN-[A-Z0-9][A-Z0-9-]{0,63}\Z")
DEC=re.compile(r"-?(?:0|[1-9][0-9]{0,8})(?:\.[0-9]{1,6})?\Z")
ABSENT={"QD02","QD03","QD04","QD05","QD12"}
ROW_KEYS=set("id metric unit quality nature value numerator denominator zero_explicit source evidence date guards members grain scope_proof semantic_proof denominator_proof".split())
REQ_KEYS=set("synthetic classification canApply reference metric rows".split())
REF={"content":"0.0.0","schema":"1.0-rc11","version":"SYN-VERSION"}
SCOPES={"OFERTAS_DISTINTAS","REGISTRO_INDIVIDUAL","UNIVERSOS_DISJUNTOS","PESSOAS_DEDUPLICADAS","COORTE_E_HORIZONTE","PARTICAO_DE_VAGAS","AGREGADO_SEPARADO","EDICAO_PNP","ESTUDO_E_POPULACAO"}
def token(s): return isinstance(s,str) and TOKEN.fullmatch(s) is not None
def exact(x):
    if not isinstance(x,str) or not DEC.fullmatch(x): raise ValueError("INVALID_NUMBER")
    return Fraction(x)
def render(x): return None if x is None else {"n":str(x.numerator),"d":str(x.denominator)}
def valid_date(x):
    try: return isinstance(x,str) and date.fromisoformat(x).isoformat()==x
    except ValueError: return False
def shape(x,keys): return isinstance(x,dict) and set(x)==keys
def evaluate(req,catalog):
    """Strict closed envelope; all proofs are synthetic assertions, never real certification."""
    out={"status":"BLOCKED","code":"INVALID_REQUEST","metric":None,"operator":None,"unit":None,"scope":None,"value":None,"literal":None,"numerator":None,"denominator":None,"included":[],"excluded":[],"observed":[],"sources":[],"coverage":{"requested":0,"included":0,"excluded":0,"not_used":0},"synthetic":True,"canApply":False,"scientific_approval":False,"publicReleaseAuthorized":False}
    def stop(code):
        out["code"]=code
        out["coverage"]["excluded"]=len(out["excluded"])
        out["coverage"]["not_used"]=out["coverage"]["requested"]-len(out["excluded"])-len(out["included"])
        return out
    if not shape(req,REQ_KEYS) or req["synthetic"] is not True or req["classification"]!="C0" or req["canApply"] is not False: return stop("INVALID_REQUEST")
    if req["reference"]!=REF: return stop("REFERENCE_MISMATCH")
    if not isinstance(req["metric"],str) or req["metric"] not in catalog["metrics"]: return stop("UNKNOWN_METRIC")
    mid=req["metric"]; p=catalog["metrics"][mid]; op=p["operator"]
    out.update(metric=mid,operator=op,unit=p["unit"],scope=p["scope"])
    rows=req["rows"]
    if not isinstance(rows,list) or not 1<=len(rows)<=25: return stop("ROW_LIMIT")
    out["coverage"]["requested"]=len(rows)
    if op not in OPS or p["scope"] not in SCOPES: return stop("UNKNOWN_POLICY")
    if op=="BLOQUEIO_FICHA_OFICIAL": return stop("OFFICIAL_SHEET_PENDING")
    if mid in catalog["unit_conflicts"]: return stop("UNIT_CONFLICT_MC001")
    if op not in MULTI and len(rows)!=1: return stop("SINGLE_RECORD_REQUIRED")
    seen=set(); parts=set(); baseline=None; values=[]; nums=[]; dens=[]; grains=set(); eligible=[]; above_one=False
    for r in rows:
        if not shape(r,ROW_KEYS) or not token(r["id"]): return stop("INVALID_ROW")
        rid=r["id"]
        if rid in seen: return stop("DUPLICATE_RECORD")
        seen.add(rid)
        if r["metric"]!=mid or r["unit"]!=p["unit"]: return stop("METRIC_UNIT_MISMATCH")
        if not all(token(r[k]) for k in ("source","evidence","scope_proof","semantic_proof")) or not valid_date(r["date"]): return stop("PROVENANCE_REQUIRED")
        if r["grain"] not in ("DETAIL","TOTAL","INDIVIDUAL") or (p["scope"]=="AGREGADO_SEPARADO" and r["grain"]!="TOTAL"): return stop("SCOPE_GRAIN")
        if p["scope"]=="OFERTAS_DISTINTAS" and r["grain"]!="DETAIL": return stop("SCOPE_GRAIN")
        if not isinstance(r["guards"],dict) or set(r["guards"])!=set(p["guards"]): return stop("GUARD_UNKNOWN")
        ctx={}
        for k,g in r["guards"].items():
            if not shape(g,{"value","evidence"}) or not token(g["value"]) or not token(g["evidence"]): return stop("GUARD_UNKNOWN")
            ctx[k]=g["value"]
        if ctx.get("MESMA_METRICA")!=f"SYN-{mid}" or ctx.get("VERSAO_APLICAVEL")!="SYN-VERSION": return stop("GUARD_MISMATCH")
        if baseline is None: baseline=ctx
        elif ctx!=baseline: return stop("GUARD_MISMATCH")
        if not isinstance(r["members"],list) or len(r["members"])>100 or not all(token(x) for x in r["members"]) or len(set(r["members"]))!=len(r["members"]): return stop("MEMBER_INVALID")
        if op in MULTI:
            if not r["members"]: return stop("DISJOINT_UNKNOWN")
            if parts.intersection(r["members"]): return stop("OVERLAPPING_UNIVERSE")
            parts.update(r["members"])
            grains.add(r["grain"])
            if len(grains)>1: return stop("MIXED_GRAIN")
        q=r["quality"]
        if not isinstance(q,str) or q not in {f"QD{i:02d}" for i in range(1,13)}: return stop("QUALITY_UNKNOWN")
        if r["nature"] not in ("PUBLICADO","CALCULO_PROPRIO","ESTUDO_PUBLICADO"): return stop("NATURE_UNKNOWN")
        if not (r["denominator_proof"] is None or token(r["denominator_proof"])): return stop("PROVENANCE_REQUIRED")
        if type(r["zero_explicit"]) is not bool: return stop("INVALID_ROW")
        try: v,n,d=[None if r[k] is None else exact(r[k]) for k in ("value","numerator","denominator")]
        except ValueError: return stop("INVALID_NUMBER")
        if q in ABSENT and any(x is not None for x in (v,n,d)): return stop("ABSENCE_CONTRADICTION")
        out["sources"].append({"id":rid,"document":r["source"],"evidence":r["evidence"],"date":r["date"],"nature":r["nature"],"grain":r["grain"],"members":r["members"],"guards":r["guards"],"scope_proof":r["scope_proof"],"semantic_proof":r["semantic_proof"],"denominator_proof":r["denominator_proof"]})
        if q!="QD01":
            out["excluded"].append({"id":rid,"reason":q})
            if q in {"QD06","QD07","QD08","QD09","QD11"} and v is not None and (v!=0 or r["zero_explicit"]): out["observed"].append({"id":rid,"value":render(v),"literal":r["value"],"quality":q,"nature":r["nature"]})
            continue
        if any(x==0 for x in (v,n,d) if x is not None) and not r["zero_explicit"]: return stop("ZERO_UNPROVEN")
        if op=="EXIBIR_LITERAL":
            if (p["nature"]=="ESTUDO_PUBLICADO")!=(r["nature"]=="ESTUDO_PUBLICADO"): return stop("NATURE_MISMATCH")
            if r["nature"] not in ("PUBLICADO","ESTUDO_PUBLICADO") or n is not None or d is not None: return stop("LITERAL_ONLY")
            if v is None: return stop("VALUE_MISSING")
            if p["unit"] in ("pessoas","vagas","matrículas","candidatos","inscrições") and (v<0 or v.denominator!=1): return stop("COUNT_INVALID")
            if p["unit"] in ("proporção","inscrições/vaga","candidatos/vaga","inscritos/vaga") and v<0: return stop("NEGATIVE_VALUE")
            values.append(v)
        elif op=="SOMA_DISJUNTA":
            if n is not None or d is not None or v is None: return stop("VALUE_MISSING")
            if v<0 or (p["unit"]!="BRL" and v.denominator!=1): return stop("COUNT_INVALID")
            if r["nature"]!="PUBLICADO": return stop("NATURE_MISMATCH")
            values.append(v)
        elif op=="MEDIANA_OFERTAS" and r["nature"]=="PUBLICADO":
            if v is None or v<0 or n is not None or d is not None: return stop("LITERAL_ONLY")
            values.append(v)
        else:
            if v is not None or r["nature"]!="CALCULO_PROPRIO": return stop("RATIO_INPUT")
            if n is None or d is None or d<=0 or not token(r["denominator_proof"]): return stop("DENOMINATOR_UNPROVEN")
            if n<0 or n.denominator!=1 or d.denominator!=1: return stop("COUNT_INVALID")
            nums.append(n);dens.append(d);values.append(n/d)
        if p["unit"]=="proporção" and values[-1]>1: above_one=True
        eligible.append(rid)
    if out["excluded"]: return stop("QUALITY_BLOCKED")
    if not eligible: return stop("NO_ELIGIBLE")
    if op=="SOMA_DISJUNTA": value=sum(values)
    elif op in ("RAZAO_SOMAS","RAZAO_REGISTRO"):
        n=sum(nums);d=sum(dens);value=n/d;out["numerator"]=render(n);out["denominator"]=render(d)
    elif op=="MEDIANA_OFERTAS":
        vals=sorted(values);i=len(vals)//2;value=vals[i] if len(vals)%2 else (vals[i-1]+vals[i])/2
    else: value=values[0];out["literal"]=rows[0]["value"]
    out.update(status="SYNTHETIC_RESULT",code="OK",value=render(value),included=eligible)
    out["coverage"]["included"]=len(eligible)
    if p["unit"]=="proporção" and (value>1 or above_one): out.update(status="REVIEW_REQUIRED",code="ABOVE_ONE_REVIEW")
    return out
