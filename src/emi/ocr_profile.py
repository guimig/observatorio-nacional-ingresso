"""IMP-015 bounded synthetic raster profile; not a general document sandbox."""
from io import BytesIO
import struct,zlib,hashlib
from importlib.metadata import version,PackageNotFoundError
from .security import ContractError
from .extraction_common import fail
from .extraction_pdf_profile import _classic_xref

PROFILE={"format":"OCR_C0","profile_version":"1","max_input_bytes":1048576,
         "max_pages":3,"max_width":1600,"max_height":1600,"max_page_pixels":450000,
         "max_total_pixels":800000,"max_png_chunks":32,"max_ocr_png_bytes":1048576,
         "max_regions":100,"max_tsv_bytes":65536,"max_literal":512,"timeout_seconds":8,
         "cpu_seconds":6,"memory_bytes":536870912,"confidence_threshold_bp":9000,
         "dpi_hint":288,"language":"eng","psm":6,"max_envelope_bytes":150000}
LIBRARIES={"Pillow":"13.0.0","pypdf":"6.21.4"}
MEDIA_PNG="image/png";MEDIA_PDF="application/pdf"

def _dependency(name):
    try:
        if version(name)!=LIBRARIES[name]:fail("OCR_DEPENDENCY_VERSION")
    except PackageNotFoundError:fail("OCR_DEPENDENCY_UNAVAILABLE")

def _dimensions(w,h):
    if type(w)!=int or type(h)!=int or not (1<=w<=PROFILE["max_width"] and 1<=h<=PROFILE["max_height"]) or w*h>PROFILE["max_page_pixels"]:
        fail("OCR_PIXEL_LIMIT")
def _png(body):
    # Only grayscale 8-bit PNG, no ancillary metadata, interlace or extra streams.
    if not body.startswith(b"\x89PNG\r\n\x1a\n"):fail("OCR_PNG_HEADER")
    at=8;count=0;w=h=None;idat=[];ended=False
    while at<len(body):
        count+=1
        if count>PROFILE["max_png_chunks"] or len(body)-at<12:fail("OCR_PNG_STRUCTURE")
        n=struct.unpack_from(">I",body,at)[0];kind=body[at+4:at+8]
        end=at+12+n
        if end>len(body):fail("OCR_PNG_STRUCTURE")
        data=body[at+8:at+8+n]
        if zlib.crc32(kind+data)&0xffffffff!=int.from_bytes(body[at+8+n:end],"big"):fail("OCR_PNG_CRC")
        if kind==b"IHDR":
            if count!=1 or n!=13:fail("OCR_PNG_STRUCTURE")
            w,h,depth,color,comp,filt,inter=struct.unpack(">IIBBBBB",data)
            _dimensions(w,h)
            if (depth,color,comp,filt,inter)!=(8,0,0,0,0):fail("OCR_PNG_PROFILE")
        elif kind==b"IDAT":
            if w is None or ended:fail("OCR_PNG_STRUCTURE")
            idat.append(data)
        elif kind==b"IEND":
            if n or not idat or end!=len(body):fail("OCR_PNG_STRUCTURE")
            ended=True
        else:fail("OCR_PNG_PROFILE")
        at=end
    if not ended:fail("OCR_PNG_STRUCTURE")
    # Bound actual inflation before Pillow decodes; exact per-scanline count, no trailing stream.
    size=(w+1)*h
    try:
        d=zlib.decompressobj();raw=d.decompress(b"".join(idat),size+1)
        if len(raw)!=size or not d.eof or d.unconsumed_tail or d.unused_data or any(raw[i]>4 for i in range(0,size,w+1)):
            fail("OCR_PNG_INFLATION")
    except zlib.error:fail("OCR_PNG_INFLATION")
    _dependency("Pillow")
    from PIL import Image
    try:
        with Image.open(BytesIO(body),formats=["PNG"]) as im:
            if im.size!=(w,h) or im.mode!="L":fail("OCR_PNG_PROFILE")
            im.load();return im.copy()
    except ContractError:raise
    except Exception:fail("OCR_PNG_DECODE")

def _keys(obj,expected):
    if set(obj.keys())!=set(expected):fail("OCR_PDF_PROFILE")

