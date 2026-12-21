"""Fail-closed gate for a deliberately tiny, closed C0 PDF profile.
Not a generic PDF validator or sandbox. No decompression, forms, actions or OCR.
"""
from io import BytesIO
import re
from .security import ContractError
from .pdf_corpus import PROFILE

MAX_OBJECTS = PROFILE["max_objects"]
MAX_STREAMS_PER_PAGE=PROFILE["max_streams_per_page"]
MAX_OPERATIONS=PROFILE["max_operations"]
MAX_PAGE_DIMENSION=PROFILE["max_page_dimension_pt"]
# A closed profile allowing standard textual and minimal image-only test pages.
OPS={b"BT",b"ET",b"Tf",b"Tm",b"Td",b"TD",b"T*",b"TL",b"Tj",b"TJ",b"q",b"Q",b"cm",b"Do"}

def fail(code):
    raise ContractError(code)

def _classic_xref(body):
    if not body.startswith(b"%PDF-1.4\n"):
        fail("PDF_HEADER")
    tail=re.search(rb"\nstartxref\n([0-9]{1,7})\n%%EOF\n?\Z",body)
    if not tail:
        fail("PDF_EOF")
    offset=int(tail.group(1))
    m=re.match(rb"xref\n0 ([0-9]{1,4})\n",body[offset:])
    if not m:
        fail("PDF_XREF")
    n=int(m.group(1))
    if not 2<=n<=MAX_OBJECTS:
        fail("PDF_OBJECT_LIMIT")
    pos=offset+m.end()
    for i in range(n):
        entry=re.match(rb"([0-9]{10}) ([0-9]{5}) ([fn]) \n",body[pos:])
        if not entry:
            fail("PDF_XREF")
        addr,gen,typ=entry.groups()
        if i==0:
            if (addr,gen,typ)!=(b"0000000000",b"65535",b"f"):fail("PDF_XREF")
        elif gen!=b"00000" or typ!=b"n" or not body[int(addr):].startswith(str(i).encode()+b" 0 obj\n"):
            fail("PDF_XREF")
        pos+=entry.end()
    if not body[pos:].startswith(b"trailer\n"):
        fail("PDF_XREF")

def _keys(obj,allowed,code="PDF_PROFILE"):
    if not set(obj.keys())<=set(allowed):
        fail(code)

def _contents(page):
    from pypdf.generic import ArrayObject, StreamObject
    contents=page.get("/Contents")
    if contents is None:
        return []
    obj=contents.get_object()
    items=list(obj) if isinstance(obj,ArrayObject) else [obj]
    if len(items)>MAX_STREAMS_PER_PAGE:
        fail("PDF_STREAM_LIMIT")
    streams=[]
    for x in items:
        st=x.get_object()
        if not isinstance(st,StreamObject):
            fail("PDF_PROFILE")
        # Reject filters before any get_data or content parser.
        if "/Filter" in st:
            fail("PDF_FILTER")
        _keys(st,{"/Length"})
        streams.append(st)
    return streams

def _operation_check(operations,resources):
    text=False; stack=0
    for args,op in operations:
        if op not in OPS:
            fail("PDF_OPERATOR")
        if op==b"BT":
            if text:fail("PDF_STRUCTURE")
            text=True
        elif op==b"ET":
            if not text:fail("PDF_STRUCTURE")
            text=False
        elif op in {b"Tf",b"Tm",b"Td",b"TD",b"T*",b"TL",b"Tj",b"TJ"}:
            if not text:fail("PDF_STRUCTURE")
            if op==b"Tf" and (len(args)!=2 or str(args[0]) not in resources.get("/Font",{})):
                fail("PDF_PROFILE")
        elif op in {b"q",b"Q",b"cm",b"Do"}:
            if text:fail("PDF_STRUCTURE")
            if op==b"q":stack+=1
            if op==b"Q":
                stack-=1
                if stack<0:fail("PDF_STRUCTURE")
            if op==b"Do" and (len(args)!=1 or str(args[0]) not in resources.get("/XObject",{})):
                fail("PDF_PROFILE")
    if text or stack:
        fail("PDF_STRUCTURE")

def inspect(body,max_pages):
    """Return declared page sizes (pt) after structural preflight using pypdf."""
    from pypdf import PdfReader
    _classic_xref(body)
    try:
        reader=PdfReader(BytesIO(body),strict=True)
        if reader.is_encrypted:
            fail("PDF_ENCRYPTED")
        _keys(reader.trailer,{"/Size","/Root"})
        root=reader.trailer["/Root"]
        _keys(root,{"/Type","/Pages"},"PDF_ACTIVE_OR_UNSUPPORTED")
        if root.get("/Type")!="/Catalog":
            fail("PDF_STRUCTURE")
        tree=root["/Pages"]
        _keys(tree,{"/Type","/Count","/Kids"})
        count=int(tree["/Count"])
        if count>max_pages:
            fail("PDF_PAGE_LIMIT")
        if count<1 or count!=len(tree["/Kids"]) or tree.get("/Type")!="/Pages":
            fail("PDF_STRUCTURE")
        # Closed flat tree; no indirect recursive page structures.
        if any(k.get_object().get("/Type")!="/Page" for k in tree["/Kids"]):
            fail("PDF_PROFILE")
        pages=list(reader.pages)
        if len(pages)!=count:
            fail("PDF_STRUCTURE")
        sizes=[]; operations=0
        for p in pages:
            _keys(p,{"/Type","/Parent","/MediaBox","/Resources","/Contents","/Rotate","/CropBox"},"PDF_ACTIVE_OR_UNSUPPORTED")
            if int(p.get("/Rotate",0))!=0:
                fail("PDF_ROTATION")
            box=tuple(float(x) for x in p.mediabox)
            if (len(box)!=4 or box[:2]!=(0.,0.) or not all(0<v<=MAX_PAGE_DIMENSION for v in box[2:])
                    or ("/CropBox" in p and tuple(float(x) for x in p.cropbox)!=box)):
                fail("PDF_PAGE_BOX")
            res=p["/Resources"].get_object()
            _keys(res,{"/Font","/XObject"})
            for font in res.get("/Font",{}).values():
                f=font.get_object()
                _keys(f,{"/Type","/Subtype","/BaseFont","/Encoding"})
                if f.get("/Type")!="/Font" or f.get("/Subtype")!="/Type1" or f.get("/BaseFont")!="/Helvetica" or f.get("/Encoding")!="/WinAnsiEncoding":
                    fail("PDF_FONT")
            for obj in res.get("/XObject",{}).values():
                im=obj.get_object()
                if "/Filter" in im:fail("PDF_FILTER")
                _keys(im,{"/Type","/Subtype","/Width","/Height","/ColorSpace","/BitsPerComponent","/Length"})
                if (im.get("/Type")!="/XObject" or im.get("/Subtype")!="/Image" or
                    int(im.get("/Width",0))!=1 or int(im.get("/Height",0))!=1 or
                    im.get("/ColorSpace")!="/DeviceGray" or int(im.get("/BitsPerComponent",0))!=8):
                    fail("PDF_PROFILE")
            streams=_contents(p)
            if streams:
                cs=p.get_contents()
                ops=cs.operations
                operations+=len(ops)
                if operations>MAX_OPERATIONS:fail("PDF_OPERATION_LIMIT")
                _operation_check(ops,res)
            sizes.append(box[2:])
        return sizes
    except ContractError:
        raise
    except Exception:
        # Raw library exceptions are not emitted to the caller/readback.
        fail("PDF_MALFORMED")
