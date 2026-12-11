"""Day024~029: HWP 바이너리·HWPX·DOCX·CSV 파싱, 구역 권한, 마스킹, 청킹"""
import struct
import sys
from pathlib import Path

import pytest

from app.config import settings
from app.ingest.chunking import fixed, recursive
from app.ingest.hwp import HwpError, decode_text, read_hwp
from app.ingest.masking import mask_pii
from app.ingest.parsers import parse_csv, parse_docx, parse_hwp, parse_hwpx, parse_markdown

sys.path.insert(0, str(settings.data_dir))
from hwp_writer import build_cfb, build_hwp  # noqa: E402

RAW = settings.data_dir / "raw"


def test_hwp_binary_articles_and_table():
    doc = read_hwp(RAW / "rules/hr_rules.hwp")
    assert doc.version == "5.1.0.0" and doc.compressed and doc.source == "BodyText"
    assert any(p.startswith("제9조(연차 유급휴가)") for p in doc.paragraphs)
    assert doc.tables[0][0] == ["구분", "휴가 일수", "경조금"] and doc.tables[0][1] == ["본인 결혼", "5일", "100만 원"]
    els = parse_hwp(RAW / "rules/hr_rules.hwp")
    rows = [e for e in els if e.kind == "table_row"]
    assert rows[0].heading == "경조 휴가 표 — 본인 결혼"  # 표 이름은 본문의 '아래 경조 휴가 표' 언급에서 온다
    assert "제16조(징계 절차)" in {e.heading for e in els}


def test_hwp_roundtrip_large_record_and_control_chars(tmp_path: Path):
    long = "가" * 3000  # 레코드 크기 0xFFF 이상 → 확장 크기 필드 경로
    p = tmp_path / "t.hwp"
    p.write_bytes(build_hwp(["제1조(목적) 짧은 문단", long, [["a", "b"], ["1", "2"]]]))
    doc = read_hwp(p)
    assert doc.paragraphs[1] == long and doc.tables == [[["a", "b"], ["1", "2"]]]
    # 제어 문자: 줄바꿈(10)은 공백, 표 컨트롤(11)은 8 WCHAR 를 통째로 건너뛴다
    data = "앞".encode("utf-16-le") + struct.pack("<H", 10) + struct.pack("<8H", 11, 0, 0, 0, 0, 0, 0, 11) + "뒤".encode("utf-16-le")
    assert decode_text(data) == "앞 뒤"


def test_hwp_rejects_encrypted_distribution_and_legacy(tmp_path: Path):
    head = b"HWP Document File".ljust(32, b"\x00")
    for flag, word in ((0x2, "암호"), (0x4, "배포용")):
        p = tmp_path / f"f{flag}.hwp"
        p.write_bytes(build_cfb({"FileHeader": head + struct.pack("<II", 0x05010000, 0x1 | flag) + b"\x00" * 216}))
        with pytest.raises(HwpError, match=word):
            read_hwp(p)
    legacy = tmp_path / "old.hwp"
    legacy.write_bytes(b"HWP Document File V3.00 \x1a\x01\x02\x03\x04\x05")
    with pytest.raises(HwpError, match="3.0"):
        read_hwp(legacy)


def test_hwp_falls_back_to_preview_text(tmp_path: Path):
    head = b"HWP Document File".ljust(32, b"\x00") + struct.pack("<II", 0x05010000, 0x1) + b"\x00" * 216
    p = tmp_path / "broken.hwp"
    p.write_bytes(build_cfb({"FileHeader": head, "BodyText/Section0": b"not-deflate",
                             "PrvText": "미리보기 첫 줄\r\n둘째 줄".encode("utf-16-le")}))
    doc = read_hwp(p)
    assert doc.source == "PrvText" and doc.paragraphs == ["미리보기 첫 줄", "둘째 줄"]


def test_hwpx_docx_csv():
    w = parse_hwpx(RAW / "welfare/benefits.hwpx")
    assert any(e.heading == "제2조(건강검진)" and "90일" in e.text for e in w)
    assert any(e.heading == "복지포인트 사용처 표 — 현금 전환" for e in w)
    d = parse_docx(RAW / "it/it_guide.docx")
    assert {"VPN 신청", "운영 DB 접근"} <= {e.heading for e in d}
    assert any(e.kind == "table_row" and "gw.garamsoft.local" in e.text for e in d)
    c = parse_csv(RAW / "onboarding/checklist.csv")
    assert len(c) == 16 and c[0].text.startswith("과제ID: T01")  # BOM 이 벗겨져 첫 열 이름이 깨지지 않는다


def test_markdown_section_acl():
    els = parse_markdown(RAW / "onboarding/guide.md")
    acl = {e.heading: e.acl for e in els}
    assert acl["버디 매니저 안내(팀장용)"] == "직급>=팀장" and acl["사원증"] is None


def test_section_acl_from_manifest(index):
    band = [c for c in index.chunks if c.heading.startswith("연봉 밴드 표")]
    assert band and all(c.policy_label == "직급>=팀장 · 인사팀" and c.restricted for c in band)
    db = next(c for c in index.chunks if c.heading == "운영 DB 접근")
    assert db.policy_label == "본부=개발본부 · 직급>=팀장"


def test_mask_pii_with_trailing_particle():
    text, counts = mask_pii("주민 990315-2345678은 본인 확인용, 새 계좌 110-23-456789로 변경, 연락처 010-3456-7890, 내선 2101")
    assert counts == {"주민등록번호": 1, "계좌번호": 1, "휴대전화": 1}
    assert "2345678" not in text and "456789" not in text and "내선 2101" in text  # 내선은 업무 연락처라 남긴다


def test_no_raw_pii_in_index(index):
    import re
    raw = re.compile(r"01[016789]-\d{3,4}-\d{4}|\d{3}-\d{2}-\d{6}|\d{6}-[1-4]\d{6}|newbie01@")
    assert not any(raw.search(c.text) for c in index.chunks)
    assert index.docs["HR-CONSULT"].masked == {"주민등록번호": 1, "휴대전화": 1, "이메일": 1, "계좌번호": 1}
    assert index.docs["CONTACTS"].masked == {"휴대전화": 10}


def test_chunking():
    text = "첫 문장입니다. 둘째 문장입니다. " * 20
    assert all(len(c) <= 200 for c in recursive(text, 200))
    assert all(c.endswith("입니다.") for c in recursive(text, 200))
    with pytest.raises(ValueError):
        fixed(text, 100, 100)
