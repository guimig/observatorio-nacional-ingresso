"""Strict, intentionally small HTML table profile. No I/O or active content."""
from html.parser import HTMLParser
import re
from . import extraction_common as c

class _TableParser(HTMLParser):
    _parents = {
        "html": {None}, "head": {"html"}, "title": {"head"},
        "body": {"html"}, "p": {None, "body"},
        "table": {None, "body"}, "thead": {"table"}, "tbody": {"table"},
        "tr": {"table", "thead", "tbody"}, "th": {"tr"}, "td": {"tr"},
    }

    def __init__(self, text):
        super().__init__(convert_charrefs=True)
        self.text = text
        self.line_starts = [0] + [m.end() for m in re.finditer("\\n", text)]
        self.stack = []
        self.table = self.row = self.column = self.total_rows = 0
        self.width = None
        self.row_kind = None
        self.cell = None
        self.fragments = []
        self.ignored = 0
        self.group = None
        self.groups_seen = set()
        self.html_seen = self.head_seen = self.body_seen = self.doctype_seen = False

    def _offset(self):
        line, col = self.getpos()
        return self.line_starts[line - 1] + col

    def handle_decl(self, decl):
        if decl.lower() != "doctype html" or self.stack or self.doctype_seen or self.html_seen or self.table:
            c.fail("HTML_STRUCTURE")
        self.doctype_seen = True

    def handle_starttag(self, tag, attrs):
        if tag not in self._parents or attrs:
            c.fail("HTML_FORBIDDEN")
        if not re.fullmatch(r"<"+tag+r"\s*>", self.get_starttag_text(), re.I):
            c.fail("HTML_STRUCTURE")
        parent = self.stack[-1] if self.stack else None
        if parent not in self._parents[tag]:
            c.fail("HTML_STRUCTURE")
        if tag == "html":
            if self.html_seen or self.table:
                c.fail("HTML_STRUCTURE")
            self.html_seen = True
        elif tag == "head":
            if self.head_seen or self.body_seen:
                c.fail("HTML_STRUCTURE")
            self.head_seen = True
        elif tag == "body":
            if self.body_seen:
                c.fail("HTML_STRUCTURE")
            self.body_seen = True
        elif tag == "table":
            self.table += 1
            self.row = 0
            self.width = None
            self.group = None
            self.groups_seen = set()
        elif tag in {"thead", "tbody"}:
            if tag in self.groups_seen or (tag == "thead" and self.row) or self.group == "DIRECT":
                c.fail("HTML_STRUCTURE")
            self.groups_seen.add(tag)
            self.group = tag
        elif tag == "tr":
            if parent == "table":
                if self.groups_seen:
                    c.fail("HTML_STRUCTURE")
                self.group = "DIRECT"
            self.row += 1
            self.total_rows += 1
            if self.total_rows > c.MAX_ROWS:
                c.fail("ROW_LIMIT")
            self.column = 0
            self.row_kind = None
        elif tag in {"th", "td"}:
            if (tag == "th" and self.row != 1) or (parent == "tr" and self.group == "thead" and tag != "th"):
                c.fail("HTML_STRUCTURE")
            if self.row_kind not in (None, tag):
                c.fail("HTML_STRUCTURE")
            self.row_kind = tag
            self.column += 1
            if self.column > c.MAX_COLUMNS:
                c.fail("COLUMN_LIMIT")
            self.cell = [self._offset(), []]
        self.stack.append(tag)

    def handle_endtag(self, tag):
        if not self.stack or self.stack[-1] != tag:
            c.fail("HTML_STRUCTURE")
        end_start = self._offset()
        closing = re.match(r"</" + tag + r"\s*>", self.text[end_start:], re.I)
        if not closing:
            c.fail("HTML_STRUCTURE")
        if tag in {"td", "th"}:
            start, parts = self.cell
            # Exact decoded-character interval including the opening/closing tags.
            locator = {"kind": "HTML", "table": self.table, "row": self.row,
                       "column": self.column, "segment": 1, "char_start": start,
                       "char_end": end_start + closing.end()}
            self.fragments.append(c.fragment("".join(parts), locator, "HEADER" if tag == "th" else "DATA"))
            if len(self.fragments) > c.MAX_FRAGMENTS:
                c.fail("FRAGMENT_LIMIT")
            self.cell = None
        elif tag == "tr":
            if not self.column or (self.width is not None and self.width != self.column):
                c.fail("HTML_STRUCTURE")
            self.width = self.column
        elif tag == "table":
            if not self.row:
                c.fail("HTML_STRUCTURE")
        self.stack.pop()

    def handle_data(self, data):
        # Conservative profile: naked '<' also excludes ambiguous malformed tags.
        if "<" in data:
            c.fail("HTML_STRUCTURE")
        if self.cell is not None:
            self.cell[1].append(data)
        elif data.strip():
            if any(t in self.stack for t in ("table", "thead", "tbody", "tr")):
                c.fail("HTML_STRUCTURE")
            # No external/non-table text is emitted, but unsafe text still blocks.
            c.check_literal(data)
            self.ignored += 1

    def handle_startendtag(self, tag, attrs):
        c.fail("HTML_STRUCTURE")

    def handle_comment(self, data):
        c.fail("HTML_FORBIDDEN")

    def handle_pi(self, data):
        c.fail("HTML_FORBIDDEN")

    def unknown_decl(self, data):
        c.fail("HTML_FORBIDDEN")

def _parse(text):
    parser = _TableParser(text)
    parser.feed(text)
    parser.close()
    if parser.stack:
        c.fail("HTML_STRUCTURE")
    return parser.fragments, parser.ignored
