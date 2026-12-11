"""문서 파서 7종 → 공통 Element 스키마. (Day024 공통 Element, Day025 HWP·HWPX, Day026 DOCX·XLSX·CSV·HTML)

어떤 형식이든 파서는 같은 모양의 Element 목록을 돌려준다. 그래서 뒤 단계(권한·마스킹·청킹·색인)는
파일 형식을 몰라도 된다.

  Element.kind : section(본문 구역) · table_row(표의 한 행)
  Element.acl  : 구역 권한 정책 문자열(domain.parse_policy 문법). None 이면 문서 권한을 따른다
  Element.meta : 원본 위치(형식·조항·표 이름·행 번호) — 인용 카드에 그대로 보여 준다

형식별로 '구역'을 나누는 기준이 다르다.
  HWP·HWPX 규정 → '제n조' · DOCX → 제목 스타일(Heading1) · Markdown → '## 제목' · HTML → <h2>
  XLSX·CSV → 표의 한 행 = '열이름: 값' 문장 하나 (헤더를 붙여야 행만 떼어 봐도 뜻이 통한다)
"""
from __future__ import annotations

import csv
import re
import zipfile
from dataclasses import dataclass, field
from html.parser import HTMLParser
from pathlib import Path
from xml.etree import ElementTree as ET

from openpyxl import load_workbook

from .hwp import read_hwp


@dataclass
class Element:
    kind: str
    heading: str
    text: str
    acl: str | None = None
    meta: dict = field(default_factory=dict)


ACL_RE = re.compile(r"<!--\s*acl:\s*(.+?)\s*-->")
ARTICLE_RE = re.compile(r"^(제\s*\d+\s*조(?:의\s*\d+)?)\s*(\(.*?\))?")
TABLE_REF_RE = re.compile(r"아래\s+(.{1,12}?표)")


# ---------------------------------------------------------------- 규정(HWP·HWPX) 공통: 조항 단위 + 표 행 단위
def articles_and_tables(paragraphs: list[str], tables: list[list[list[str]]], fmt: str) -> list[Element]:
    out: list[Element] = []
    heading, buf = "전문", []

    def flush():
        if body := "\n".join(buf).strip():
            out.append(Element("section", heading, body, meta={"format": fmt, "article": heading}))

    for para in paragraphs:
        if m := ARTICLE_RE.match(para):
            flush()
            heading, buf = re.sub(r"\s+", "", m.group(1)) + (m.group(2) or ""), []
        buf.append(para)
    flush()
    # 표 이름은 본문의 '아래 ○○ 표' 언급 순서대로 붙인다(표 자체에는 제목이 없는 경우가 많다)
    titles = [m.group(1) for p in paragraphs for m in TABLE_REF_RE.finditer(p)]
    for t_i, rows in enumerate(tables):
        if len(rows) < 2:
            continue
        header, *body = rows
        title = titles[t_i] if t_i < len(titles) else f"{header[0]} 표"
        for r_i, row in enumerate(body, start=2):
            text = f"{title}: " + " / ".join(f"{k}: {v}" for k, v in zip(header, row) if v)
            out.append(Element("table_row", f"{title} — {row[0]}", text, meta={"format": fmt, "table": title, "row": r_i}))
    return out


def parse_hwp(path: Path) -> list[Element]:
    doc = read_hwp(path)
    els = articles_and_tables(doc.paragraphs, doc.tables, "HWP")
    for e in els:
        e.meta.update(hwp_version=doc.version, hwp_source=doc.source, hwp_records=doc.records)
    return els


HP_NS = "{http://www.hancom.co.kr/hwpml/2011/paragraph}"


def _hp_text(p: ET.Element) -> str:
    return "".join(t.text or "" for run in p.findall(f"{HP_NS}run") for t in run.findall(f"{HP_NS}t")).strip()


def parse_hwpx(path: Path) -> list[Element]:
    paragraphs, tables = [], []
    with zipfile.ZipFile(path) as z:
        for name in sorted(n for n in z.namelist() if re.fullmatch(r"Contents/section\d+\.xml", n)):
            root = ET.fromstring(z.read(name))
            in_table = {id(pp) for tbl in root.iter(f"{HP_NS}tbl") for pp in tbl.iter(f"{HP_NS}p")}
            for tbl in root.iter(f"{HP_NS}tbl"):
                tables.append([[" ".join(filter(None, (_hp_text(p) for p in tc.iter(f"{HP_NS}p"))))
                                for tc in tr.iter(f"{HP_NS}tc")] for tr in tbl.iter(f"{HP_NS}tr")])
            paragraphs += [t for pp in root.iter(f"{HP_NS}p") if id(pp) not in in_table and (t := _hp_text(pp))]
    return articles_and_tables(paragraphs, tables, "HWPX")


# ---------------------------------------------------------------- DOCX (ZIP + WordprocessingML)
W_NS = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


def _w_text(p: ET.Element) -> str:
    return "".join(t.text or "" for t in p.iter(f"{W_NS}t")).strip()


