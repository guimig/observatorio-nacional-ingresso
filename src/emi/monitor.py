"""Synthetic-only adaptation of TMO-008 monitor.py (IMP-009).
No network imports, no live source registry, no external transport injection.
"""
import re
import unicodedata
from datetime import datetime
from html.parser import HTMLParser
from urllib.parse import urlsplit, urljoin, unquote
from .contracts import digest

SOURCES = {
    "MON-SYN-HEAD": {"url":"https://example.invalid/head","mode":"HEAD"},
    "MON-SYN-INDEX": {"url":"https://example.invalid/index","mode":"INDEX"},
}
APPROVED_INDEXES = {SOURCES["MON-SYN-INDEX"]["url"]}
MAX_BYTES = 512*1024
MAX_SOURCES = 20
MAX_EVENTS = 2000
MAX_CYCLES = 2000
MIN_INTERVAL_SECONDS = 6*3600
def folded(s): return ''.join(c for c in unicodedata.normalize('NFKD', s.lower()) if not unicodedata.combining(c))
class Links(HTMLParser):
    def __init__(self): super().__init__(convert_charrefs=True); self.anchor=None; self.rows=[]; self.ignored=0
    def handle_starttag(self,tag,attrs):
        if tag=='a': self.anchor=[dict(attrs).get('href',''),'']
    def handle_data(self,data):
        if self.anchor is not None and len(self.anchor[1])<2048: self.anchor[1]+=data[:2048]
    def handle_endtag(self,tag):
        if tag=='a' and self.anchor is not None:
            if len(self.rows)>=10000: raise ValueError('too many links')
            self.rows.append(self.anchor); self.anchor=None

# Only a positive document-category signal; privacy-deny overrides it.
# We never retain a raw link, link text, document content or name.
DENY=re.compile(r'\b(lista|listagem|nominal|nominais|inscritos|candidatos|classificados|aprovados|convocados|resultado|homologacao|heteroidentificacao|cpf|rg|inscricao|inscricoes)\b')
KINDS=[('RETIFICACAO',re.compile(r'\b(retificacao|retificado|retifica|errata)\b')),('CONCORRENCIA',re.compile(r'\b(concorrencia|demanda|candidato.vaga)\b')),('CRONOGRAMA',re.compile(r'\bcronograma\b')),('EDITAL',re.compile(r'\bedital\b')),('AVISO',re.compile(r'\b(aviso|comunicado)\b'))]

def index_projection(html,base):
    if base not in APPROVED_INDEXES: raise ValueError('index not reviewed')
    p=Links(); p.feed(html); p.close(); accepted=set(); rejected=0
    for href,label in p.rows:
        if not href: continue
        target=urljoin(base,href); u=urlsplit(target)
        path=unquote(u.path)
        if '%' in path or '\\' in path or any(part in ('.','..') for part in path.split('/')) or re.search(r'%2f|%5c',u.path,re.I):
            rejected+=1; continue
        if u.scheme!='https' or u.hostname!=urlsplit(base).hostname or u.username or u.password or u.port not in (None,443) or u.query or u.fragment or not u.path.startswith('/media/') or not u.path.lower().endswith('.pdf'):
            rejected+=1; continue
        # Include both title and path in category screen. No raw metadata leaves memory.
        hint=folded(unquote(u.path)+' '+label).replace('_',' ').replace('-',' ').replace('%',' ')
        if DENY.search(hint): rejected+=1; continue
        kind=next((k for k,pattern in KINDS if pattern.search(hint)),None)
        if kind is None: rejected+=1; continue
        accepted.add((kind,digest([target, ' '.join(label.split())])))
    candidates=[{'kind':k,'token':h} for k,h in sorted(accepted)]
    return {'fingerprint':digest(candidates),'count':len(candidates),'candidates':candidates,'filtered_links':rejected}

# Closed catalogue: the operational API accepts symbolic fixture IDs only.
HEAD_CASES = ("HEAD_A","HEAD_B","HEAD_MODIFIED","HEAD_NO_VALIDATOR")
INDEX_CASES = ("INDEX_A","INDEX_B","INDEX_DUPLICATE","INDEX_EMPTY","INDEX_DENIED",
               "INDEX_EXTERNAL","INDEX_PATH","INDEX_MIME","INDEX_ENCODING",
               "INDEX_SIZE_HEADER","INDEX_SIZE_BODY","INDEX_DECODE","INDEX_PARSE")
COMMON = ("HTTP_404","HTTP_429","HTTP_503","REDIRECT","NETWORK_ERROR")
def parse_stamp(value):
    if type(value) is not str or not re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\+00:00",value):
        raise ValueError("MON_TIMESTAMP")
    return datetime.fromisoformat(value)

def intent(cycle,stamp,ids,allow_index,cases):
    if type(cycle) is not str or not re.fullmatch(r"SYN-CYCLE-[A-Z0-9-]{1,40}",cycle): raise ValueError("MON_CYCLE_ID")
    parse_stamp(stamp)
    if type(allow_index) is not bool or type(ids) is not list or not 1<=len(ids)<=MAX_SOURCES or any(type(i) is not str or i not in SOURCES for i in ids) or len(set(ids))!=len(ids): raise ValueError("MON_SOURCES")
    if type(cases) is not dict or set(cases)!=set(ids): raise ValueError("MON_CASES")
    for i in ids:
        mode=mode_for(i,allow_index)
        if type(cases[i]) is not str or cases[i] not in COMMON+(INDEX_CASES if mode=="INDEX" else HEAD_CASES):
            raise ValueError("MON_CASES")
    return {"cycle_id":cycle,"checked_at":stamp,"sources":list(ids),"allow_index":allow_index,"cases":dict(cases),"synthetic":True,"classification":"C0","canApply":False}

