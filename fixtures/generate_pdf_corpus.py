"""Generate only the enumerated synthetic PDFs, byte-deterministically (no external input).
Minimal PDF writer for fixtures, not a production reader or general document authoring tool.
"""
import hashlib
import json
from pathlib import Path
from emi.contracts import digest

ROOT = Path(__file__).resolve().parent
CORPUS = ROOT / "pdf_corpus"
PROFILE = {"format":"PDF_TEXT","profile_version":"1","order":"PARSER_EMISSION",
           "coordinate_system":"PAGE_TOP_LEFT_MPT","group_gap_mpt":3000,
           "baseline_tolerance_mpt":1000,"max_pages":10,"max_glyphs":4096,
           "max_blocks":100,"max_literal":512,"max_input_bytes":65536,
           "max_objects":256,"max_streams_per_page":4,"max_operations":2000,
           "max_page_dimension_pt":2000,"max_image_objects":100,"max_envelope_bytes":150000}
VERSION = "C0-PDF-1"

def literal(text):
    out = bytearray(b"(")
    for v in text.encode("cp1252"):
        if v in (40,41,92):
            out.extend(b"\\"+bytes([v]))
        elif v <32 or v>=127:
            out.extend(("\\%03o"%v).encode("ascii"))
        else:
            out.append(v)
    return bytes(out)+b")"

def line(text,x=72,y=720,size=12):
    return (f"BT /F1 {size} Tf 1 0 0 1 {x} {y} Tm ".encode("ascii") + literal(text)+b" Tj ET\n")

def stream(data, attrs=b""):
    return b"<< /Length "+str(len(data)).encode()+b" "+attrs+b" >>\nstream\n"+data+b"\nendstream"

