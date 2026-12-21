"""Strict closed CSV dialect with physical-line provenance and literal quoting."""
import csv
import io
from . import extraction_common as c

def _quote_grammar(text, delimiter):
    # csv.reader strict alone permits quotes inside unquoted fields. Reject them.
    state = "START"
    for ch in text:
        if state == "QUOTED":
            if ch == '"':
                state = "AFTER_QUOTE"
        elif state == "AFTER_QUOTE":
            if ch == '"':
                state = "QUOTED"
            elif ch == delimiter or ch in "\r\n":
                state = "START"
            else:
                c.fail("CSV_QUOTING")
        elif ch == delimiter or ch in "\r\n":
            state = "START"
        elif ch == '"':
            if state != "START":
                c.fail("CSV_QUOTING")
            state = "QUOTED"
        else:
            state = "UNQUOTED"
    if state == "QUOTED":
        c.fail("CSV_QUOTING")

def _parse(text, delimiter):
    if delimiter not in (",", ";"):
        c.fail("PROFILE_MISMATCH")
    _quote_grammar(text, delimiter)
    reader = csv.reader(io.StringIO(text, newline=""), delimiter=delimiter, strict=True)
    fragments, header = [], None
    prior_line = 0
    try:
        for record, row in enumerate(reader, 1):
            start, end = prior_line + 1, reader.line_num
            prior_line = end
            if record > c.MAX_ROWS:
                c.fail("ROW_LIMIT")
            if len(row) > c.MAX_COLUMNS:
                c.fail("COLUMN_LIMIT")
            if not row:
                c.fail("CSV_STRUCTURE")
            if header is None:
                if any(not x for x in row) or len(set(row)) != len(row):
                    c.fail("CSV_STRUCTURE")
                header = row
            if len(row) != len(header):
                c.fail("CSV_STRUCTURE")
            for col, raw in enumerate(row, 1):
                locator = {"kind": "CSV", "record": record, "line_start": start,
                           "line_end": end, "column": col, "header": header[col - 1]}
                fragments.append(c.fragment(raw, locator, "HEADER" if record == 1 else "DATA"))
                if len(fragments) > c.MAX_FRAGMENTS:
                    c.fail("FRAGMENT_LIMIT")
    except csv.Error:
        c.fail("CSV_QUOTING")
    return fragments, 0
