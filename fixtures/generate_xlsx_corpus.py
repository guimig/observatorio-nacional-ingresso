"""Fixed synthetic OOXML test corpus; intentionally invalid cases, no evaluation."""
from io import BytesIO
from zipfile import ZipFile, ZipInfo, ZIP_DEFLATED, ZIP_STORED
from pathlib import Path
from xml.sax.saxutils import escape, quoteattr
import hashlib,json,warnings
from emi.xlsx_profile import PROFILE,S,R,P,C,M
from emi.contracts import digest
ROOT=Path(__file__).resolve().parent

def pack(parts,compression=ZIP_DEFLATED):
    b=BytesIO()
    with ZipFile(b,"w") as z:
        for n,text in parts.items() if isinstance(parts,dict) else parts:
            i=ZipInfo(n,(2024,1,1,0,0,0));i.compress_type=compression;i.external_attr=0o100644<<16
            with warnings.catch_warnings():
                warnings.simplefilter("ignore",UserWarning)
                z.writestr(i,text.encode("utf-8") if isinstance(text,str) else text)
    return b.getvalue()

def xcell(a,t,v=None):
    if t=="inlineStr":
        return f'<c r="{a}" t="{t}"><is><t xml:space="preserve">{escape(v or "")}</t></is></c>'
    return f'<c r="{a}" t="{t}">'+(f'<v>{escape(v)}</v>' if v is not None else "")+'</c>'
def row(n,*cs):return f'<row r="{n}">'+''.join(cs)+'</row>'
def sheet(rows="",merges=(),dimension=None):
    return f'<worksheet xmlns="{S}">'+(f'<dimension ref="{dimension}"/>' if dimension else '')+f'<sheetData>{rows}</sheetData>'+(
        f'<mergeCells count="{len(merges)}">'+''.join(f'<mergeCell ref="{m}"/>' for m in merges)+'</mergeCells>' if merges else '')+'</worksheet>'
def doc(sheets=None,shared=None):
    sheets=sheets if sheets is not None else [("SYN-A","visible",sheet(row(1,xcell("A1","inlineStr","SYN-CURSO"),xcell("B1","n","7"))))]
    parts={
        "_rels/.rels":f'<Relationships xmlns="{P}"><Relationship Id="rId1" Type="{R}/officeDocument" Target="xl/workbook.xml"/></Relationships>',
        "xl/workbook.xml":f'<workbook xmlns="{S}" xmlns:r="{R}"><sheets>'+''.join(f'<sheet name={quoteattr(n)} sheetId="{i}" state="{st}" r:id="rId{i}"/>' for i,(n,st,_) in enumerate(sheets,1))+'</sheets></workbook>',
        "xl/_rels/workbook.xml.rels":f'<Relationships xmlns="{P}">'+''.join(f'<Relationship Id="rId{i}" Type="{R}/worksheet" Target="worksheets/sheet{i}.xml"/>' for i in range(1,len(sheets)+1))+(f'<Relationship Id="rId{len(sheets)+1}" Type="{R}/sharedStrings" Target="sharedStrings.xml"/>' if shared is not None else '')+'</Relationships>',
    }
    overrides={"xl/workbook.xml":M+"sheet.main+xml"}
    for i,(_,_,s) in enumerate(sheets,1):
        n=f"xl/worksheets/sheet{i}.xml";parts[n]=s;overrides[n]=M+"worksheet+xml"
    if shared is not None:parts["xl/sharedStrings.xml"]=shared;overrides["xl/sharedStrings.xml"]=M+"sharedStrings+xml"
    parts["[Content_Types].xml"]=f'<Types xmlns="{C}"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/>'+''.join(f'<Override PartName="/{n}" ContentType="{t}"/>' for n,t in overrides.items())+'</Types>'
    return parts

def single(rows="",merges=(),dimension=None):return doc([("SYN-A","visible",sheet(rows,merges,dimension))])
def modify(parts,key,value):
    return dict(parts,**{key:value})
