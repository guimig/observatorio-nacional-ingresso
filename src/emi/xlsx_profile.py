"""Closed C0 OOXML profile, not a general-purpose Office sandbox."""
from io import BytesIO
from zipfile import ZipFile, ZIP_STORED, ZIP_DEFLATED, BadZipFile
import re
import stat
import struct
from datetime import date
from decimal import Decimal, InvalidOperation
from xml.etree import ElementTree as ET
from .extraction_common import fail, check_literal
from .security import ContractError

PROFILE = {"format":"XLSX","profile_version":"1","max_input_bytes":65536,
           "max_members":16,"max_member_bytes":65536,"max_total_bytes":262144,"max_ratio":100,
           "max_xml_nodes":2500,"max_xml_depth":12,"max_sheets":5,"max_rows":100,
           "max_columns":32,"max_cells":100,"max_merges":20,"max_merge_area":400,
           "max_shared_strings":100,"max_literal":512,"max_envelope_bytes":150000,
           "formula_policy":"BLOCK_DOCUMENT","order":"WORKBOOK_ROW_COLUMN"}
S="http://schemas.openxmlformats.org/spreadsheetml/2006/main"
R="http://schemas.openxmlformats.org/officeDocument/2006/relationships"
P="http://schemas.openxmlformats.org/package/2006/relationships"
C="http://schemas.openxmlformats.org/package/2006/content-types"
M="application/vnd.openxmlformats-officedocument.spreadsheetml."
BASE={"[Content_Types].xml","_rels/.rels","xl/workbook.xml","xl/_rels/workbook.xml.rels"}
SHEET=re.compile(r"xl/worksheets/sheet[1-9][0-9]*[.]xml\Z")
ERRORS={"#NULL!","#DIV/0!","#VALUE!","#REF!","#NAME?","#NUM!","#N/A","#GETTING_DATA"}
def q(ns,name):return "{"+ns+"}"+name
def tag(name):return q(S,name)

def _parts(body):
    if not body.startswith(b"PK\x03\x04"):
        fail("XLSX_ZIP")
    try:
        with ZipFile(BytesIO(body)) as z:
            infos=z.infolist()
            if z.comment or not body.endswith(b"\x00\x00") or len(infos)>PROFILE["max_members"]:
                fail("XLSX_ZIP_LIMIT")
            # Classic EOCD, no appended bytes, multi-disk, ZIP64 or comments.
            e=body[-22:]
            if e[:4]!=b"PK\x05\x06" or any(e[4:8]) or int.from_bytes(e[8:10],"little")!=len(infos) or int.from_bytes(e[10:12],"little")!=len(infos):
                fail("XLSX_ZIP")
            if int.from_bytes(e[12:16],"little")+int.from_bytes(e[16:20],"little")!=len(body)-22:
                fail("XLSX_ZIP")
            names=set();total=0;ranges=[]
            for i in infos:
                n=i.filename
                if n!=i.orig_filename or n in names or not n.isascii() or any(x in {"",".",".."} for x in n.split("/")) or "\\" in n or ":" in n:
                    fail("XLSX_ZIP_PATH")
                names.add(n)
                if i.flag_bits & ~0x800 or i.compress_type not in {ZIP_STORED,ZIP_DEFLATED} or i.extra or i.comment or i.is_dir() or stat.S_IFMT(i.external_attr>>16) not in {0,stat.S_IFREG}:
                    fail("XLSX_ZIP_FEATURE")
                # Check local record against the central directory before decompression.
                offset=i.header_offset
                if not 0<=offset<=len(body)-30:fail("XLSX_ZIP")
                sig,ver,flags,method,tm,dt,crc,cs,us,nl,xl=struct.unpack_from("<4s5H3L2H",body,offset)
                if (sig!=b"PK\x03\x04" or flags!=i.flag_bits or method!=i.compress_type or crc!=i.CRC or
                    cs!=i.compress_size or us!=i.file_size or xl or body[offset+30:offset+30+nl]!=n.encode("ascii")):
                    fail("XLSX_ZIP")
                end=offset+30+nl+cs
                if end>int.from_bytes(e[16:20],"little"):fail("XLSX_ZIP")
                ranges.append((offset,end))
                low=n.lower()
                if "vba" in low or "macrosheet" in low or "activex" in low:
                    fail("XLSX_MACRO")
                if "externallink" in low or "connections" in low or "querytable" in low or "hyperlink" in low:
                    fail("XLSX_EXTERNAL")
                total+=i.file_size
                if i.file_size>PROFILE["max_member_bytes"] or total>PROFILE["max_total_bytes"] or i.file_size>max(i.compress_size,1)*PROFILE["max_ratio"]:
                    fail("XLSX_ZIP_LIMIT")
                if n not in BASE and n!="xl/sharedStrings.xml" and not SHEET.fullmatch(n):
                    fail("XLSX_PART_UNSUPPORTED")
            prev=0
            for start,end in sorted(ranges):
                if start!=prev or end<=start:fail("XLSX_ZIP")
                prev=end
            if prev!=int.from_bytes(e[16:20],"little"):fail("XLSX_ZIP")
            if not BASE<=names:fail("XLSX_PART_MISSING")
            parts={}
            for i in infos:
                with z.open(i) as f:
                    b=f.read(PROFILE["max_member_bytes"]+1)
                    if len(b)!=i.file_size or len(b)>PROFILE["max_member_bytes"] or f.read(1):
                        fail("XLSX_ZIP_LIMIT")
                parts[i.filename]=b
            return parts
    except ContractError:raise
    except (BadZipFile,RuntimeError,ValueError,OverflowError,OSError,NotImplementedError,EOFError):
        fail("XLSX_ZIP")
    except Exception:
        fail("XLSX_ZIP")

