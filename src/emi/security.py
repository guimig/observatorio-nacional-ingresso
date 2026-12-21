"""Fail-closed input boundary for C0 fixtures; not a general DLP sandbox."""
import json
import math
import re
from pathlib import Path
MAX_BYTES=150_000
MAX_DEPTH=16
MAX_NODES=10_000
class ContractError(ValueError): pass
def reject_constant(_): raise ContractError("NON_FINITE")
def unique_pairs(pairs):
    result={}
    for k,v in pairs:
        if k in result: raise ContractError("DUPLICATE_JSON_KEY")
        result[k]=v
    return result
def walk(value, depth=0, budget=None):
    if budget is None: budget=[MAX_NODES]
    budget[0]-=1
    if budget[0]<0 or depth>MAX_DEPTH: raise ContractError("INPUT_LIMIT")
    if isinstance(value,dict):
        for k,v in value.items():
            if not isinstance(k,str): raise ContractError("KEY_TYPE")
            walk(k,depth+1,budget);walk(v,depth+1,budget)
    elif isinstance(value,list):
        for v in value: walk(v,depth+1,budget)
    elif isinstance(value,str):
        if len(value)>4096 or any(ord(c)<32 or 127<=ord(c)<=159 for c in value): raise ContractError("TEXT_LIMIT_OR_CONTROL")
        if value != "-" and value.lstrip().startswith(("=","+","-","@")): raise ContractError("FORMULA_LIKE_TEXT")
        if re.search(r"(?i)(bearer\s+|-----BEGIN .*PRIVATE KEY-----|[a-z0-9._%+-]+@[a-z0-9.-]+\.[a-z]{2,}|\b\d{3}\.\d{3}\.\d{3}-\d{2}\b|\b\d{11}\b)",value): raise ContractError("SENSITIVE_PATTERN")
    elif isinstance(value,float) and not math.isfinite(value): raise ContractError("NON_FINITE")
    elif value is not None and type(value) not in (bool,int,float): raise ContractError("VALUE_TYPE")
def load_fixture(path, root):
    root=Path(root).resolve()
    candidate=Path(path)
    if candidate.is_symlink(): raise ContractError("UNSAFE_PATH")
    candidate=candidate.resolve()
    if not candidate.is_relative_to(root) or candidate.suffix!=".json" or not candidate.is_file(): raise ContractError("UNSAFE_PATH")
    with candidate.open("rb") as stream: raw=stream.read(MAX_BYTES+1)
    if len(raw)>MAX_BYTES: raise ContractError("INPUT_LIMIT")
    try: data=json.loads(raw.decode("utf-8"),object_pairs_hook=unique_pairs,parse_constant=reject_constant)
    except (UnicodeError, json.JSONDecodeError, RecursionError) as exc: raise ContractError("INVALID_JSON") from exc
    walk(data)
    return data
