"""Schema-3 persistence helpers; complete deterministic replay of synthetic monitor cycles."""
import json
from . import monitor as m
from .contracts import digest, canonical_bytes

MONITOR_DDL=(
"""CREATE TABLE monitor_meta (id INTEGER PRIMARY KEY CHECK(id=1), registry_hash TEXT NOT NULL CHECK(length(registry_hash)=64)) STRICT""",
"""CREATE TABLE monitor_cycles (seq INTEGER PRIMARY KEY CHECK(seq>0), cycle_id TEXT NOT NULL UNIQUE, request TEXT NOT NULL CHECK(json_valid(request)), request_hash TEXT NOT NULL CHECK(length(request_hash)=64), receipt TEXT NOT NULL CHECK(json_valid(receipt)), receipt_hash TEXT NOT NULL CHECK(length(receipt_hash)=64)) STRICT""",
"""CREATE TABLE monitor_events (event_id TEXT PRIMARY KEY CHECK(length(event_id)=64), cycle_id TEXT NOT NULL REFERENCES monitor_cycles(cycle_id), ordinal INTEGER NOT NULL CHECK(ordinal>=0), source_id TEXT NOT NULL, mode TEXT NOT NULL CHECK(mode IN ('HEAD','INDEX')), payload TEXT NOT NULL CHECK(json_valid(payload) AND json_extract(payload,'$.synthetic') IS 1 AND json_extract(payload,'$.classification') IS 'C0' AND json_type(payload,'$.canApply') IS 'false'), UNIQUE(cycle_id,ordinal), UNIQUE(cycle_id,source_id,mode)) STRICT""",
"""CREATE TABLE monitor_state (source_id TEXT NOT NULL, mode TEXT NOT NULL CHECK(mode IN ('HEAD','INDEX')), payload TEXT NOT NULL CHECK(json_valid(payload)), payload_hash TEXT NOT NULL CHECK(length(payload_hash)=64), PRIMARY KEY(source_id,mode)) STRICT""",
)
def encode(x):return canonical_bytes(x).decode("ascii")
def registry_hash():
    return digest({"version":"C0/1","sources":m.SOURCES,"head":m.HEAD_CASES,"index":m.INDEX_CASES,"common":m.COMMON,"cadence":m.MIN_INTERVAL_SECONDS})
def require(condition):
    if not condition:raise ValueError("MONITOR_INTEGRITY")
def receipt(req,events,skipped):
    return {"schema":"emi-monitor-receipt.c0/1","cycle_id":req["cycle_id"],"event_ids":[e["event_id"] for e in events],"skipped":skipped,
            "simulated_attempts":len(events),"network_requests":0,"synthetic":True,"classification":"C0","canApply":False,
            "scientific_approval":False,"publicReleaseAuthorized":False}
def state_rows(states):
    return [(source,mode,encode(state),digest(state)) for (source,mode),state in sorted(states.items())]
def event_rows(req,events):
    return [(e["event_id"],req["cycle_id"],ordinal,e["source_id"],e["mode"],encode(e)) for ordinal,e in enumerate(events)]
def verify_monitor(db):
    require(db.execute("SELECT * FROM monitor_meta").fetchall()==[(1,registry_hash())])
    states={}; count=0; last_stamp=None
    cycles=db.execute("SELECT * FROM monitor_cycles ORDER BY seq").fetchall()
    require(len(cycles)<=m.MAX_CYCLES)
    for expected,(seq,cycle_id,request,rh,stored,sh) in enumerate(cycles,1):
        req=json.loads(request)
        normalized=m.intent(cycle_id,req["checked_at"],req["sources"],req["allow_index"],req["cases"])
        require(seq==expected and req==normalized and encode(req)==request and digest(req)==rh)
        require(last_stamp is None or req["checked_at"]>=last_stamp)
        last_stamp=req["checked_at"]
        events,skipped=m.project(req,states)
        count+=len(events);require(count<=m.MAX_EVENTS)
        rec=receipt(req,events,skipped)
        require(stored==encode(rec) and sh==digest(rec))
        require(db.execute("SELECT * FROM monitor_events WHERE cycle_id=? ORDER BY ordinal",(cycle_id,)).fetchall()==event_rows(req,events))
    require(db.execute("SELECT count(*) FROM monitor_events").fetchone()==(count,))
    require(db.execute("SELECT * FROM monitor_state ORDER BY source_id,mode").fetchall()==state_rows(states))
    return {"cycles":len(cycles),"events":count,"states":len(states),"last_stamp":last_stamp}

