"""HWP 5.0 바이너리 문서 작성기 — 교육용 가상 데이터와 파서 왕복 테스트용.

한글(HWP) 5.0 문서는 'OLE 복합 문서(CFB)' 라는 작은 파일 시스템 안에 여러 스트림을 담는다.

  FileHeader          256바이트. 서명 'HWP Document File', 버전, 속성(bit0 압축 · bit1 암호 · bit2 배포용)
  DocInfo             문서 전체 정보(글꼴·문단 모양 …) 레코드. 압축됨
  BodyText/Section0   본문 레코드. raw deflate(zlib wbits=-15) 로 압축됨
  PrvText             미리보기 텍스트(UTF-16LE). 본문을 못 읽을 때 대체 경로

본문 레코드 머리(4바이트) = TagID(10비트) | Level(10비트) | Size(12비트). Size 가 0xFFF 이면 뒤 4바이트가 실제 크기.
  PARA_HEADER(0x42) 문단 시작 · PARA_TEXT(0x43) UTF-16LE 글자 · CTRL_HEADER(0x47) 컨트롤('tbl ' = 표)
  LIST_HEADER(0x48) 표 셀 시작(열·행 주소) · TABLE(0x4D) 표 크기
문단 글자 안의 0~31 코드는 제어 문자다. 표는 확장 제어 문자 11 이 8 WCHAR(16바이트)를 차지한다.

주의: 이 작성기는 파서가 읽는 구조(FileHeader·DocInfo·BodyText·PrvText)만 만든다. 글꼴·문단 모양 같은
DocInfo 세부 레코드가 없어 한컴오피스에서 열리는지는 검증하지 않았다(미검증). 파서는 실제 한글 파일로도 확인했다.
"""
from __future__ import annotations

import math
import struct
import zlib

# ---------------------------------------------------------------- HWP 레코드
HWPTAG_BEGIN = 0x010
DOCUMENT_PROPERTIES = HWPTAG_BEGIN
PARA_HEADER, PARA_TEXT, CTRL_HEADER, LIST_HEADER, TABLE = 0x42, 0x43, 0x47, 0x48, 0x4D
TBL_ID = struct.pack("<I", (ord("t") << 24) | (ord("b") << 16) | (ord("l") << 8) | ord(" "))  # 'tbl ' (메모리상 ' lbt')


def record(tag: int, level: int, data: bytes) -> bytes:
    if len(data) < 0xFFF:
        return struct.pack("<I", tag | (level << 10) | (len(data) << 20)) + data
    return struct.pack("<II", tag | (level << 10) | (0xFFF << 20), len(data)) + data


def _para_header(nchars: int) -> bytes:
    # nchars · control mask · 문단모양 · 스타일 · 단나누기 · 글자모양수 · range tag 수 · 줄 정보 수 · instance id (22바이트)
    return struct.pack("<IIHBBHHHI", nchars, 0, 0, 0, 0, 1, 0, 1, 0)


def paragraph(text: str, level: int = 0) -> bytes:
    body = text.encode("utf-16-le") + struct.pack("<H", 13)  # 13 = 문단 끝
    return record(PARA_HEADER, level, _para_header(len(text) + 1)) + record(PARA_TEXT, level + 1, body)


def table(rows: list[list[str]], level: int = 0) -> bytes:
    """표 하나 = 확장 제어 문자 11 을 담은 문단 + CTRL_HEADER('tbl ') + TABLE + 셀마다 LIST_HEADER·문단."""
    ctrl = struct.pack("<H", 11) + TBL_ID + b"\x00" * 8 + struct.pack("<H", 11)  # 8 WCHAR
    out = record(PARA_HEADER, level, _para_header(9)) + record(PARA_TEXT, level + 1, ctrl + struct.pack("<H", 13))
    out += record(CTRL_HEADER, level + 1, TBL_ID + b"\x00" * 40)
    n_rows, n_cols = len(rows), max(len(r) for r in rows)
    tbl = struct.pack("<IHHH4H", 0, n_rows, n_cols, 0, 0, 0, 0, 0) + struct.pack(f"<{n_rows}H", *[len(r) for r in rows])
    out += record(TABLE, level + 2, tbl + struct.pack("<H", 1))
    for r, row in enumerate(rows):
        for c, cell in enumerate(row):
            # 문단 수 · (예약) · 목록 속성 · 열 주소 · 행 주소 · 열 병합 · 행 병합 · 폭 · 높이 · 여백 4 · 테두리
            lh = struct.pack("<HHI", 1, 0, 0) + struct.pack("<HHHHII4HH", c, r, 1, 1, 8000, 1000, 0, 0, 0, 0, 1)
            out += record(LIST_HEADER, level + 2, lh) + paragraph(cell, level + 2)
    return out


def deflate(data: bytes) -> bytes:
    c = zlib.compressobj(9, zlib.DEFLATED, -15)  # HWP 는 zlib 머리 없는 raw deflate
    return c.compress(data) + c.flush()


def build_hwp(blocks: list[str | list[list[str]]], title: str = "") -> bytes:
    """blocks: 문단(str) 또는 표(행 목록). 압축된 HWP 5.0 문서 바이트를 돌려준다."""
    body = b"".join(paragraph(b) if isinstance(b, str) else table(b) for b in blocks)
    header = b"HWP Document File".ljust(32, b"\x00") + struct.pack("<II", 0x05010000, 0x1) + b"\x00" * 216
    docinfo = record(DOCUMENT_PROPERTIES, 0, struct.pack("<H", 1) + b"\x00" * 24)
    preview = "\n".join(b for b in blocks if isinstance(b, str))[:1000]
    streams = {"FileHeader": header, "DocInfo": deflate(docinfo), "BodyText/Section0": deflate(body),
               "PrvText": preview.encode("utf-16-le")}
    if title:
        streams["DocOptions/_LinkDoc"] = title.encode("utf-16-le")
    return build_cfb(streams)