def cases():
    a=doc();p="xl/worksheets/sheet1.xml";w="xl/workbook.xml";r="xl/_rels/workbook.xml.rels";ct="[Content_Types].xml"
    valid={
      "BASIC":a,
      "TYPES":single(row(1,xcell("A1","inlineStr","0007"),xcell("B1","n","0.00"),xcell("C1","n","-12.3400"),xcell("D1","n","+2.00E-2"),xcell("E1","b","1"),xcell("F1","b","0"),xcell("G1","e","#N/A"),xcell("H1","d","2024-02-29"),xcell("I1","n"),xcell("J1","inlineStr",""),xcell("K1","n","45351"))),
      "MULTISHEET":doc([("SYN-Público","visible",sheet(row(2,xcell("B2","inlineStr","Formação & Arte")))),("SYN-OCULTO","hidden",sheet(row(1,xcell("A1","n","9")))),("SYN-RESTRITO","veryHidden",sheet())]),
      "MERGED":single(row(1,xcell("A1","inlineStr","SYN-CABECALHO"),xcell("B1","n"))+row(3,xcell("D3","n","0")),["A1:C2"],"A1:D3"),
      "MERGE_ABSENT_ANCHOR":single(row(3,xcell("C3","n","2")),["A1:B2"]),
      "SHARED":doc([("SYN-A","visible",sheet(row(1,xcell("A1","s","0"),xcell("B1","s","1"),xcell("C1","s","0"))))],f'<sst xmlns="{S}" count="3" uniqueCount="2"><si><t>Formação</t></si><si><t xml:space="preserve"> SYN </t></si></sst>'),
      "EMPTY":single(),
      "BLANK":single(row(1,xcell("B1","n"))),
      "LITERAL":single(row(1,xcell("A1","inlineStr","  SYN  "),xcell("B1","inlineStr","-"),xcell("C1","inlineStr","A & B"))),
      "GRID_BOUNDARY":single(row(100,xcell("AF100","n","1")),dimension="AF100"),
      "TEXT_BOUNDARY":single(row(1,xcell("A1","inlineStr","A"*512))),
      "MIRROR":a,
    }
    bad={
      "FORMULA_CACHE":single(row(1,'<c r="A1"><f>1+1</f><v>2</v></c>')),
      "FORMULA_NO_CACHE":single(row(1,'<c r="A1"><f>1+1</f></c>')),
      "FORMULA_SHARED":single(row(1,'<c r="A1"><f t="shared" si="0">1+1</f><v>2</v></c>')),
      "FORMULA_STRING":single(row(1,xcell("A1","str","SYN-CACHE"))),
      "FORMULA_LITERAL":single(row(1,xcell("A1","inlineStr","=1+1"))),
      "DEFINED_NAME":modify(a,w,a[w].replace("</workbook>","<definedNames><definedName name=\"SYN\">1</definedName></definedNames></workbook>")),
      "EXTERNAL_REL":modify(a,r,a[r].replace('Target="worksheets/sheet1.xml"','Target="https://example.invalid/synthetic" TargetMode="External"')),
      "EXTERNAL_PART":dict(a,**{"xl/externalLinks/externalLink1.xml":"<synthetic/>"}),
      "HYPERLINK":modify(a,p,a[p].replace("</worksheet>",'<hyperlinks><hyperlink ref="A1" location="SYN"/></hyperlinks></worksheet>')),
      "MACRO_PART":dict(a,**{"xl/vbaProject.bin":b"SYNTHETIC-NOT-A-MACRO"}),
      "MACRO_TYPE":modify(a,ct,a[ct].replace(M+"sheet.main+xml","application/vnd.ms-excel.sheet.macroEnabled.main+xml")),
      "DTD":modify(a,p,'<!DOCTYPE worksheet [<!ENTITY synthetic "SYN">]>'+a[p]),
      "XML_BROKEN":modify(a,p,a[p][:-8]),
      "XML_ENCODING":modify(a,p,b'\xff\xfe'+a[p].encode('utf-16-le')),
      "ORPHAN":dict(a,**{"xl/worksheets/sheet2.xml":sheet()}),
      "BAD_REL":modify(a,r,a[r].replace("worksheets/sheet1.xml","worksheets/sheet9.xml")),
      "DUP_CELL":single(row(1,xcell("A1","n","1"),xcell("A1","n","2"))),
      "ROW_MISMATCH":single(row(1,xcell("A2","n","1"))),
      "OUT_OF_GRID":single(row(1,xcell("AG1","n","1"))),
      "OUT_OF_DIMENSION":single(row(1,xcell("B1","n","1")),dimension="A1"),
      "OVERLAP_MERGE":single(row(1,xcell("A1","n","1")),["A1:B2","B2:C3"]),
      "COVERED_VALUE":single(row(1,xcell("A1","n","1"),xcell("B1","n","9")),["A1:B1"]),
      "MERGE_LIMIT_AREA":single("",["A1:AF100"]),
      "SHARED_BAD_INDEX":single(row(1,xcell("A1","s","0"))),
      "BOOL_BAD":single(row(1,xcell("A1","b","2"))),
      "NUMBER_BAD":single(row(1,xcell("A1","n","NaN"))),
      "DATE_BAD":single(row(1,xcell("A1","d","2024-02-30"))),
      "ERROR_BAD":single(row(1,xcell("A1","e","SYN"))),
      "LONG_TEXT":single(row(1,xcell("A1","inlineStr","A"*513))),
      "STYLES_UNSUPPORTED":dict(a,**{"xl/styles.xml":"<synthetic/>"}),
      "DUP_SHEET":doc([("SYN-A","visible",sheet()),("syn-a","visible",sheet())]),
      "SHEET_LIMIT":doc([(f"SYN-{i}","visible",sheet()) for i in range(6)]),
      "CELL_LIMIT":single(''.join(row(i,xcell(f"A{i}","n","1"),xcell(f"B{i}","n","2")) for i in range(1,52))),
      "ZIP_RATIO":modify(a,p," "*60000),
      "ZIP_MEMBER_LIMIT":modify(a,p," "*65537),
      "ZIP_TRAVERSAL":dict(a,**{"../synthetic.xml":"<synthetic/>"}),
      "ZIP_DUP":list(a.items())+[(p,a[p])],
      "DENIED_CLASS":a,"DENIED_CATEGORY":a,"WRONG_MEDIA":a,
    }
    out={k:pack(v) for k,v in {**valid,**bad}.items()}
    out["TRUNCATED"]=out["BASIC"][:-11]
    out["XLS_LEGACY"]=b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1SYNTHETIC-NOT-XLS"
    out["ZIP_BYTES"]=pack(modify(a,p," "*65000),ZIP_STORED)
    return out
def generate():
    folder=ROOT/"xlsx_corpus";folder.mkdir(exist_ok=True);entries={}
    for name,b in sorted(cases().items()):
        key="SYN-XLSX-"+name.replace("_","-");fn=name.lower()+".xlsx";(folder/fn).write_bytes(b)
        entries[key]={"file":fn,"sha256":hashlib.sha256(b).hexdigest(),"bytes":len(b),
                       "media_type":"text/csv" if name=="WRONG_MEDIA" else "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                       "classification":"DENIED" if name=="DENIED_CLASS" else "C0",
                       "category":"DENIED_CATEGORY" if name=="DENIED_CATEGORY" else "AGGREGATE_FIXTURE",
                       "route":"https://example.invalid/xlsx/"+name.lower().replace("_","-"),
                       "logical_context":"SYN-CONTEXT-XLSX-"+name.replace("_","-"),"observed_at":None,
                       "profile":PROFILE,"parameters_digest":digest(PROFILE)}
    p=ROOT/"xlsx_cases.json";p.write_text(json.dumps({"corpus_version":"C0-XLSX-1","cases":entries},sort_keys=True,indent=2)+"\n")
    print(hashlib.sha256(p.read_bytes()).hexdigest(),len(entries))
if __name__=="__main__":generate()
