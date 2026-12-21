"""Schema 5: event-sourced local relations and review with replayable integrity."""
import json
from .contracts import digest,canonical_bytes
from . import document_relations as r
RELATION_DDL=(
"""CREATE TABLE relation_meta (id INTEGER PRIMARY KEY CHECK(id=1), registry_hash TEXT NOT NULL CHECK(length(registry_hash)=64), head_seq INTEGER NOT NULL CHECK(head_seq>=0), head_hash TEXT NOT NULL CHECK(length(head_hash)=64)) STRICT""",
"""CREATE TABLE relation_candidates (relation_id TEXT PRIMARY KEY, origin TEXT NOT NULL REFERENCES identity_observations(observation_id), destination TEXT NOT NULL REFERENCES identity_observations(observation_id), CHECK(origin<>destination)) STRICT""",
"""CREATE TABLE relation_events (seq INTEGER PRIMARY KEY CHECK(seq>0), event_id TEXT NOT NULL UNIQUE, relation_id TEXT NOT NULL REFERENCES relation_candidates(relation_id), action TEXT NOT NULL CHECK(action IN ('PROPOSE','REVIEW')), request TEXT NOT NULL CHECK(json_valid(request) AND json_extract(request,'$.synthetic') IS 1 AND json_type(request,'$.canApply') IS 'false'), request_hash TEXT NOT NULL CHECK(length(request_hash)=64), result TEXT NOT NULL CHECK(json_valid(result) AND json_type(result,'$.canApply') IS 'false'), result_hash TEXT NOT NULL CHECK(length(result_hash)=64)) STRICT""",
"CREATE INDEX relation_events_candidate ON relation_events(relation_id,seq)",
)
def encode(x):return canonical_bytes(x).decode("ascii")
def initial_head():return digest({"contract":"emi-document-relation-event.c0/1","registry":r.registry_hash()})
def next_head(head,stored):return digest([head,stored[0],stored[5],stored[7]])
def row(seq,req,out):return (seq,req["event_id"],out["relation_id"],req["action"],encode(req),digest(req),encode(out),digest(out))
def observations(db):
    return {i:(json.loads(q),json.loads(o)) for i,q,o in db.execute("SELECT observation_id,request,result FROM identity_observations")}
def replay(db):
    obs=observations(db); relations={}; head=initial_head()
    rows=db.execute("SELECT * FROM relation_events ORDER BY seq").fetchall()
    r.require(len(rows)<=r.MAX_EVENTS,"REL_LIMIT")
    for seq,stored in enumerate(rows,1):
        req=json.loads(stored[4]); normalized=r.normalize(req)
        r.require(req==normalized,"REL_REQUEST_INTEGRITY")
        out=r.project(normalized,obs,relations)
        r.require(stored==row(seq,normalized,out),"REL_EVENT_INTEGRITY")
        head=next_head(head,stored)
    expected=sorted((i,v["request"]["origin"],v["request"]["destination"]) for i,v in relations.items())
    r.require(db.execute("SELECT * FROM relation_candidates ORDER BY relation_id").fetchall()==expected,"REL_CANDIDATE_INTEGRITY")
    r.require(db.execute("SELECT * FROM relation_meta").fetchall()==[(1,r.registry_hash(),len(rows),head)],"REL_HEAD_INTEGRITY")
    return relations,rows