# ---------------------------------------------------------------- OLE 복합 문서(CFB v3) 작성
SECTOR, MINI, CUTOFF = 512, 64, 4096
FREESECT, ENDOFCHAIN, FATSECT, NOSTREAM = 0xFFFFFFFF, 0xFFFFFFFE, 0xFFFFFFFD, 0xFFFFFFFF


def _key(name: str) -> tuple[int, str]:
    return len(name), name.upper()  # CFB 디렉터리 정렬: 이름 길이 → 대문자 비교


def build_cfb(streams: dict[str, bytes]) -> bytes:
    root = {"name": "Root Entry", "type": 5, "children": {}}
    for path, data in streams.items():
        node = root
        *dirs, leaf = path.split("/")
        for d in dirs:
            node = node["children"].setdefault(d, {"name": d, "type": 1, "children": {}})
        node["children"][leaf] = {"name": leaf, "type": 2, "data": data}

    entries: list[dict] = []

    def flatten(n: dict) -> None:
        n["id"] = len(entries)
        entries.append(n)
        for c in n.get("children", {}).values():
            flatten(c)
    flatten(root)
    for e in entries:
        e.update(left=NOSTREAM, right=NOSTREAM, child=NOSTREAM)

    def bst(items: list[dict]) -> int:
        if not items:
            return NOSTREAM
        mid = len(items) // 2
        items[mid]["left"], items[mid]["right"] = bst(items[:mid]), bst(items[mid + 1:])
        return items[mid]["id"]
    for e in entries:
        if "children" in e:
            e["child"] = bst(sorted(e["children"].values(), key=lambda x: _key(x["name"])))

    # 작은 스트림은 미니 스트림(64바이트 단위), 큰 스트림은 일반 섹터(512바이트 단위)
    mini, mini_fat, big = bytearray(), [], []
    for e in entries:
        if e["type"] != 2:
            continue
        data = e["data"]
        if len(data) < CUTOFF and data:
            start, n = len(mini) // MINI, math.ceil(len(data) / MINI)
            mini += data.ljust(n * MINI, b"\x00")
            mini_fat += [start + i + 1 for i in range(n - 1)] + [ENDOFCHAIN]
            e["start"], e["mini"] = start, True
        elif data:
            big.append(e)
        else:
            e["start"] = ENDOFCHAIN

    n_dir = math.ceil(len(entries) * 128 / SECTOR)
    n_mfat = math.ceil(len(mini_fat) * 4 / SECTOR)
    n_mstream = math.ceil(len(mini) / SECTOR)
    n_big = [math.ceil(len(e["data"]) / SECTOR) for e in big]
    n_other = n_dir + n_mfat + n_mstream + sum(n_big)
    n_fat = 1
    while n_fat * (SECTOR // 4) < n_fat + n_other:
        n_fat += 1

    fat: list[int] = [FATSECT] * n_fat
    def chain(n: int) -> int:
        start = len(fat)
        fat.extend([start + i + 1 for i in range(n - 1)] + [ENDOFCHAIN])
        return start
    dir_start = chain(n_dir)
    mfat_start = chain(n_mfat) if n_mfat else ENDOFCHAIN
    mstream_start = chain(n_mstream) if n_mstream else ENDOFCHAIN
    for e, n in zip(big, n_big):
        e["start"] = chain(n)
    fat += [FREESECT] * (n_fat * (SECTOR // 4) - len(fat))
    root["start"], root["size"] = mstream_start, len(mini)

    def dir_entry(e: dict) -> bytes:
        name = e["name"].encode("utf-16-le")
        size = e.get("size", len(e.get("data", b"")))
        return (name.ljust(64, b"\x00") + struct.pack("<HBB", len(name) + 2, e["type"], 1)
                + struct.pack("<III", e["left"], e["right"], e["child"]) + b"\x00" * 16 + struct.pack("<I", 0)
                + b"\x00" * 16 + struct.pack("<IQ", e.get("start", 0) if e["type"] != 1 else 0, size if e["type"] != 1 else 0))

    directory = b"".join(dir_entry(e) for e in entries).ljust(n_dir * SECTOR, b"\x00")
    difat = [i for i in range(n_fat)] + [FREESECT] * (109 - n_fat)
    header = (b"\xD0\xCF\x11\xE0\xA1\xB1\x1A\xE1" + b"\x00" * 16 + struct.pack("<HHHHH", 0x3E, 3, 0xFFFE, 9, 6)
              + b"\x00" * 6 + struct.pack("<IIIIIIIII", 0, n_fat, dir_start, 0, CUTOFF, mfat_start, n_mfat, ENDOFCHAIN, 0)
              + struct.pack("<109I", *difat))
    out = bytearray(header)
    out += struct.pack(f"<{len(fat)}I", *fat)
    out += directory
    if n_mfat:
        out += struct.pack(f"<{len(mini_fat)}I", *mini_fat).ljust(n_mfat * SECTOR, b"\xFF")
    out += bytes(mini).ljust(n_mstream * SECTOR, b"\x00")
    for e, n in zip(big, n_big):
        out += e["data"].ljust(n * SECTOR, b"\x00")
    return bytes(out)
