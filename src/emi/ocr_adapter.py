"""Local optional backend boundary; one fixed executable/model, no network API."""
from typing import Protocol
from pathlib import Path
from hashlib import sha256
from tempfile import TemporaryDirectory
from subprocess import run,TimeoutExpired,SubprocessError
import resource,os
from .ocr_profile import PROFILE
from .extraction_common import fail
ENGINE_ID="TESSERACT_LOCAL"
BINARY=Path("/usr/bin/tesseract")
MODEL=Path("/usr/share/tesseract-ocr/5/tessdata/eng.traineddata")
BINARY_SHA="74b76a5b994adcc18be362bf64ed5118082b2401d5d9a35242e92fc4c62e2b4b"
MODEL_SHA="7d4322bd2a7749724879683fc3912cb542f19906c83bcc1a52132556427170b2"
ENGINE={"id":ENGINE_ID,"version":"5.5.0","binary_sha256":BINARY_SHA,"model_sha256":MODEL_SHA,
        "language":"eng","psm":6,"dpi_hint":288,"threads":1}
class OCRAdapter(Protocol):
    def recognize(self,png:bytes)->bytes: ...

def _hash(p,limit):
    try:
        if not p.is_file() or p.stat().st_size>limit:fail("OCR_ENGINE_UNAVAILABLE")
        with p.open("rb") as f:
            b=f.read(limit+1)
        if len(b)>limit:fail("OCR_ENGINE_UNAVAILABLE")
        return sha256(b).hexdigest()
    except OSError:fail("OCR_ENGINE_UNAVAILABLE")
def _check():
    if not os.access(BINARY,os.X_OK):fail("OCR_ENGINE_UNAVAILABLE")
    if _hash(BINARY,8*1024*1024)!=BINARY_SHA or _hash(MODEL,32*1024*1024)!=MODEL_SHA:
        fail("OCR_ENGINE_VERSION")
def _child_limits():
    resource.setrlimit(resource.RLIMIT_CPU,(PROFILE["cpu_seconds"],PROFILE["cpu_seconds"]))
    resource.setrlimit(resource.RLIMIT_AS,(PROFILE["memory_bytes"],PROFILE["memory_bytes"]))
    resource.setrlimit(resource.RLIMIT_FSIZE,(PROFILE["max_tsv_bytes"],PROFILE["max_tsv_bytes"]))
    resource.setrlimit(resource.RLIMIT_CORE,(0,0))
class TesseractLocal:
    def recognize(self,png):
        if type(png)!=bytes or not 1<=len(png)<=PROFILE["max_ocr_png_bytes"]:fail("OCR_INPUT_LIMIT")
        _check()
        try:
            with TemporaryDirectory(prefix="emi-ocr-c0-") as tmp:
                d=Path(tmp)
                env={"PATH":"/usr/bin:/bin","HOME":tmp,"TMPDIR":tmp,"LC_ALL":"C","OMP_THREAD_LIMIT":"1",
                     "TESSDATA_PREFIX":str(MODEL.parent)}
                args=[str(BINARY),"stdin","stdout","-l",ENGINE["language"],"--oem","1","--psm",str(ENGINE["psm"]),
                      "--dpi",str(ENGINE["dpi_hint"]),"tsv"]
                with (d/"out.tsv").open("w+b") as out,(d/"err.txt").open("w+b") as err:
                    result=run(args,input=png,stdout=out,stderr=err,timeout=PROFILE["timeout_seconds"],env=env,cwd=tmp,
                               check=False,preexec_fn=_child_limits)
                    if result.returncode!=0:fail("OCR_ENGINE_FAILED")
                    out.seek(0);data=out.read(PROFILE["max_tsv_bytes"]+1)
                    if len(data)>PROFILE["max_tsv_bytes"]:fail("OCR_OUTPUT_LIMIT")
                    return data
        except TimeoutExpired:fail("OCR_ENGINE_TIMEOUT")
        except (OSError,RuntimeError,SubprocessError):fail("OCR_ENGINE_FAILED")
class Disabled:
    def recognize(self,png):fail("OCR_ENGINE_UNAVAILABLE")

def resolve(name):
    if name==ENGINE_ID:return TesseractLocal()
    if name=="DISABLED":return Disabled()
    fail("OCR_ADAPTER_UNKNOWN")
