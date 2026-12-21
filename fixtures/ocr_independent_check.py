"""Independent PDFium raster and text-layer check on only positive pinned C0 PDFs."""
from importlib.metadata import version
from PIL import ImageChops
import pypdfium2 as pdfium
from emi.ocr_corpus import _case
from emi.ocr_profile import load_rasters
assert version("pypdfium2")=="5.13.0"
count=0
for name in ["PDF-SCAN","PDF-MULTI","PDF-ROT","PDF-BLANK","PDF-MIXED"]:
    c,b=_case("SYN-OCR-"+name)
    ds=load_rasters(b,c["media_type"],c["orientations"]);doc=pdfium.PdfDocument(b)
    try:
        assert len(doc)==len(ds)
        for i,im in enumerate(ds):
            page=doc[i]
            try:
                t=page.get_textpage()
                try:assert t.get_text_range()==""
                finally:t.close()
                bm=page.render(scale=4,grayscale=True)
                try:r=bm.to_pil().copy()
                finally:bm.close()
                assert r.size==im.size and ImageChops.difference(r.convert("L"),im).getbbox() is None
                count+=1
            finally:page.close()
        print(name, len(ds), "pages, zero text layer, pixel-exact raster")
    finally:doc.close()
print("5/5 independent PDF cases;",count,"pages pixel-exact")