def _pdf(body):
    # Pinned classical xref, one uncompressed grayscale full-page image per page.
    # Read the embedded pixel plane directly, no general PDF rendering or active content.
    _dependency("pypdf");_dependency("Pillow")
    from pypdf import PdfReader
    from PIL import Image
    try:
        _classic_xref(body)
        reader=PdfReader(BytesIO(body),strict=True)
        if reader.is_encrypted:fail("OCR_PDF_PROFILE")
        _keys(reader.trailer,("/Size","/Root"))
        root=reader.trailer["/Root"]
        _keys(root,("/Type","/Pages"))
        if root["/Type"]!="/Catalog":fail("OCR_PDF_PROFILE")
        tree=root["/Pages"]
        _keys(tree,("/Type","/Count","/Kids"))
        kids=tree["/Kids"];count=int(tree["/Count"])
        if count!=len(kids) or count<1 or tree["/Type"]!="/Pages":fail("OCR_PDF_PROFILE")
        if count>PROFILE["max_pages"]:fail("OCR_PAGE_LIMIT")
        if any(k.get_object()["/Type"]!="/Page" for k in kids):fail("OCR_PDF_PROFILE")
        out=[];total=0
        for k in kids:
            p=k.get_object();_keys(p,("/Type","/Parent","/MediaBox","/Resources","/Contents"))
            res=p["/Resources"];_keys(res,("/XObject",));xs=res["/XObject"];_keys(xs,("/Im0",))
            im=xs["/Im0"]
            _keys(im,("/Type","/Subtype","/Width","/Height","/ColorSpace","/BitsPerComponent"))
            if im["/Type"]!="/XObject" or im["/Subtype"]!="/Image" or im["/ColorSpace"]!="/DeviceGray" or int(im["/BitsPerComponent"])!=8:
                fail("OCR_PDF_PROFILE")
            w,h=int(im["/Width"]),int(im["/Height"]);_dimensions(w,h);total+=w*h
            if total>PROFILE["max_total_pixels"]:fail("OCR_PIXEL_LIMIT")
            if w%4 or h%4 or list(p["/MediaBox"])!=[0,0,w//4,h//4]:fail("OCR_PDF_GEOMETRY")
            stream=p["/Contents"];_keys(stream,())
            if stream.get_data()!=f"q {w//4} 0 0 {h//4} 0 0 cm /Im0 Do Q\n".encode("ascii"):fail("OCR_PDF_PROFILE")
            raw=im.get_data()
            if len(raw)!=w*h:fail("OCR_PDF_GEOMETRY")
            out.append(Image.frombytes("L",(w,h),raw))
        return out
    except ContractError as e:
        if str(e).startswith("OCR_"):raise
        fail("OCR_PDF_STRUCTURE")
    except Exception:fail("OCR_PDF_STRUCTURE")

def load_rasters(body,media,orientations):
    if not len(body)<=PROFILE["max_input_bytes"]:fail("OCR_INPUT_LIMIT")
    if type(orientations)!=list or not orientations or any(type(x)!=int or x not in {0,90,180,270} for x in orientations):
        fail("OCR_ORIENTATION_UNSUPPORTED")
    if len(orientations)>PROFILE["max_pages"]:fail("OCR_PAGE_LIMIT")
    if media==MEDIA_PNG:images=[_png(body)]
    elif media==MEDIA_PDF:images=_pdf(body)
    else:fail("OCR_MEDIA")
    if len(images)!=len(orientations):fail("OCR_ORIENTATION_COUNT")
    if sum(i.width*i.height for i in images)>PROFILE["max_total_pixels"]:fail("OCR_PIXEL_LIMIT")
    return images

def normalize(im,correction):
    from PIL import Image
    w,h=im.size
    matrices={0:[1,0,0,0,1,0],90:[0,-1,h,1,0,0],180:[-1,0,w,0,-1,h],270:[0,1,0,-1,0,w]}
    ops={90:Image.Transpose.ROTATE_270,180:Image.Transpose.ROTATE_180,270:Image.Transpose.ROTATE_90}
    n=im.copy() if correction==0 else im.transpose(ops[correction])
    b=BytesIO();n.save(b,format="PNG",compress_level=9)
    if len(b.getvalue())>PROFILE["max_ocr_png_bytes"]:fail("OCR_INPUT_LIMIT")
    return b.getvalue(),n.size,matrices[correction]

def original_box(box,w,h,rotation):
    x0,y0,x1,y1=box
    if rotation==0:return [x0,y0,x1,y1]
    if rotation==90:return [y0,h-x1,y1,h-x0]
    if rotation==180:return [w-x1,h-y1,w-x0,h-y0]
    if rotation==270:return [w-y1,x0,w-y0,x1]
    fail("OCR_ORIENTATION_UNSUPPORTED")
