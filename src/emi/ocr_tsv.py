"""Parse only bounded local Tesseract TSV words, never infer facts."""
from decimal import Decimal,InvalidOperation
import re
from .extraction_common import fail,check_literal
from .ocr_profile import PROFILE
HEADER="level\tpage_num\tblock_num\tpar_num\tline_num\tword_num\tleft\ttop\twidth\theight\tconf\ttext"
def parse(data,width,height):
    if type(data)!=bytes or len(data)>PROFILE["max_tsv_bytes"]:fail("OCR_OUTPUT_LIMIT")
    try:lines=data.decode("utf-8","strict").split("\n")
    except UnicodeError:fail("OCR_TSV")
    if not lines or lines[0]!=HEADER or lines[-1]!="" or len(lines)>PROFILE["max_regions"]*5+3:fail("OCR_TSV")
    regions=[];seen=set();parents=set();page_seen=False
    for line in lines[1:-1]:
        fields=line.split("\t")
        if len(fields)!=12 or any(not re.fullmatch(r"0|[1-9][0-9]{0,5}",x) for x in fields[:10]):fail("OCR_TSV")
        level,page,b,p,l,word,x,y,w,h=map(int,fields[:10]);conf,text=fields[10:]
        if page!=1 or level not in range(1,6) or not (w>0 and h>0 and x+w<=width and y+h<=height):fail("OCR_TSV_GEOMETRY")
        if level==1:
            if page_seen or any((b,p,l,word,x,y)) or (w,h)!=(width,height):fail("OCR_TSV")
            page_seen=True
        else:
            if not page_seen:fail("OCR_TSV")
            ids=(b,p,l,word)
            if any(i<1 for i in ids[:level-1]) or any(ids[level-1:]):fail("OCR_TSV")
            parent=ids[:level-2]
            if parent and parent not in parents:fail("OCR_TSV")
            active=ids[:level-1]
            if active in seen:fail("OCR_TSV")
            seen.add(active)
            if level<5:parents.add(active)
        if level<5:
            if conf!="-1" or text:fail("OCR_TSV")
            continue
        if not text or not re.fullmatch(r"(?:0|[1-9][0-9]{0,2})(?:[.][0-9]{1,6})?",conf):fail("OCR_TSV")
        try:v=Decimal(conf)
        except InvalidOperation:fail("OCR_TSV")
        if not 0<=v<=100:fail("OCR_TSV")
        check_literal(text)
        bp=int(v*100)
        if len(regions)>=PROFILE["max_regions"]:fail("OCR_REGION_LIMIT")
        regions.append({"raw":text,"confidence_raw":conf,"confidence_bp":bp,"low_confidence":bp<PROFILE["confidence_threshold_bp"],
                        "word_key":[b,p,l,word],"bbox_normalized_px":[x,y,x+w,y+h]})
    if not page_seen:fail("OCR_TSV")
    return regions