def parse_docx(path: Path) -> list[Element]:
    """python-docx 없이 word/document.xml 을 읽는다. Heading 스타일 문단이 구역 제목, 표는 행 단위."""
    root = ET.fromstring(zipfile.ZipFile(path).read("word/document.xml"))
    body = root.find(f"{W_NS}body")
    out: list[Element] = []
    heading, buf = "개요", []

    def flush():
        if text := "\n".join(buf).strip():
            out.append(Element("section", heading, text, meta={"format": "DOCX"}))

    for node in body:
        if node.tag == f"{W_NS}p":
            style = node.find(f"{W_NS}pPr/{W_NS}pStyle")
            val = style.get(f"{W_NS}val", "") if style is not None else ""
            text = _w_text(node)
            if val.startswith("Heading"):
                flush()
                heading, buf = text, []
            elif text and val != "Title":
                buf.append(text)
        elif node.tag == f"{W_NS}tbl":
            flush()
            buf = []
            rows = [[_w_text(tc) for tc in tr.iter(f"{W_NS}tc")] for tr in node.iter(f"{W_NS}tr")]
            header, *rest = rows
            for r_i, row in enumerate(rest, start=2):
                text = f"{heading}: " + " / ".join(f"{k}: {v}" for k, v in zip(header, row) if v)
                out.append(Element("table_row", f"{heading} — {row[0]}", text, meta={"format": "DOCX", "row": r_i}))
    flush()
    return out


# ---------------------------------------------------------------- Markdown
def parse_markdown(path: Path) -> list[Element]:
    """'## 제목' 단위 구역. `<!-- acl: 직급>=팀장 -->` 주석은 바로 다음 구역 하나에만 붙는 구역 권한이다."""
    out: list[Element] = []
    heading, buf, pending, cur_acl = "개요", [], None, None

    def flush():
        body = "\n".join(l for l in buf if l.strip()).strip()
        if body:
            out.append(Element("section", heading, body, cur_acl, meta={"format": "MD"}))

    for line in path.read_text(encoding="utf-8").splitlines():
        if m := ACL_RE.search(line):
            pending = m.group(1)
            continue
        if line.startswith("#"):
            flush()
            heading, buf, cur_acl, pending = line.lstrip("#").strip(), [], pending, None
            continue
        buf.append(line)
    flush()
    return out


# ---------------------------------------------------------------- HTML 게시판
class _Board(HTMLParser):
    def __init__(self):
        super().__init__()
        self.out: list[Element] = []
        self.tag, self.heading, self.buf = None, "개요", []

    def handle_starttag(self, tag, attrs):
        self.tag = tag

    def handle_endtag(self, tag):
        self.tag = None

    def handle_data(self, data):
        data = data.strip()
        if not data or self.tag in (None, "title", "style", "script", "h1"):
            return
        if self.tag in ("h2", "h3"):
            self.flush()
            self.heading = data
        elif self.tag in ("p", "li", "td"):
            self.buf.append(data)

    def flush(self):
        if self.buf:
            self.out.append(Element("section", self.heading, "\n".join(self.buf), meta={"format": "HTML"}))
            self.buf = []


def parse_html(path: Path) -> list[Element]:
    p = _Board()
    p.feed(path.read_text(encoding="utf-8"))
    p.flush()
    return p.out


# ---------------------------------------------------------------- 표 (XLSX·CSV)
def _rows_to_elements(header: list[str], rows: list[list[str]], sheet: str, fmt: str) -> list[Element]:
    out = []
    for r_i, row in enumerate(rows, start=2):
        cells = dict(zip(header, row))
        key = " ".join(cells.get(h, "") for h in header[:2])
        text = " / ".join(f"{k}: {v}" for k, v in cells.items() if v != "")
        out.append(Element("table_row", f"{sheet} {key}".strip(), text, meta={"format": fmt, "sheet": sheet, "row": r_i}))
    return out


def parse_xlsx(path: Path) -> list[Element]:
    wb = load_workbook(path, read_only=True)
    out = []
    for ws in wb.worksheets:
        rows = [["" if v is None else str(v) for v in r] for r in ws.iter_rows(values_only=True)]
        if rows:
            out += _rows_to_elements(rows[0], rows[1:], ws.title, "XLSX")
    return out


def parse_csv(path: Path) -> list[Element]:
    with path.open(encoding="utf-8-sig", newline="") as f:  # 엑셀이 저장한 CSV 의 BOM 을 벗긴다
        rows = list(csv.reader(f))
    return _rows_to_elements(rows[0], rows[1:], "", "CSV") if rows else []


PARSERS = {".hwp": parse_hwp, ".hwpx": parse_hwpx, ".docx": parse_docx, ".md": parse_markdown,
           ".html": parse_html, ".xlsx": parse_xlsx, ".csv": parse_csv}


def parse_file(path: Path) -> list[Element]:
    try:
        parser = PARSERS[path.suffix.lower()]
    except KeyError:
        raise ValueError(f"지원하지 않는 형식: {path.suffix}") from None
    return parser(path)
