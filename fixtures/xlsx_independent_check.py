"""Optional independent reader check, only for four hash-pinned positive fixtures.
Never invoke openpyxl on negative cases. No save, recalculation or rendering.
"""
from io import BytesIO
from datetime import date
from importlib.metadata import version
from openpyxl import load_workbook
from emi.xlsx_corpus import _case
from emi.extraction_xlsx import extract_xlsx_fixture
assert version("openpyxl")=="3.1.5"
def open_case(case):
    cid="SYN-XLSX-"+case
    _,b=_case(cid)
    r=extract_xlsx_fixture(cid,extraction_id="SYN-EXTRACTION-XLSX-"+case)
    assert r["status"]=="EXTRACTED"
    return load_workbook(BytesIO(b),data_only=False,keep_links=False,read_only=False)
w=open_case("TYPES")
try:
    s=w["SYN-A"]
    expected=["0007",0.0,-12.34,0.02,True,False,"#N/A",date(2024,2,29),None,"",45351]
    assert [s.cell(1,i).value for i in range(1,12)]==expected
    assert [s.cell(1,i).data_type for i in range(1,12)]==["s","n","n","n","b","b","e","d","n","s","n"]
    print("TYPES: 11 values/types confirmed; openpyxl normalizes numeric lexemes; C0 parser preserves sign/precision")
finally:w.close()
w=open_case("MULTISHEET")
try:
    assert w.sheetnames==["SYN-Público","SYN-OCULTO","SYN-RESTRITO"]
    assert [s.sheet_state for s in w]==["visible","hidden","veryHidden"]
    assert w["SYN-Público"]["B2"].value=="Formação & Arte"
    assert w["SYN-OCULTO"]["A1"].value==9
    print("MULTISHEET: 3 identities, states and 2 values confirmed")
finally:w.close()
w=open_case("MERGED")
try:
    s=w["SYN-A"]
    assert str(s.merged_cells)=="A1:C2" and s["A1"].value=="SYN-CABECALHO" and s["B1"].value is None and s["D3"].value==0
    print("MERGED: A1:C2, anchor, covered blank and zero confirmed")
finally:w.close()
w=open_case("SHARED")
try:
    assert [w["SYN-A"].cell(1,i).value for i in range(1,4)]==["Formação"," SYN ","Formação"]
    print("SHARED: 3 values including whitespace and reused string confirmed")
finally:w.close()
print("4/4 independent positive cases; no formula execution")
