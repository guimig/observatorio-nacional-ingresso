"""Generate closed, artificial raster/scan fixtures. No input or real records."""
from pathlib import Path
from io import BytesIO
from hashlib import sha256
import json,struct,zlib
from PIL import Image,ImageDraw,ImageFont,ImageFilter
from emi.ocr_profile import PROFILE,MEDIA_PDF,MEDIA_PNG
from emi.contracts import digest
ROOT=Path(__file__).resolve().parent
FONT=Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf")
FONT_SHA="57f73e11f51999432bf7ab22ce55b6f945d5eca1bf824404cfa9ec2e3718c84e"
def image(lines=("SYN CURSO 7",),size=42,shade=0,blur=0):
    assert sha256(FONT.read_bytes()).hexdigest()==FONT_SHA
    im=Image.new("L",(720,208),255);d=ImageDraw.Draw(im)
    font=ImageFont.truetype(str(FONT),size)
    for i,line in enumerate(lines):d.text((36,22+64*i),line,fill=shade,font=font)
    return im.filter(ImageFilter.GaussianBlur(blur)) if blur else im
def png(im):
    b=BytesIO();im.save(b,format="PNG",compress_level=9);return b.getvalue()
def pdf(images,flag=None):
    # Valid classic PDF; 288 px/inch, full page grayscale uncompressed image.
    def stream(content,spec=b""):
        return b"<< /Length "+str(len(content)).encode()+b" "+spec+b" >>\nstream\n"+content+b"\nendstream"
    objs=[b"<< /Type /Catalog /Pages 2 0 R"+(b" /OpenAction 2 0 R" if flag=="active" else b"")+b" >>",b""]
    kids=[]
    for im in images:
        w,h=im.size;p=len(objs)+1;img=p+1;cnt=p+2;kids.append(f"{p} 0 R")
        geom=f"0 0 {w//4} {h//4+int(flag=='geometry')}"
        objs.append(f"<< /Type /Page /Parent 2 0 R /MediaBox [{geom}] /Resources << /XObject << /Im0 {img} 0 R >> >> /Contents {cnt} 0 R >>".encode())
        spec=f"/Type /XObject /Subtype /Image /Width {w} /Height {h} /ColorSpace /DeviceGray /BitsPerComponent 8".encode()
        if flag=="filter":spec+=b" /Filter /FlateDecode"
        raw=im.tobytes()
        objs.append(stream(zlib.compress(raw) if flag=="filter" else raw,spec))
        content=(f"q {w//4} 0 0 {h//4} 0 0 cm /Im0 Do Q\n" if flag!="text" else "BT (SYN) Tj ET\n").encode()
        objs.append(stream(content))
    objs[1]=f"<< /Type /Pages /Count {len(kids)} /Kids [{' '.join(kids)}] >>".encode()
    out=bytearray(b"%PDF-1.4\n");offs=[0]
    for i,o in enumerate(objs,1):
        offs.append(len(out));out.extend(f"{i} 0 obj\n".encode()+o+b"\nendobj\n")
    at=len(out);out.extend(f"xref\n0 {len(offs)}\n0000000000 65535 f \n".encode())
    out.extend("".join(f"{o:010d} 00000 n \n" for o in offs[1:]).encode())
    out.extend(f"trailer\n<< /Size {len(offs)} /Root 1 0 R >>\nstartxref\n{at}\n%%EOF\n".encode());return bytes(out)
def chunk(kind,b):
    return struct.pack(">I",len(b))+kind+b+struct.pack(">I",zlib.crc32(kind+b)&0xffffffff)
def oversize_png():
    return b"\x89PNG\r\n\x1a\n"+chunk(b"IHDR",struct.pack(">IIBBBBB",1601,208,8,0,0,0,0))+chunk(b"IDAT",zlib.compress(b"\x00"))+chunk(b"IEND",b"")
def inflation_png():
    return b"\x89PNG\r\n\x1a\n"+chunk(b"IHDR",struct.pack(">IIBBBBB",8,8,8,0,0,0,0))+chunk(b"IDAT",zlib.compress(b"\x00"*100))+chunk(b"IEND",b"")
