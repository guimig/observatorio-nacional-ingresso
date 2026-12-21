"""Synthetic fixtures, explicit independent expected outcomes; no empirical records."""
import copy,json
from pathlib import Path
root=Path(__file__).resolve().parents[1]
catalog=json.loads((root/"contracts/scientific-metrics.json").read_text())
def row(mid,i=1):
    p=catalog["metrics"][mid];op=p["operator"]
    ratio=op in ("RAZAO_REGISTRO","RAZAO_SOMAS")
    return dict(id=f"SYN-R{i}",metric=mid,unit=p["unit"],quality="QD01",nature="CALCULO_PROPRIO" if ratio else ("ESTUDO_PUBLICADO" if p["nature"]=="ESTUDO_PUBLICADO" else "PUBLICADO"),value=None if ratio else "2",numerator="2" if ratio else None,denominator="4" if ratio else None,zero_explicit=False,source=f"SYN-DOC{i}",evidence=f"SYN-EV{i}",date="2099-01-01",guards={g:{"value":("SYN-"+mid if g=="MESMA_METRICA" else "SYN-VERSION" if g=="VERSAO_APLICAVEL" else "SYN-CONTEXT"),"evidence":f"SYN-PROOF{i}"} for g in p["guards"]},members=[f"SYN-STRATUM{i}"],grain="TOTAL" if p["scope"]=="AGREGADO_SEPARADO" else "DETAIL",scope_proof=f"SYN-SCOPE{i}",semantic_proof=f"SYN-SEM{i}",denominator_proof=f"SYN-DEN{i}" if ratio else None)
def req(mid,n=1):return dict(synthetic=True,classification="C0",canApply=False,reference=dict(content="0.0.0",schema="1.0-rc11",version="SYN-VERSION"),metric=mid,rows=[row(mid,i+1) for i in range(n)])
def expected(code,n=None,d=None,status=None):
    return {"code":code,"status":status or ("SYNTHETIC_RESULT" if code=="OK" else "BLOCKED"),"value":None if n is None else {"n":str(n),"d":str(d)}}
cases=[]
def add(name,r,code,n=None,d=None,status=None):cases.append(dict(id=name,request=r,expected=expected(code,n,d,status)))
for mid,p in catalog["metrics"].items():
    r=req(mid)
    if mid=="MT001":add(mid+"-unit-block",r,"UNIT_CONFLICT_MC001")
    elif p["operator"]=="BLOQUEIO_FICHA_OFICIAL":add(mid+"-official-block",r,"OFFICIAL_SHEET_PENDING")
    elif p["operator"] in ("RAZAO_REGISTRO","RAZAO_SOMAS"):add(mid+"-baseline",r,"OK",1,2)
    elif p["unit"]=="proporção":add(mid+"-baseline",r,"ABOVE_ONE_REVIEW",2,1,"REVIEW_REQUIRED")
    else:add(mid+"-baseline",r,"OK",2,1)
    if mid!="MT001" and p["operator"]!="BLOQUEIO_FICHA_OFICIAL":
        bad=copy.deepcopy(r);bad["rows"][0]["guards"].pop(p["guards"][0]);add(mid+"-missing-guard",bad,"GUARD_UNKNOWN")
def modify(name,mid,code,fn,n=1,v=None,d=None,status=None):
    r=req(mid,n);fn(r);add(name,r,code,v,d,status)
def setrow(r,**kw):r["rows"][0].update(kw)
modify("sum-two","MT003","OK",lambda r:None,2,4,1)
modify("sum-overlap","MT003","OVERLAPPING_UNIVERSE",lambda r:r["rows"][1].update(members=r["rows"][0]["members"]),2)
modify("mixed-total-detail","MT003","MIXED_GRAIN",lambda r:r["rows"][1].update(grain="TOTAL"),2)
modify("duplicate-id","MT003","DUPLICATE_RECORD",lambda r:r["rows"][1].update(id="SYN-R1"),2)
modify("disjoint-unknown","MT003","DISJOINT_UNKNOWN",lambda r:setrow(r,members=[]))
modify("guard-incompatible","MT003","GUARD_MISMATCH",lambda r:r["rows"][1]["guards"]["MESMA_ETAPA"].update(value="SYN-OTHER"),2)
modify("quality-no-imputation","MT003","QUALITY_BLOCKED",lambda r:setrow(r,quality="QD02",value=None),2)
for q in range(2,13):
    quality=f"QD{q:02d}"
    modify("quality-"+quality,"MT002","QUALITY_BLOCKED",lambda r,q=q,quality=quality:setrow(r,quality=quality,value=None if q in (2,3,4,5,12) else "2"))