def _xml(data):
    try:
        s=data.decode("utf-8-sig",errors="strict")
        if "\x00" in s or "<!" in s or re.search(r"<\?(?!xml\s)",s) or re.search(r"<\?xml[^?]*encoding\s*=\s*['\"](?!utf-8['\"])",s,re.I):
            fail("XLSX_XML_UNSAFE")
        root=ET.fromstring(s)
        stack=[(root,1)];count=0
        while stack:
            n,d=stack.pop();count+=1
            if count>PROFILE["max_xml_nodes"] or d>PROFILE["max_xml_depth"]:
                fail("XLSX_XML_LIMIT")
            local=n.tag.rsplit("}",1)[-1].lower()
            if local=="f" or local in {"definedname","definednames","calcchain","formula","formula1","formula2"}:
                fail("XLSX_FORMULA")
            if local in {"hyperlink","hyperlinks","externalreference","externalreferences","externalbook","oleobjects","oleobject"}:
                fail("XLSX_EXTERNAL")
            stack.extend((x,d+1) for x in n)
        return root
    except ContractError:raise
    except (UnicodeError,ET.ParseError,ValueError,RecursionError):
        fail("XLSX_XML")
def _shape(n,expected,attrs=(),children=()):
    if n.tag!=expected or set(n.attrib)-set(attrs) or any(x.tag not in children for x in n) or (n.text or "").strip() or any((x.tail or "").strip() for x in n):
        fail("XLSX_XML_PROFILE")
def _leaf(n,expected,attrs=()):
    if n.tag!=expected or set(n.attrib)-set(attrs) or len(n):
        fail("XLSX_XML_PROFILE")
    return n.text or ""
def _one(n,t,required=True):
    l=n.findall(t)
    if len(l)>1 or (required and len(l)!=1):fail("XLSX_XML_PROFILE")
    return l[0] if l else None
def _uint(s):
    if type(s)!=str or not re.fullmatch(r"0|[1-9][0-9]{0,8}",s):
        fail("XLSX_INDEX")
    return int(s)