def cases():
    a=image();multi=image(("SYN CURSO 7","SYN VAGAS 0"));b=image(("SYN VAGAS 0",));blank=Image.new("L",(720,208),255)
    r90=a.transpose(Image.Transpose.ROTATE_270);r180=a.transpose(Image.Transpose.ROTATE_180);r270=a.transpose(Image.Transpose.ROTATE_90)
    low=image(("SYN CURSO 7",),size=18,shade=120,blur=1.15)
    def p(im,o=0):return (png(im),MEDIA_PNG,[o])
    def d(ims,os,flag=None):return (pdf(ims,flag),MEDIA_PDF,os)
    good={"CLEAN":p(a),"MULTILINE":p(multi),"ROT90":p(r90,270),"ROT180":p(r180,180),"ROT270":p(r270,90),
          "LOW":p(low),"BLANK":p(blank),"PDF-SCAN":d([a],[0]),"PDF-MULTI":d([a,b],[0,0]),
          "PDF-ROT":d([r90],[270]),"PDF-BLANK":d([blank],[0]),"PDF-MIXED":d([a,blank],[0,0]),"MIRROR":p(a)}
    bad={"SKEW":p(a.rotate(7,fillcolor=255),7),"UNKNOWN-ORIENTATION":(png(a),MEDIA_PNG,[None]),
         "ORIENTATION-COUNT":(png(a),MEDIA_PNG,[0,0]),"PNG-CRC":(png(a)[:-1]+bytes([png(a)[-1]^1]),MEDIA_PNG,[0]),
         "PNG-TRUNCATED":(png(a)[:-12],MEDIA_PNG,[0]),"PNG-PIXEL-LIMIT":(oversize_png(),MEDIA_PNG,[0]),
         "PNG-INFLATION":(inflation_png(),MEDIA_PNG,[0]),"PNG-COLOR":p(a.convert("RGB")),"PNG-MAGIC":(b"SYNTHETIC",MEDIA_PNG,[0]),
         "PDF-TEXT":d([a],[0],"text"),"PDF-ACTIVE":d([a],[0],"active"),"PDF-FILTER":d([a],[0],"filter"),
         "PDF-GEOMETRY":d([a],[0],"geometry"),"PDF-TRUNCATED":(pdf([a])[:-12],MEDIA_PDF,[0]),
         "PDF-PAGE-LIMIT":d([a]*4,[0]),"PDF-ORIENTATION-COUNT":d([a,b],[0]),
         "INPUT-LIMIT":(b"SYN"+b" "*1048576,MEDIA_PNG,[0]),
         "DENIED-CLASS":p(a),"DENIED-CATEGORY":p(a),"WRONG-MEDIA":(png(a),"text/plain",[0])}
    return {**good,**bad}
def generate():
    folder=ROOT/"ocr_corpus";folder.mkdir(exist_ok=True);entries={}
    for name,(b,media,ori) in sorted(cases().items()):
        key="SYN-OCR-"+name;fn=name.lower()+(".pdf" if media==MEDIA_PDF else ".png");(folder/fn).write_bytes(b)
        entries[key]={"file":fn,"sha256":sha256(b).hexdigest(),"bytes":len(b),"media_type":media,"orientations":ori,
             "classification":"DENIED" if name=="DENIED-CLASS" else "C0","category":"DENIED_CATEGORY" if name=="DENIED-CATEGORY" else "AGGREGATE_FIXTURE",
             "route":"https://example.invalid/ocr/"+name.lower(),"logical_context":"SYN-CONTEXT-OCR-"+name,"observed_at":None,
             "profile":PROFILE,"parameters_digest":digest(PROFILE)}
    p=ROOT/"ocr_cases.json";p.write_text(json.dumps({"corpus_version":"C0-OCR-1","cases":entries},sort_keys=True,indent=2)+"\n")
    print(sha256(p.read_bytes()).hexdigest(),len(entries))
if __name__=="__main__":generate()
