"""HWP 5.0 바이너리 파서. (Day025 HWP/HWPX 파싱 — 실무에서 가장 많이 막히는 형식)

공공·대기업 사내 규정은 아직 HWP(바이너리)가 많다. HWPX(ZIP+XML)와 달리 압축된 레코드 스트림이라
XML 파서로는 읽을 수 없다. 읽는 순서:

  1) OLE 복합 문서 열기(olefile) → FileHeader 서명·버전·속성 확인
     - 암호(bit1)·배포용(bit2) 문서는 본문이 암호화돼 있어 읽지 않고 이유를 알린다
  2) BodyText/Section0, Section1 … 스트림을 raw deflate 로 풀기(속성 bit0 이 압축 여부)
  3) 레코드(머리 4바이트: TagID·Level·Size)를 차례로 읽으며
     - PARA_TEXT 의 UTF-16LE 글자에서 제어 문자(0~31)를 규칙대로 건너뛴다
       (1 WCHAR: 0·10·13·24~31 / 8 WCHAR: 그 밖의 1~23 — 표·그림 같은 컨트롤 자리)
     - CTRL_HEADER 'tbl ' 아래(더 깊은 Level)의 LIST_HEADER 마다 셀 주소(열·행)를 읽어 표를 복원한다
  4) 본문을 못 읽으면 PrvText(미리보기 텍스트)로 대체하고 그 사실을 메타데이터에 남긴다
  HWP 3.0 이하(1990년대 형식)는 OLE 가 아니라서 다시 저장해 달라고 안내한다

반환값은 문단 목록과 표(행×열 글자) 목록이다. '제n조' 구역 나누기는 parsers.py 가 HWPX 와 같은 규칙으로 한다.
"""
from __future__ import annotations

import struct
import zlib
from dataclasses import dataclass, field
from pathlib import Path

import olefile

SIGNATURE = b"HWP Document File"
PARA_TEXT, CTRL_HEADER, LIST_HEADER = 0x43, 0x47, 0x48
TBL_ID = (ord("t") << 24) | (ord("b") << 16) | (ord("l") << 8) | ord(" ")
CHAR_CTRL = {0, 10, 13, *range(24, 32)}  # 1 WCHAR 짜리 제어 문자. 나머지 1~31 은 8 WCHAR(인라인·확장 컨트롤)


class HwpError(ValueError):
    pass


@dataclass
class HwpDocument:
    version: str
    compressed: bool
    paragraphs: list[str] = field(default_factory=list)
    tables: list[list[list[str]]] = field(default_factory=list)
    sections: int = 0
    records: int = 0
    source: str = "BodyText"  # 'PrvText' 면 본문 대신 미리보기 텍스트로 읽었다는 뜻


def decode_text(data: bytes) -> str:
    """PARA_TEXT → 글자. 제어 문자는 건너뛰고 줄바꿈(10)만 공백으로 남긴다."""
    out, i, n = [], 0, len(data) // 2
    while i < n:
        ch = struct.unpack_from("<H", data, i * 2)[0]
        if ch >= 32:
            out.append(chr(ch))
            i += 1
        elif ch in CHAR_CTRL:
            if ch == 10:
                out.append(" ")
            i += 1
        else:
            i += 8  # 표·그림·각주 같은 컨트롤 자리(16바이트)
    return "".join(out).strip()


def iter_records(data: bytes):
    pos = 0
    while pos + 4 <= len(data):
        head = struct.unpack_from("<I", data, pos)[0]
        tag, level, size = head & 0x3FF, (head >> 10) & 0x3FF, head >> 20
        pos += 4
        if size == 0xFFF:
            size = struct.unpack_from("<I", data, pos)[0]
            pos += 4
        yield tag, level, data[pos:pos + size]
        pos += size


def parse_records(data: bytes, doc: HwpDocument) -> None:
    table_level: int | None = None   # 지금 읽는 표의 CTRL_HEADER level. None 이면 표 밖
    cells: dict[tuple[int, int], list[str]] = {}
    cur: tuple[int, int] | None = None

    def close_table() -> None:
        nonlocal table_level, cells, cur
        if cells:
            n_rows = max(r for r, _ in cells) + 1
            n_cols = max(c for _, c in cells) + 1
            doc.tables.append([[" ".join(cells.get((r, c), [])).strip() for c in range(n_cols)] for r in range(n_rows)])
        table_level, cells, cur = None, {}, None

    for tag, level, body in iter_records(data):
        doc.records += 1
        if table_level is not None and level <= table_level:
            close_table()
        if tag == CTRL_HEADER and len(body) >= 4 and struct.unpack_from("<I", body)[0] == TBL_ID:
            table_level = level
        elif tag == LIST_HEADER and table_level is not None and len(body) >= 12:
            col, row = struct.unpack_from("<HH", body, 8)  # 문단 수(2)·예약(2)·속성(4) 다음이 셀 주소
            cur = (row, col)
            cells.setdefault(cur, [])
        elif tag == PARA_TEXT:
            text = decode_text(body)
            if not text:
                continue
            if table_level is not None and cur is not None:
                cells[cur].append(text)
            elif table_level is None:
                doc.paragraphs.append(text)
    close_table()


def read_hwp(path: Path | str) -> HwpDocument:
    path = Path(path)
    with open(path, "rb") as f:
        if f.read(20).startswith(b"HWP Document File V"):  # HWP 3.0 이하: OLE 가 아닌 옛 독자 형식
            raise HwpError(f"HWP 3.0 이하 옛 형식입니다: {path.name} — 한글에서 HWP 5.0 이나 HWPX 로 다시 저장해 주세요")
    if not olefile.isOleFile(str(path)):
        raise HwpError(f"HWP 5.0(OLE) 형식이 아닙니다: {path.name} — HWPX(ZIP)라면 확장자를 .hwpx 로 바꾸세요")
    with olefile.OleFileIO(str(path)) as ole:
        header = ole.openstream("FileHeader").read()
        if not header.startswith(SIGNATURE):
            raise HwpError("FileHeader 서명이 'HWP Document File' 이 아닙니다")
        ver, props = struct.unpack_from("<II", header, 32)
        version = ".".join(str((ver >> s) & 0xFF) for s in (24, 16, 8, 0))
        if props & 0x2:
            raise HwpError("암호가 걸린 HWP 문서입니다 — 암호를 푼 뒤 다시 올려 주세요")
        if props & 0x4:
            raise HwpError("배포용 HWP 문서입니다(본문 암호화) — 원본 문서를 받아 주세요")
        doc = HwpDocument(version, bool(props & 0x1))
        names = sorted((e for e in ole.listdir() if len(e) == 2 and e[0] == "BodyText" and e[1].startswith("Section")),
                       key=lambda e: int(e[1][7:] or 0))
        try:
            for e in names:
                raw = ole.openstream(e).read()
                parse_records(zlib.decompress(raw, -15) if doc.compressed else raw, doc)
                doc.sections += 1
        except (zlib.error, struct.error):
            doc.paragraphs, doc.tables = [], []
        if not doc.paragraphs and not doc.tables and ole.exists("PrvText"):  # 본문을 못 읽으면 미리보기 텍스트라도
            prv = ole.openstream("PrvText").read().decode("utf-16-le", errors="ignore")
            doc.paragraphs = [p.strip() for p in prv.replace("\r", "\n").split("\n") if p.strip()]
            doc.source = "PrvText"
    return doc