def _rels(root,rootrel=False):
    names=set();targets=set();out={}
    _shape(root,q(P,"Relationships"),children=(q(P,"Relationship"),))
    for n in root:
        if "TargetMode" in n.attrib and n.attrib["TargetMode"]!="Internal":
            fail("XLSX_EXTERNAL")
        _shape(n,q(P,"Relationship"),("Id","Type","Target","TargetMode"))
        i,t,target=(n.get(k) for k in ("Id","Type","Target"))
        if not i or not re.fullmatch(r"rId[1-9][0-9]*",i) or i in names or target in targets:
            fail("XLSX_RELATION")
        names.add(i);targets.add(target)
        if rootrel:
            if t!=R+"/officeDocument" or target!="xl/workbook.xml":fail("XLSX_RELATION")
            out[i]=target
        elif t==R+"/worksheet" and isinstance(target,str) and SHEET.fullmatch("xl/"+target):
            out[i]="xl/"+target
        elif t==R+"/sharedStrings" and target=="sharedStrings.xml":
            out[i]="xl/"+target
        else:fail("XLSX_RELATION")
    if rootrel and len(out)!=1:fail("XLSX_RELATION")
    return out

def _types(root,parts):
    _shape(root,q(C,"Types"),children=(q(C,"Default"),q(C,"Override")))
    defaults={};overrides={}
    for n in root:
        typ=n.get("ContentType","")
        if "macroenabled" in typ.lower() or "vba" in typ.lower():fail("XLSX_MACRO")
        if "externallink" in typ.lower():fail("XLSX_EXTERNAL")
        if n.tag==q(C,"Default"):
            _shape(n,q(C,"Default"),("Extension","ContentType"))
            key=n.get("Extension")
            if key in defaults:fail("XLSX_CONTENT_TYPE")
            defaults[key]=typ
        else:
            _shape(n,q(C,"Override"),("PartName","ContentType"))
            key=n.get("PartName","")
            if not key.startswith("/") or key[1:] in overrides:fail("XLSX_CONTENT_TYPE")
            overrides[key[1:]]=typ
    expected={"xl/workbook.xml":M+"sheet.main+xml"}
    expected.update({n:M+"worksheet+xml" for n in parts if SHEET.fullmatch(n)})
    if "xl/sharedStrings.xml" in parts:expected["xl/sharedStrings.xml"]=M+"sharedStrings+xml"
    if defaults!={"rels":"application/vnd.openxmlformats-package.relationships+xml","xml":"application/xml"} or overrides!=expected:
        fail("XLSX_CONTENT_TYPE")

def _coord(s):
    if type(s)!=str or not (m:=re.fullmatch(r"([A-Z]{1,3})([1-9][0-9]{0,6})",s)):
        fail("XLSX_ADDRESS")
    col=0
    for x in m[1]:col=col*26+ord(x)-64
    row=int(m[2])
    if row>PROFILE["max_rows"] or col>PROFILE["max_columns"]:fail("XLSX_GRID_LIMIT")
    return row,col

def _range(s):
    if type(s)!=str or len(s.split(":"))!=2:fail("XLSX_MERGE")
    a,b=s.split(":"); (r,c),(rr,cc)=_coord(a),_coord(b)
    if r>rr or c>cc or (r,c)==(rr,cc) or (rr-r+1)*(cc-c+1)>PROFILE["max_merge_area"]:
        fail("XLSX_MERGE")
    return a,b,(r,c,rr,cc)
def _string(container,t):
    _shape(container,t,children=(tag("t"),))
    n=_one(container,tag("t"))
    val=_leaf(n,tag("t"),(q("http://www.w3.org/XML/1998/namespace","space"),))
    if n.attrib and n.get(q("http://www.w3.org/XML/1998/namespace","space"))!="preserve":fail("XLSX_XML_PROFILE")
    check_literal(val)
    return val
