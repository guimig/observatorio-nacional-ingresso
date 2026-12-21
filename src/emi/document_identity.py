"""IMP-010: C0 identity only, no collection, semantic relations or scientific mutation."""
import hashlib
import re
from datetime import date,datetime
from urllib.parse import urlsplit
from .contracts import digest
from .security import walk

MAX_OBSERVATIONS=1000
MAX_BYTES=25*1024*1024  # F04 ceiling; closed fixture bodies are tiny.
MEDIA=("application/pdf","text/html","text/csv","application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
# Symbolic synthetic byte fixtures only, not a PDF reader or a real document extractor.
CASES={
 "PDF_A":("application/pdf",b"%PDF-SYNTHETIC-A\n"),
 "PDF_B":("application/pdf",b"%PDF-SYNTHETIC-B\n"),
 "PDF_A_REENCODED":("application/pdf",b"%PDF-SYNTHETIC-A\r\n"),
 "HTML_A":("text/html",b"<p>SYNTHETIC A</p>"),
 "CSV_A":("text/csv",b"synthetic,value\nA,1\n"),
 "XLSX_A":(MEDIA[3],b"PK-SYNTHETIC-A"),
}
GUARDS={"synthetic":True,"classification":"C0","canApply":False,"scientific_approval":False,"publicReleaseAuthorized":False}
FIELDS=("institution","act_type","act_number","act_year","version","scope","temporal")
ACT_TYPES=("EDITAL","RETIFICACAO","PPC","OUTRO")
def fail(code):raise ValueError(code)
def syn(value):
    return type(value) is str and re.fullmatch(r"SYN-[A-Z0-9][A-Z0-9-]{0,63}",value) is not None
def source_key(value):
    # No query stripping, path rewriting, inferred redirects, percent decoding or DNS.
    if type(value) is not str or not re.fullmatch(r"(?i:https://(?:mirror\.)?example\.invalid)(?::443)?/[A-Za-z0-9_/-]{1,100}",value):
        fail("IDENTITY_SOURCE")
    u=urlsplit(value)
    if "//" in u.path:fail("IDENTITY_SOURCE")
    return "https://"+u.hostname+u.path
def logical_key(meta):
    if type(meta) is not dict or set(meta)!=set(FIELDS):fail("IDENTITY_LOGICAL_FIELDS")
    for key in ("institution","act_number","version","scope"):
        if meta[key] is not None and not syn(meta[key]):fail("IDENTITY_LOGICAL_VALUE")
    if meta["act_type"] is not None and meta["act_type"] not in ACT_TYPES:fail("IDENTITY_ACT_TYPE")
    year=meta["act_year"]
    if year is not None and (type(year) is not int or not 1900<=year<=2100):fail("IDENTITY_YEAR")
    temporal=meta["temporal"]
    if temporal is not None:
        if type(temporal) is not str or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}",temporal):fail("IDENTITY_TEMPORAL")
        try: date.fromisoformat(temporal)
        except ValueError:fail("IDENTITY_TEMPORAL")
    # Unknown fields never match via a synthetic default or null equality.
    return digest(meta) if all(meta[k] is not None for k in FIELDS) else None

def request(observation_id,source,case,logical,observed_at):
    if not syn(observation_id):fail("IDENTITY_OBSERVATION_ID")
    if type(case) is not str or case not in CASES:fail("IDENTITY_CASE")
    source_key(source);logical_key(logical)
    if type(observed_at) is not str or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}\+00:00",observed_at):fail("IDENTITY_OBSERVED_AT")
    try:datetime.fromisoformat(observed_at)
    except ValueError:fail("IDENTITY_OBSERVED_AT")
    req={"schema":"emi-document-observation.c0/1","observation_id":observation_id,
            "source":source,"observed_at":observed_at,"case":case,"logical":dict(logical),**GUARDS}
    walk(req)
    return req

def project(req,previous):
    media,body=CASES[req["case"]]
    if len(body)>MAX_BYTES:fail("IDENTITY_SIZE")
    sha=hashlib.sha256(body).hexdigest()
    url=source_key(req["source"]);logical=logical_key(req["logical"])
    matches={"same_binary":[],"same_url_same_binary":[],"same_url_changed_binary":[],
             "same_logical_same_binary":[],"same_logical_changed_binary":[],"same_binary_different_logical":[]}
    # Signals are independent, so multiple flags cannot mask a conflict.
    for prior in previous:
        pid=prior["observation_id"]; binary=prior["sha256"]==sha
        same_url=prior["source_key"]==url
        same_logical=logical is not None and prior["logical_key"]==logical
        if binary:matches["same_binary"].append(pid)
        if same_url:matches["same_url_same_binary" if binary else "same_url_changed_binary"].append(pid)
        if same_logical:matches["same_logical_same_binary" if binary else "same_logical_changed_binary"].append(pid)
        if binary and logical is not None and prior["logical_key"] is not None and not same_logical:
            matches["same_binary_different_logical"].append(pid)
    for ids in matches.values():ids.sort()
    flags=[]
    if not matches["same_binary"]:flags.append("NEW_BINARY")
    else:flags.append("BINARY_DUPLICATE")
    if matches["same_url_changed_binary"]:flags.append("POSSIBLE_NEW_VERSION")
    if matches["same_logical_changed_binary"]:flags.append("LOGICAL_CONTENT_CONFLICT")
    if matches["same_binary_different_logical"]:flags.append("BINARY_LOGICAL_DIVERGENCE")
    if logical is None:flags.append("INCOMPLETE_LOGICAL_IDENTITY")
    return {"schema":"emi-document-identity.c0/1","observation_id":req["observation_id"],"sha256":sha,
            "size_bytes":len(body),"media_type":media,"source_key":url,"logical_key":logical,
            "matches":matches,"flags":flags,"review_required":any(f not in ("NEW_BINARY","BINARY_DUPLICATE") for f in flags),
            "network_requests":0,**GUARDS}

def registry_hash():
    return digest({"contract":"emi-document-identity.c0/1","fields":FIELDS,"cases":
        {k:[v[0],hashlib.sha256(v[1]).hexdigest()] for k,v in CASES.items()}})
