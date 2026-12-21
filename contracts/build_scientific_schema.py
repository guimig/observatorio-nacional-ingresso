"""Generate the descriptive request schema; the pure engines enforce semantic guards."""
import json
from pathlib import Path
root=Path(__file__).resolve().parent
cat=json.loads((root/"scientific-metrics.json").read_text())
def obj(p):return {"type":"object","properties":p,"required":list(p),"additionalProperties":False}
tok={"type":"string","pattern":"^SYN-[A-Z0-9][A-Z0-9-]{0,63}$"}
nullable=lambda a:{"anyOf":[a,{"type":"null"}]}
num=nullable({"type":"string","pattern":"^-?(?:0|[1-9][0-9]{0,8})(?:\\.[0-9]{1,6})?$"})
g=obj({"value":tok,"evidence":tok})
guard_names=sorted({k for p in cat["metrics"].values() for k in p["guards"]})
row=obj({"id":tok,"metric":{"enum":list(cat["metrics"])},"unit":{"enum":sorted({p["unit"] for p in cat["metrics"].values()})},"quality":{"enum":[f"QD{i:02d}" for i in range(1,13)]},"nature":{"enum":["PUBLICADO","CALCULO_PROPRIO","ESTUDO_PUBLICADO"]},"value":num,"numerator":num,"denominator":num,"zero_explicit":{"type":"boolean"},"source":tok,"evidence":tok,"date":{"type":"string","format":"date"},"guards":{"type":"object","properties":{k:g for k in guard_names},"additionalProperties":False},"members":{"type":"array","items":tok,"uniqueItems":True,"maxItems":100},"grain":{"enum":["DETAIL","TOTAL","INDIVIDUAL"]},"scope_proof":tok,"semantic_proof":tok,"denominator_proof":nullable(tok)})
schema={"$schema":"https://json-schema.org/draft/2020-12/schema","$id":"urn:emi:scientific-request:v1-draft",**obj({"synthetic":{"const":True},"classification":{"const":"C0"},"canApply":{"const":False},"reference":obj({"content":{"const":"0.0.0"},"schema":{"const":"1.0-rc11"},"version":{"const":"SYN-VERSION"}}),"metric":{"enum":list(cat["metrics"])},"rows":{"type":"array","minItems":1,"maxItems":25,"items":row}})}
schema["allOf"]=[{"if":{"properties":{"metric":{"const":mid}}},"then":{"properties":{"rows":{"items":{"properties":{"metric":{"const":mid},"unit":{"const":p["unit"]},"guards":{"required":p["guards"],"maxProperties":len(p["guards"])}}}}}}} for mid,p in cat["metrics"].items()]
(root/"scientific-request.schema.json").write_text(json.dumps(schema,ensure_ascii=False,indent=2)+"\n")