def _shared(root):
    _shape(root,tag("sst"),("count","uniqueCount"),(tag("si"),))
    if len(root)>PROFILE["max_shared_strings"]:fail("XLSX_SHARED_LIMIT")
    if "uniqueCount" in root.attrib and _uint(root.get("uniqueCount"))!=len(root):fail("XLSX_SHARED")
    count=_uint(root.get("count")) if "count" in root.attrib else None
    return [_string(n,tag("si")) for n in root],count
def _cell(n,shared):
    _shape(n,tag("c"),("r","t"),(tag("v"),tag("is")))
    t=n.get("t","n")
    v=_one(n,tag("v"),False);i=_one(n,tag("is"),False)
    if t=="inlineStr":
        if v is not None or i is None:fail("XLSX_CELL_TYPE")
        return "TEXT",_string(i,tag("is")),None
    if i is not None:fail("XLSX_CELL_TYPE")
    if t=="str":fail("XLSX_FORMULA")
    if t not in {"n","s","b","e","d"}:fail("XLSX_CELL_TYPE")
    if v is None:
        if t!="n":fail("XLSX_CELL_TYPE")
        return "BLANK",None,None
    raw=_leaf(v,tag("v"))
    if t=="n":
        if raw=="":return "BLANK",None,None
        # Signed numeric lexeme is explicitly structured, never a formula-like string.
        if len(raw)>PROFILE["max_literal"] or not re.fullmatch(r"[+-]?(?:[0-9]+(?:[.][0-9]*)?|[.][0-9]+)(?:[eE][+-]?[0-9]{1,3})?",raw):
            fail("XLSX_NUMBER")
        try:
            if not Decimal(raw).is_finite():fail("XLSX_NUMBER")
        except InvalidOperation:fail("XLSX_NUMBER")
        return "NUMBER",{"sign":"MINUS" if raw[0]=="-" else "PLUS" if raw[0]=="+" else "NONE",
                          "magnitude":raw[1:] if raw[0] in "+-" else raw},None
    if t=="s":
        idx=_uint(raw)
        if idx>=len(shared):fail("XLSX_SHARED")
        return "TEXT",shared[idx],idx
    if t=="b":
        if raw not in {"0","1"}:fail("XLSX_CELL_TYPE")
        return "BOOLEAN",raw,None
    if t=="e":
        if raw not in ERRORS:fail("XLSX_CELL_TYPE")
        return "ERROR",raw,None
    if t=="d":
        if not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}",raw):fail("XLSX_DATE")
        try:date.fromisoformat(raw)
        except ValueError:fail("XLSX_DATE")
        return "DATE",raw,None
    fail("XLSX_CELL_TYPE")