modify("absence-not-zero","MT003","ABSENCE_CONTRADICTION",lambda r:setrow(r,quality="QD02",value="0"))
modify("zero-explicit","MT003","OK",lambda r:setrow(r,value="0",zero_explicit=True),v=0,d=1)
modify("zero-unproven","MT003","ZERO_UNPROVEN",lambda r:setrow(r,value="0"))
modify("count-fraction","MT003","COUNT_INVALID",lambda r:setrow(r,value="1.5"))
modify("ratio-weighted","MT015","OK",lambda r:r["rows"][1].update(numerator="8",denominator="16"),2,1,2)
modify("ratio-not-mean","MT015","OK",lambda r:r["rows"][1].update(numerator="9",denominator="3"),2,11,7)
modify("zero-denominator","MT015","DENOMINATOR_UNPROVEN",lambda r:setrow(r,denominator="0",zero_explicit=True))
modify("null-denominator","MT015","DENOMINATOR_UNPROVEN",lambda r:setrow(r,denominator=None))
modify("no-denominator-proof","MT015","DENOMINATOR_UNPROVEN",lambda r:setrow(r,denominator_proof=None))
modify("ratio-rounded-no-reconstruction","MT032","LITERAL_ONLY",lambda r:setrow(r,numerator="3",denominator="2"))
modify("median-even","MT024","OK",lambda r:r["rows"][1].update(value="5"),2,7,2)
modify("median-odd","MT024","OK",lambda r:(r["rows"][1].update(value="9"),r["rows"][2].update(value="4")),3,4,1)
modify("median-rational","MT024","OK",lambda r:r["rows"][1].update(nature="CALCULO_PROPRIO",value=None,numerator="1",denominator="3",denominator_proof="SYN-DEN2"),2,7,6)
modify("single-aggregate","MT025","SCOPE_GRAIN",lambda r:setrow(r,grain="DETAIL"))
modify("literal-multiple","MT002","SINGLE_RECORD_REQUIRED",lambda r:None,2)
modify("above-one","MT014","ABOVE_ONE_REVIEW",lambda r:setrow(r,numerator="5",denominator="4"),v=5,d=4,status="REVIEW_REQUIRED")
modify("negative-coefficient","MT056","OK",lambda r:setrow(r,value="-0.125",nature="ESTUDO_PUBLICADO"),v=-1,d=8)
modify("exact-decimal","MT022","OK",lambda r:(setrow(r,value="0.1"),r["rows"][1].update(value="0.2")),2,3,10)
modify("unsafe-value","MT003","INVALID_NUMBER",lambda r:setrow(r,value="=1+2"))
modify("bad-source","MT003","PROVENANCE_REQUIRED",lambda r:setrow(r,source="SYN-"))
modify("bad-date","MT003","PROVENANCE_REQUIRED",lambda r:setrow(r,date="2099-02-29"))
modify("bad-unit","MT003","METRIC_UNIT_MISMATCH",lambda r:setrow(r,unit="vagas"))
modify("no-semantic-proof","MT003","PROVENANCE_REQUIRED",lambda r:setrow(r,semantic_proof=None))
modify("quality-unknown","MT003","QUALITY_UNKNOWN",lambda r:setrow(r,quality="QD99"))
modify("stale-reference","MT003","REFERENCE_MISMATCH",lambda r:r["reference"].update(schema="1.0-rc9"))
modify("real-data-denied","MT003","INVALID_REQUEST",lambda r:r.update(synthetic=False))
modify("apply-denied","MT003","INVALID_REQUEST",lambda r:r.update(canApply=True))
modify("unknown-key","MT003","INVALID_ROW",lambda r:setrow(r,unexpected="SYN-X"))
modify("no-real-identifier","MT003","INVALID_ROW",lambda r:setrow(r,id="DOC123"))
modify("bool-number","MT003","INVALID_NUMBER",lambda r:setrow(r,value=True))
modify("negative-count","MT003","COUNT_INVALID",lambda r:setrow(r,value="-2"))
modify("extra-policy-key","MT003","GUARD_UNKNOWN",lambda r:r["rows"][0]["guards"].update(EXTRA={"value":"SYN-X","evidence":"SYN-Y"}))
modify("ratio-above-one-component","MT014","ABOVE_ONE_REVIEW",lambda r:(setrow(r,numerator="5",denominator="4"),r["rows"][1].update(numerator="1",denominator="6")),2,3,5,"REVIEW_REQUIRED")
modify("study-nature-mismatch","MT056","NATURE_MISMATCH",lambda r:setrow(r,nature="PUBLICADO"))
modify("literal-nature-mismatch","MT032","NATURE_MISMATCH",lambda r:setrow(r,nature="ESTUDO_PUBLICADO"))
modify("wrong-metric-guard","MT003","GUARD_MISMATCH",lambda r:r["rows"][0]["guards"]["MESMA_METRICA"].update(value="SYN-MT001"))
modify("wrong-version-guard","MT003","GUARD_MISMATCH",lambda r:r["rows"][0]["guards"]["VERSAO_APLICAVEL"].update(value="SYN-OLD"))
modify("carriage-token","MT003","INVALID_ROW",lambda r:setrow(r,id="SYN-R1\r"))
modify("carriage-number","MT003","INVALID_NUMBER",lambda r:setrow(r,value="2\r"))
modify("request-unknown-metric","MT003","UNKNOWN_METRIC",lambda r:r.update(metric="MT999"))
modify("empty-rows","MT003","ROW_LIMIT",lambda r:r.update(rows=[]))
modify("scope-no-proof","MT003","PROVENANCE_REQUIRED",lambda r:setrow(r,scope_proof=None))
modify("duplicate-member","MT003","MEMBER_INVALID",lambda r:setrow(r,members=["SYN-X","SYN-X"]))
modify("literal-format-preserved","MT032","OK",lambda r:setrow(r,value="2.500"),v=5,d=2)
# Test every named compatibility guard, not only the first of each metric.
unique={}
for mid,p in catalog["metrics"].items():
    if mid in ("MT001", "MT026","MT027","MT028","MT029","MT030"):continue
    for g in p["guards"]:unique.setdefault(g,mid)
for g,mid in unique.items():
    r=req(mid);r["rows"][0]["guards"][g]["evidence"]=None;add("unknown-"+g,r,"GUARD_UNKNOWN")
(root/"fixtures/scientific_cases.json").write_text(json.dumps(cases,ensure_ascii=False,indent=2)+"\n")
print(len(cases),"cases",len(unique),"applicable guard types")
