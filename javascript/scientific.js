/* Portable pure JavaScript, no Node or Apps Script service dependencies. */
const EMI_OPS=new Set(["SOMA_DISJUNTA","EXIBIR_LITERAL","RAZAO_SOMAS","MEDIANA_OFERTAS","RAZAO_REGISTRO","BLOQUEIO_FICHA_OFICIAL"]);
const EMI_MULTI=new Set(["SOMA_DISJUNTA","RAZAO_SOMAS","MEDIANA_OFERTAS"]);
const EMI_SCOPES=new Set(["OFERTAS_DISTINTAS","REGISTRO_INDIVIDUAL","UNIVERSOS_DISJUNTOS","PESSOAS_DEDUPLICADAS","COORTE_E_HORIZONTE","PARTICAO_DE_VAGAS","AGREGADO_SEPARADO","EDICAO_PNP","ESTUDO_E_POPULACAO"]);
const emiToken=x=>typeof x==="string"&&/^SYN-[A-Z0-9][A-Z0-9-]{0,63}$/.test(x)&&!/[\r\n\u2028\u2029]$/.test(x);
const emiShape=(x,keys)=>x!==null&&typeof x==="object"&&!Array.isArray(x)&&Object.keys(x).length===keys.length&&keys.every(k=>Object.prototype.hasOwnProperty.call(x,k));
const emiGcd=(a,b)=>{a=a<0n?-a:a;while(b){let c=a%b;a=b;b=c;}return a||1n};
const emiRat=(n,d=1n)=>{let g=emiGcd(n,d);return [n/g,d/g]};
const emiExact=x=>{if(typeof x!=="string"||!/^[-]?(?:0|[1-9][0-9]{0,8})(?:\.[0-9]{1,6})?$/.test(x)||/[\r\n\u2028\u2029]$/.test(x))throw Error("INVALID_NUMBER");let [a,b=""]=x.split(".");let n=BigInt(a)*10n**BigInt(b.length)+(a.startsWith("-")?-1n:1n)*BigInt(b||"0");return emiRat(n,10n**BigInt(b.length));};
const emiAdd=(a,b)=>emiRat(a[0]*b[1]+b[0]*a[1],a[1]*b[1]);
const emiDiv=(a,b)=>emiRat(a[0]*b[1],a[1]*b[0]);
const emiCmp=(a,b)=>{let c=a[0]*b[1]-b[0]*a[1];return c<0n?-1:c>0n?1:0};
const emiRender=x=>x===null?null:{n:String(x[0]),d:String(x[1])};
const emiSum=a=>a.reduce(emiAdd,[0n,1n]);
const emiDate=x=>{if(typeof x!=="string"||!/^\d{4}-\d{2}-\d{2}$/.test(x)||x.startsWith("0000"))return false;let d=new Date(x+"T00:00:00Z");return !Number.isNaN(d.getTime())&&d.toISOString().slice(0,10)===x;};
function emiEvaluate(req,catalog){
 const out={status:"BLOCKED",code:"INVALID_REQUEST",metric:null,operator:null,unit:null,scope:null,value:null,literal:null,numerator:null,denominator:null,included:[],excluded:[],observed:[],sources:[],coverage:{requested:0,included:0,excluded:0,not_used:0},synthetic:true,canApply:false,scientific_approval:false,publicReleaseAuthorized:false};
 const stop=code=>{out.code=code;out.coverage.excluded=out.excluded.length;out.coverage.not_used=out.coverage.requested-out.excluded.length-out.included.length;return out};
 if(!emiShape(req,"synthetic classification canApply reference metric rows".split(" "))||req.synthetic!==true||req.classification!=="C0"||req.canApply!==false)return stop("INVALID_REQUEST");
 if(!emiShape(req.reference,["content","schema","version"])||req.reference.content!=="0.0.0"||req.reference.schema!=="1.0-rc11"||req.reference.version!=="SYN-VERSION")return stop("REFERENCE_MISMATCH");
 if(typeof req.metric!=="string"||!Object.prototype.hasOwnProperty.call(catalog.metrics,req.metric))return stop("UNKNOWN_METRIC");
 const mid=req.metric,p=catalog.metrics[mid],op=p.operator,rows=req.rows;
 Object.assign(out,{metric:mid,operator:op,unit:p.unit,scope:p.scope});
 if(!Array.isArray(rows)||rows.length<1||rows.length>25)return stop("ROW_LIMIT");
 out.coverage.requested=rows.length;
 if(!EMI_OPS.has(op)||!EMI_SCOPES.has(p.scope))return stop("UNKNOWN_POLICY");
 if(op==="BLOQUEIO_FICHA_OFICIAL")return stop("OFFICIAL_SHEET_PENDING");
 if(catalog.unit_conflicts.includes(mid))return stop("UNIT_CONFLICT_MC001");
 if(!EMI_MULTI.has(op)&&rows.length!==1)return stop("SINGLE_RECORD_REQUIRED");
 let seen=new Set(),parts=new Set(),baseline=null,values=[],nums=[],dens=[],grains=new Set(),eligible=[],aboveOne=false;
 for(const r of rows){
  if(!emiShape(r,"id metric unit quality nature value numerator denominator zero_explicit source evidence date guards members grain scope_proof semantic_proof denominator_proof".split(" "))||!emiToken(r.id))return stop("INVALID_ROW");
  const rid=r.id;if(seen.has(rid))return stop("DUPLICATE_RECORD");seen.add(rid);
  if(r.metric!==mid||r.unit!==p.unit)return stop("METRIC_UNIT_MISMATCH");
  if(!["source","evidence","scope_proof","semantic_proof"].every(k=>emiToken(r[k]))||!emiDate(r.date))return stop("PROVENANCE_REQUIRED");
  if(!["DETAIL","TOTAL","INDIVIDUAL"].includes(r.grain)||(p.scope==="AGREGADO_SEPARADO"&&r.grain!=="TOTAL"))return stop("SCOPE_GRAIN");
  if(p.scope==="OFERTAS_DISTINTAS"&&r.grain!=="DETAIL")return stop("SCOPE_GRAIN");
  if(!emiShape(r.guards,p.guards))return stop("GUARD_UNKNOWN");
  const ctx=[];
  for(const k of [...p.guards].sort()){const g=r.guards[k];if(!emiShape(g,["value","evidence"])||!emiToken(g.value)||!emiToken(g.evidence))return stop("GUARD_UNKNOWN");ctx.push(g.value);}
  if(r.guards.MESMA_METRICA?.value!=="SYN-"+mid||r.guards.VERSAO_APLICAVEL?.value!=="SYN-VERSION")return stop("GUARD_MISMATCH");
  if(baseline===null)baseline=ctx;else if(JSON.stringify(ctx)!==JSON.stringify(baseline))return stop("GUARD_MISMATCH");
  if(!Array.isArray(r.members)||r.members.length>100||!r.members.every(emiToken)||new Set(r.members).size!==r.members.length)return stop("MEMBER_INVALID");
  if(EMI_MULTI.has(op)){if(!r.members.length)return stop("DISJOINT_UNKNOWN");if(r.members.some(x=>parts.has(x)))return stop("OVERLAPPING_UNIVERSE");r.members.forEach(x=>parts.add(x));grains.add(r.grain);if(grains.size>1)return stop("MIXED_GRAIN");}
  const q=r.quality;
  if(typeof q!=="string"||!/^QD(?:0[1-9]|1[012])$/.test(q)||q.length!==4)return stop("QUALITY_UNKNOWN");
  if(!["PUBLICADO","CALCULO_PROPRIO","ESTUDO_PUBLICADO"].includes(r.nature))return stop("NATURE_UNKNOWN");
  if(!(r.denominator_proof===null||emiToken(r.denominator_proof)))return stop("PROVENANCE_REQUIRED");
  if(typeof r.zero_explicit!=="boolean")return stop("INVALID_ROW");
  let v,n,d;try{[v,n,d]=["value","numerator","denominator"].map(k=>r[k]===null?null:emiExact(r[k]));}catch(e){return stop("INVALID_NUMBER");}
  if(["QD02","QD03","QD04","QD05","QD12"].includes(q)&&[v,n,d].some(x=>x!==null))return stop("ABSENCE_CONTRADICTION");
  out.sources.push({id:rid,document:r.source,evidence:r.evidence,date:r.date,nature:r.nature,grain:r.grain,members:r.members,guards:r.guards,scope_proof:r.scope_proof,semantic_proof:r.semantic_proof,denominator_proof:r.denominator_proof});
  if(q!=="QD01"){out.excluded.push({id:rid,reason:q});if(["QD06","QD07","QD08","QD09","QD11"].includes(q)&&v!==null&&(v[0]!==0n||r.zero_explicit))out.observed.push({id:rid,value:emiRender(v),literal:r.value,quality:q,nature:r.nature});continue;}
  if([v,n,d].some(x=>x!==null&&x[0]===0n)&&!r.zero_explicit)return stop("ZERO_UNPROVEN");
  if(op==="EXIBIR_LITERAL"){
   if((p.nature==="ESTUDO_PUBLICADO")!==(r.nature==="ESTUDO_PUBLICADO"))return stop("NATURE_MISMATCH");
   if(!["PUBLICADO","ESTUDO_PUBLICADO"].includes(r.nature)||n!==null||d!==null)return stop("LITERAL_ONLY");
   if(v===null)return stop("VALUE_MISSING");
   if(["pessoas","vagas","matrículas","candidatos","inscrições"].includes(p.unit)&&(v[0]<0n||v[1]!==1n))return stop("COUNT_INVALID");
   if(["proporção","inscrições/vaga","candidatos/vaga","inscritos/vaga"].includes(p.unit)&&v[0]<0n)return stop("NEGATIVE_VALUE");values.push(v);
  }else if(op==="SOMA_DISJUNTA"){
   if(n!==null||d!==null||v===null)return stop("VALUE_MISSING");
   if(v[0]<0n||(p.unit!=="BRL"&&v[1]!==1n))return stop("COUNT_INVALID");
   if(r.nature!=="PUBLICADO")return stop("NATURE_MISMATCH");values.push(v);
  }else if(op==="MEDIANA_OFERTAS"&&r.nature==="PUBLICADO"){
   if(v===null||v[0]<0n||n!==null||d!==null)return stop("LITERAL_ONLY");values.push(v);
  }else{
   if(v!==null||r.nature!=="CALCULO_PROPRIO")return stop("RATIO_INPUT");
   if(n===null||d===null||d[0]<=0n||!emiToken(r.denominator_proof))return stop("DENOMINATOR_UNPROVEN");
   if(n[0]<0n||n[1]!==1n||d[1]!==1n)return stop("COUNT_INVALID");nums.push(n);dens.push(d);values.push(emiDiv(n,d));
  }
  if(p.unit==="proporção"&&emiCmp(values[values.length-1],[1n,1n])>0)aboveOne=true;
  eligible.push(rid);
 }
 if(out.excluded.length)return stop("QUALITY_BLOCKED");if(!eligible.length)return stop("NO_ELIGIBLE");
 let value;
 if(op==="SOMA_DISJUNTA")value=emiSum(values);
 else if(["RAZAO_SOMAS","RAZAO_REGISTRO"].includes(op)){let n=emiSum(nums),d=emiSum(dens);value=emiDiv(n,d);out.numerator=emiRender(n);out.denominator=emiRender(d);}
 else if(op==="MEDIANA_OFERTAS"){values.sort(emiCmp);let i=Math.floor(values.length/2);value=values.length%2?values[i]:emiDiv(emiAdd(values[i-1],values[i]),[2n,1n]);}
 else {value=values[0];out.literal=rows[0].value;}
 Object.assign(out,{status:"SYNTHETIC_RESULT",code:"OK",value:emiRender(value),included:eligible});out.coverage.included=eligible.length;
 if(p.unit==="proporção"&&(emiCmp(value,[1n,1n])>0||aboveOne))Object.assign(out,{status:"REVIEW_REQUIRED",code:"ABOVE_ONE_REVIEW"});return out;
}
if(typeof module!=="undefined")module.exports={emiEvaluate};