def _sheet(root,shared):
    _shape(root,tag("worksheet"),children=(tag("sheetData"),tag("mergeCells"),tag("dimension")))
    dim=_one(root,tag("dimension"),False)
    bounds=None
    if dim is not None:
        _shape(dim,tag("dimension"),("ref",))
        ref=dim.get("ref","")
        if ":" in ref:
            a,b=ref.split(":",1);r,c=_coord(a);rr,cc=_coord(b)
            if r>rr or c>cc:fail("XLSX_ADDRESS")
            bounds=(r,c,rr,cc)
        else:
            r,c=_coord(ref);bounds=(r,c,r,c)
    def contained(r,c):
        if bounds and not(bounds[0]<=r<=bounds[2] and bounds[1]<=c<=bounds[3]):fail("XLSX_DIMENSION")
    data=_one(root,tag("sheetData"));_shape(data,tag("sheetData"),children=(tag("row"),))
    cells=[];prevrow=0
    for row in data:
        _shape(row,tag("row"),("r",),(tag("c"),))
        rn=_uint(row.get("r"))
        if not prevrow<rn<=PROFILE["max_rows"]:fail("XLSX_ROW_ORDER")
        prevrow=rn;prevcol=0
        for n in row:
            address=n.get("r");r,c=_coord(address);contained(r,c)
            if r!=rn or c<=prevcol:fail("XLSX_CELL_ORDER")
            prevcol=c
            if len(cells)>=PROFILE["max_cells"]:fail("XLSX_CELL_LIMIT")
            typ,raw,idx=_cell(n,shared)
            cells.append({"cell":address,"row":r,"column":c,"type":typ,"literal":raw,
                          "ooxml_type":n.get("t","n"),"shared_index":idx,"merge_role":"NONE","merge_range":None})
    merges=[];occupied={}
    m=_one(root,tag("mergeCells"),False)
    if m is not None:
        _shape(m,tag("mergeCells"),("count",),(tag("mergeCell"),))
        if len(m)>PROFILE["max_merges"]:fail("XLSX_MERGE_LIMIT")
        if "count" in m.attrib and _uint(m.get("count"))!=len(m):fail("XLSX_MERGE")
        for n in m:
            _shape(n,tag("mergeCell"),("ref",))
            ref=n.get("ref");a,b,(r,c,rr,cc)=_range(ref)
            contained(r,c);contained(rr,cc)
            for i in range(r,rr+1):
                for j in range(c,cc+1):
                    if (i,j) in occupied:fail("XLSX_MERGE_OVERLAP")
                    occupied[(i,j)]=(ref,(r,c))
            merges.append({"range":ref,"anchor":a,"end":b,"top":r,"left":c,"bottom":rr,"right":cc})
    for x in cells:
        rc=(x["row"],x["column"])
        if rc in occupied:
            ref,anchor=occupied[rc];x["merge_range"]=ref;x["merge_role"]="ANCHOR" if rc==anchor else "COVERED"
            if rc!=anchor and x["type"]!="BLANK":fail("XLSX_MERGE_CONFLICT")
    return cells,merges

def parse(body):
    parts=_parts(body);roots={n:_xml(b) for n,b in parts.items()}
    _types(roots["[Content_Types].xml"],parts)
    _rels(roots["_rels/.rels"],True)
    rels=_rels(roots["xl/_rels/workbook.xml.rels"])
    wb=roots["xl/workbook.xml"]
    _shape(wb,tag("workbook"),children=(tag("sheets"),))
    sheets=_one(wb,tag("sheets"));_shape(sheets,tag("sheets"),children=(tag("sheet"),))
    if not 1<=len(sheets)<=PROFILE["max_sheets"]:fail("XLSX_SHEET_LIMIT")
    strings,count=_shared(roots["xl/sharedStrings.xml"]) if "xl/sharedStrings.xml" in parts else ([],None)
    actual_shared=0;names=set();ids=set();used=set();out=[];total=0
    for index,n in enumerate(sheets,1):
        _shape(n,tag("sheet"),("name","sheetId","state",q(R,"id")))
        name=n.get("name","");sid=_uint(n.get("sheetId"));rid=n.get(q(R,"id"));state=n.get("state","visible")
        if not 1<=len(name)<=31 or any(c in name for c in "\\/?*[]:") or name.casefold() in names or sid==0 or sid in ids or rid in used or state not in {"visible","hidden","veryHidden"}:
            fail("XLSX_SHEET_IDENTITY")
        check_literal(name);names.add(name.casefold());ids.add(sid);used.add(rid)
        path=rels.get(rid,"")
        if not SHEET.fullmatch(path) or path not in roots:fail("XLSX_RELATION")
        cells,merges=_sheet(roots[path],strings)
        total+=len(cells)
        if total>PROFILE["max_cells"]:fail("XLSX_CELL_LIMIT")
        actual_shared+=sum(c["shared_index"] is not None for c in cells)
        out.append({"sheet_index":index,"sheet_id":sid,"name":name,"visibility":state,"part":path,
                    "cells":cells,"merges":merges})
    if not any(s["visibility"]=="visible" for s in out):fail("XLSX_SHEET_IDENTITY")
    if set(rels)-used!={i for i,p in rels.items() if p=="xl/sharedStrings.xml"} or set(rels.values())!=set(parts)-BASE:
        fail("XLSX_RELATION")
    if count is not None and count!=actual_shared:fail("XLSX_SHARED")
    return out
