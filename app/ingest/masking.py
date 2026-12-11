"""개인정보 마스킹. 색인 전에 지워서 검색·답변 어디에도 원문이 남지 않게 한다. (Day029)

인사 상담 기록·담당자 명단에는 주민등록번호·급여 계좌·개인 휴대전화·개인 메일이 섞여 있다.
사내 내선 번호(4자리)는 업무 연락처라 가리지 않는다 — 담당자 연결 기능이 내선을 안내해야 하기 때문이다.

주의: 경계를 `\\b` 로 잡으면 안 된다. 파이썬 정규식에서 한글은 '단어 문자'라서
'880512-2345678은' 처럼 숫자 바로 뒤에 조사가 붙으면 `\\b` 가 성립하지 않아 마스킹이 통째로 빠진다.
그래서 '앞뒤에 숫자가 없음'(?<!\\d)(?!\\d) 으로 경계를 잡는다.
"""
from __future__ import annotations

import re

PATTERNS = [
    ("주민등록번호", re.compile(r"(?<!\d)\d{6}-[1-4]\d{6}(?!\d)"), "******-*******"),
    ("계좌번호", re.compile(r"(?<!\d)\d{3}-\d{2}-\d{6}(?!\d)"), "***-**-******"),
    ("휴대전화", re.compile(r"(?<!\d)01[016789]-\d{3,4}-\d{4}(?!\d)"), "010-****-****"),
    ("이메일", re.compile(r"[\w.+-]+@[\w-]+\.[A-Za-z][\w.]*"), "***@***"),
]


def mask_pii(text: str) -> tuple[str, dict[str, int]]:
    counts: dict[str, int] = {}
    for name, pat, repl in PATTERNS:
        text, n = pat.subn(repl, text)
        if n:
            counts[name] = n
    return text, counts