def mode_for(source,allow_index):
    return "INDEX" if allow_index and SOURCES[source]["mode"]=="INDEX" else "HEAD"

def due(prior,stamp):
    if not prior:return True
    seconds=(parse_stamp(stamp)-parse_stamp(prior["last_attempt"])).total_seconds()
    if seconds<0:raise ValueError("MON_CLOCK_ROLLBACK")
    return seconds>=MIN_INTERVAL_SECONDS

def simulated_response(case):
    # No open(), sockets, URL fetching, attachment retrieval, dynamic callbacks or retries.
    if case.startswith("HTTP_"):return {"status":int(case[5:]),"headers":{},"body":b""}
    if case=="NETWORK_ERROR":return {"error":True}
    if case=="REDIRECT":return {"status":302,"headers":{},"body":b""}
    headers={};body=b""
    if case in HEAD_CASES:
        headers={"Content-Length":"100"}
        if case in ("HEAD_A","HEAD_B"):headers["ETag"]='"synthetic-'+case[-1]+'"'
        if case=="HEAD_MODIFIED":headers["Last-Modified"]="Mon, 01 Jan 2024 00:00:00 GMT"
    else:
        headers={"Content-Type":"text/html","Content-Encoding":"identity"}
        a='<a href="/media/edital-a.pdf">Edital ficticio A</a>'
        bodies={"INDEX_A":a,"INDEX_B":a+'<a href="/media/errata.pdf">Errata ficticia</a>',
            "INDEX_DUPLICATE":a+a,"INDEX_EMPTY":"<p>Indice ficticio vazio</p>",
            "INDEX_DENIED":'<a href="/media/edital-lista-nominal.pdf">Marcador proibido ficticio</a>',
            "INDEX_EXTERNAL":'<a href="https://other.invalid/media/edital.pdf">Edital ficticio</a>',
            "INDEX_PATH":'<a href="/media/%2e%2e/edital.pdf">Edital ficticio</a>'}
        body=bodies.get(case,a).encode()
        if case=="INDEX_MIME":headers["Content-Type"]="application/pdf"
        if case=="INDEX_ENCODING":headers["Content-Encoding"]="gzip"
        if case=="INDEX_SIZE_HEADER":headers["Content-Length"]=str(MAX_BYTES+1)
        if case=="INDEX_SIZE_BODY":body=b"x"*(MAX_BYTES+1)
        if case=="INDEX_DECODE":body=b"\xff"
        if case=="INDEX_PARSE":body=b'<a href="https://[bad">Edital</a>'
    return {"status":200,"headers":headers,"body":body}

def observe(source,mode,case):
    response=simulated_response(case)
    if response.get("error"):return {"outcome":"NETWORK_ERROR"}
    status=response["status"]; hdr=response["headers"]
    if 300<=status<400:return {"outcome":"REDIRECT_BLOCKED","http_status":status}
    if status!=200:return {"outcome":"HTTP_ERROR","http_status":status}
    if mode=="HEAD":
        fields={k:hdr[k] for k in ("ETag","Last-Modified","Content-Length") if hdr.get(k)}
        usable=any(k in fields for k in ("ETag","Last-Modified"))
        return {"outcome":"OBSERVED" if usable else "NO_VALIDATOR","fingerprint":digest(fields) if usable else None,"validators":sorted(fields)}
    if hdr.get("Content-Type")!="text/html" or hdr.get("Content-Encoding","identity")!="identity":return {"outcome":"CONTENT_BLOCKED"}
    length=hdr.get("Content-Length")
    if length and (not length.isdecimal() or int(length)>MAX_BYTES):return {"outcome":"TOO_LARGE"}
    if len(response["body"])>MAX_BYTES:return {"outcome":"TOO_LARGE"}
    try: p=index_projection(response["body"].decode("utf-8",errors="strict"),SOURCES[source]["url"])
    except (ValueError,UnicodeError,LookupError):return {"outcome":"PARSE_ERROR"}
    # Candidate tokens are transient; only the aggregate fingerprint/count survive.
    return {"outcome":"OBSERVED" if p["count"] else "NO_SAFE_CANDIDATE","fingerprint":p["fingerprint"] if p["count"] else None,"candidate_count":p["count"],"filtered_links":p["filtered_links"]}

def transition(source,mode,stamp,prior,result):
    last=prior.get("last_good")
    fp=result.get("fingerprint")
    status=result["outcome"]
    if status=="OBSERVED":
        status="BASELINE" if last is None else "UNCHANGED" if last==fp else "CHANGE_CANDIDATE"
    event={"schema":"emi-monitor-event.c0/1","source_id":source,"mode":mode,"checked_at":stamp,
           "event":status,"fingerprint":fp,"prior_fingerprint":last,"candidate_count":result.get("candidate_count"),
           "review_required":status in ("BASELINE","CHANGE_CANDIDATE"),"synthetic":True,"classification":"C0",
           "canApply":False,"scientific_approval":False,"publicReleaseAuthorized":False}
    for k in ("validators","http_status","filtered_links"):
        if k in result:event[k]=result[k]
    event["event_id"]=digest(event)
    return event,{"last_good":fp if result["outcome"]=="OBSERVED" else last,"last_attempt":stamp,"last_outcome":status}

def project(request,states):
    events=[];skipped=[]
    for source in request["sources"]:
        mode=mode_for(source,request["allow_index"])
        key=(source,mode);prior=states.get(key,{})
        if not due(prior,request["checked_at"]):skipped.append(source);continue
        result=observe(source,mode,request["cases"][source])
        event,state=transition(source,mode,request["checked_at"],prior,result)
        events.append(event);states[key]=state
    return events,skipped