def pdf(pages, *, action=False, annots=False, rotate=False, image=False, filter_stream=False, bad_count=False):
    # Objects 1: catalog, 2: flat page tree, 3: standard WinAnsi Helvetica.
    objects = [b"", b"", b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>"]
    image_id = None
    if image:
        image_id = len(objects)+1
        objects.append(stream(b"\x80",b"/Type /XObject /Subtype /Image /Width 1 /Height 1 /ColorSpace /DeviceGray /BitsPerComponent 8"))
    page_ids = []
    for parts in pages:
        if isinstance(parts,bytes):
            parts = [parts]
        ids=[]
        for data in parts:
            ids.append(len(objects)+1)
            objects.append(stream(data, b"/Filter /FlateDecode" if filter_stream else b""))
        contents = str(ids[0]).encode()+b" 0 R" if len(ids)==1 else b"["+b" ".join(str(i).encode()+b" 0 R" for i in ids)+b"]"
        resource = b"<< /Font << /F1 3 0 R >>"
        if image:
            resource+=b" /XObject << /Im1 "+str(image_id).encode()+b" 0 R >>"
        resource+=b" >>"
        page_ids.append(len(objects)+1)
        objects.append(b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources "+resource+
                       b" /Contents "+contents+(b" /Rotate 90" if rotate else b"")+
                       (b" /Annots []" if annots else b"")+b" >>")
    objects[0]=b"<< /Type /Catalog /Pages 2 0 R"+(b" /OpenAction << /S /Named /N /NextPage >>" if action else b"")+b" >>"
    objects[1]=b"<< /Type /Pages /Count "+str(len(page_ids)+(1 if bad_count else 0)).encode()+b" /Kids ["+b" ".join(str(i).encode()+b" 0 R" for i in page_ids)+b"] >>"
    data=bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    offsets=[0]
    for i,obj in enumerate(objects,1):
        offsets.append(len(data))
        data.extend(str(i).encode()+b" 0 obj\n"+obj+b"\nendobj\n")
    xref=len(data)
    data.extend(b"xref\n0 "+str(len(offsets)).encode()+b"\n0000000000 65535 f \n")
    for o in offsets[1:]:
        data.extend(f"{o:010d} 00000 n \n".encode())
    data.extend(b"trailer\n<< /Size "+str(len(offsets)).encode()+b" /Root 1 0 R >>\nstartxref\n"+str(xref).encode()+b"\n%%EOF\n")
    return bytes(data)

def cases():
    basic=pdf([line("SYN-CURSO-A 7")+line("SYN-CURSO-B 0",y=696)])
    image=b"q 40 0 0 40 20 20 cm /Im1 Do Q\n"
    return {
        "BASIC":basic,
        "MULTIPAGE":pdf([line("SYN-PAGINA-1"),line("SYN-PAGINA-2")+line("SYN-BLOCO-2",y=696)]),
        "MIXED":pdf([line("SYN-TEXTO-1"),b"",image,line("SYN-TEXTO-4")],image=True),
        "BLANK":pdf([b""]),
        "IMAGE":pdf([image],image=True),
        "ACCENT":pdf([line("Formação & Arte")]),
        "ORDER":pdf([line("SYN-DIREITA",x=330)+line("SYN-ESQUERDA",x=72)+line("SYN-ABAIXO",y=696)]),
        "GAP":pdf([line("SYN-A",x=72)+line("SYN-B",x=220)]),
        "CONTIG":pdf([b"BT /F1 12 Tf 1 0 0 1 72 720 Tm (SYN-) Tj (A 0) Tj ET\n"]),
        "MULTISTREAM":pdf([[line("SYN-STREAM-1"),line("SYN-STREAM-2",y=696)]]),
        "SPACE":pdf([line("SYN-A  0 ")]),
        "DASH":pdf([line("-")]),
        "NUMERIC":pdf([line("7")+line("0",y=696)+line("80%",y=672)]),
        "BAD_HEADER":b"NOT-A-PDF\n",
        "TRUNCATED":basic[:-27],
        "BAD_XREF":basic.replace(b"0000000015 00000 n",b"0009999999 00000 n",1),
        "ACTIVE":pdf([line("SYN-BLOCK")],action=True),
        "ANNOT":pdf([line("SYN-BLOCK")],annots=True),
        "ROTATED":pdf([line("SYN-BLOCK")],rotate=True),
        "INVISIBLE":pdf([b"BT /F1 12 Tf 1 0 0 1 72 720 Tm 3 Tr (SYN-BLOCK) Tj ET\n"]),
        "OUTSIDE":pdf([line("SYN-OUTSIDE",x=610)]),
        "FORMULA":pdf([line("=SYN")]),
        "FILTER":pdf([line("SYN-BLOCK")],filter_stream=True),
        "BAD_COUNT":pdf([line("SYN-BLOCK")],bad_count=True),
        "LIMIT_BYTES":pdf([b" "*65537]),
        "LIMIT_PAGES":pdf([b""]*11),
        "LIMIT_BLOCKS":pdf([b"".join(line("SYN",x=10,y=780-7*i,size=4) for i in range(101))]),
        "LIMIT_GLYPHS":pdf([b"".join(line("A"*500,x=10,y=780-12*i,size=1) for i in range(9))]),
        "LIMIT_LITERAL":pdf([line("A"*513,x=10,y=720,size=1)]),
        "BOUNDARY_LITERAL":pdf([line("A"*512,x=10,y=720,size=1)]),
        "BOUNDARY_PAGES":pdf([b""]*10),
        "DENIED_CLASS":pdf([line("SYN-TIPO-PROIBIDO")]),
        "DENIED_CATEGORY":pdf([line("SYN-TIPO-PROIBIDO")]),
        "MIRROR":basic,
        "WRONG_MEDIA":basic,
    }

def generate():
    CORPUS.mkdir(exist_ok=True)
    result={}
    for name,body in cases().items():
        key="SYN-PDF-"+name.replace("_","-")
        filename=name.lower()+".pdf"
        (CORPUS/filename).write_bytes(body)
        result[key]={"file":filename,"sha256":hashlib.sha256(body).hexdigest(),"bytes":len(body),
                     "media_type":"text/html" if name=="WRONG_MEDIA" else "application/pdf",
                     "classification":"DENIED" if name=="DENIED_CLASS" else "C0",
                     "category":"DENIED_CATEGORY" if name=="DENIED_CATEGORY" else "AGGREGATE_FIXTURE",
                     "route":"https://example.invalid/pdf/"+name.lower().replace("_","-"),
                     "logical_context":"SYN-CONTEXT-PDF-"+name.replace("_","-"),
                     "observed_at":None,"profile":PROFILE,"parameters_digest":digest(PROFILE)}
    p=ROOT/"pdf_cases.json"
    p.write_text(json.dumps({"corpus_version":VERSION,"cases":result},sort_keys=True,indent=2)+"\n")
    print(hashlib.sha256(p.read_bytes()).hexdigest(),len(result))

if __name__=="__main__":
    generate()
