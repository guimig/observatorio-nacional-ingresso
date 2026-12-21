"""Append-only identity catalogue: verified fixture fingerprint vs observation provenance."""
import json
from .contracts import digest,canonical_bytes
from . import document_identity as ident

IDENTITY_DDL=(
"""CREATE TABLE identity_meta (id INTEGER PRIMARY KEY CHECK(id=1), registry_hash TEXT NOT NULL CHECK(length(registry_hash)=64), head_seq INTEGER NOT NULL CHECK(head_seq>=0), head_hash TEXT NOT NULL CHECK(length(head_hash)=64)) STRICT""",
"""CREATE TABLE identity_blobs (sha256 TEXT PRIMARY KEY CHECK(length(sha256)=64), size_bytes INTEGER NOT NULL CHECK(size_bytes>=0)) STRICT""",
"""CREATE TABLE identity_observations (seq INTEGER PRIMARY KEY CHECK(seq>0), observation_id TEXT NOT NULL UNIQUE, sha256 TEXT NOT NULL REFERENCES identity_blobs(sha256), source_key TEXT NOT NULL, logical_key TEXT, request TEXT NOT NULL CHECK(json_valid(request) AND json_extract(request,'$.synthetic') IS 1 AND json_extract(request,'$.classification') IS 'C0' AND json_type(request,'$.canApply') IS 'false'), request_hash TEXT NOT NULL CHECK(length(request_hash)=64), result TEXT NOT NULL CHECK(json_valid(result) AND json_type(result,'$.canApply') IS 'false'), result_hash TEXT NOT NULL CHECK(length(result_hash)=64)) STRICT""",
"CREATE INDEX identity_source ON identity_observations(source_key)",
"CREATE INDEX identity_logical ON identity_observations(logical_key)",
"CREATE INDEX identity_binary ON identity_observations(sha256)",
)
def encode(x):return canonical_bytes(x).decode("ascii")
def require(condition):
    if not condition:raise ValueError("IDENTITY_INTEGRITY")
def row(seq,req,out):
    return (seq,req["observation_id"],out["sha256"],out["source_key"],out["logical_key"],encode(req),digest(req),encode(out),digest(out))
def initial_head():return digest({"contract":"emi-document-identity.c0/1","registry_hash":ident.registry_hash()})
def next_head(head,stored):return digest([head,stored[0],stored[6],stored[8]])
def verify_identity(db):
    head=initial_head()
    rows=db.execute("SELECT * FROM identity_observations ORDER BY seq").fetchall()
    require(len(rows)<=ident.MAX_OBSERVATIONS)
    previous=[];blobs={}
    for seq,stored in enumerate(rows,1):
        req=json.loads(stored[5])
        normalized=ident.request(req["observation_id"],req["source"],req["case"],req["logical"],req["observed_at"])
        require(req==normalized)
        out=ident.project(normalized,previous)
        require(stored==row(seq,normalized,out))
        old=blobs.setdefault(out["sha256"],out["size_bytes"])
        require(old==out["size_bytes"])
        previous.append(out)
        head=next_head(head,stored)
    require(db.execute("SELECT * FROM identity_meta").fetchall()==[(1,ident.registry_hash(),len(rows),head)])
    require(db.execute("SELECT * FROM identity_blobs ORDER BY sha256").fetchall()==sorted(blobs.items()))
    return {"observations":len(rows),"unique_binary":len(blobs),"routes":len({x["source_key"] for x in previous}),
            "complete_logical_keys":len({x["logical_key"] for x in previous if x["logical_key"] is not None})}
