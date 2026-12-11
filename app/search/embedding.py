"""임베딩. (Day030 임베딩 모델 비교)

기본값은 API 키 없이 동작하는 '해시 임베딩'이다. 토큰을 해시로 768차원에 흩뿌려 정규화한다.
의미를 이해하지는 못하지만 결과가 항상 같아 실습·테스트·평가가 흔들리지 않는다.
실제 서비스에서는 embed() 를 가진 클래스만 바꿔 끼우면 된다(인터페이스 동일).

비교용으로 세 가지 변형을 둔다(eval/compare.py 의 recall@k 비교표):
- word   : 어절만 쓴다 — 조사가 붙으면 다른 단어가 된다('아리아의' ≠ '아리아')
- bigram : 어절 + 한글 2-gram — 조사 문제를 보완한다
- synonym: bigram + 사내 동의어 사전 — '월급'과 '급여', '출입증'과 '사원증'처럼 다른 표현을 가깝게 만든다(운영 기본값)
"""
from __future__ import annotations

import hashlib
import math

from .textutil import tokens, words

SYNONYMS = {
    "급여": "pay", "월급": "pay", "봉급": "pay", "연봉": "salary",
    "재택": "remote", "집에서": "remote", "원격": "remote",
    "법인카드": "corpcard", "회사 카드": "corpcard", "법카": "corpcard",
    "건강검진": "checkup", "검진": "checkup", "병원": "checkup",
    "연차": "leave", "휴가": "leave", "쉬는 날": "leave", "쉬는날": "leave",
    "vpn": "vpn", "회사망": "vpn", "외부에서": "vpn", "외부 접속": "vpn",
    "사원증": "badge", "출입증": "badge", "출입": "badge",
    "결혼": "family", "경조": "family", "출산": "family",
    "수습": "probation", "정규직": "probation", "신입": "newbie", "입사": "newbie",
}


class HashEmbedder:
    def __init__(self, mode: str = "synonym", dim: int = 768):
        self.mode, self.dim = mode, dim
        self.name = f"hash-{mode}-{dim} (mock)"

    def _idx(self, tok: str) -> tuple[int, float]:
        h = hashlib.md5(tok.encode("utf-8")).digest()
        return int.from_bytes(h[:4], "little") % self.dim, (1.0 if h[4] % 2 else -1.0)

    def embed(self, text: str) -> list[float]:
        toks = words(text) if self.mode == "word" else tokens(text)
        if self.mode == "synonym":
            low = text.lower()
            toks += [f"@{v}" for k, v in SYNONYMS.items() if k in low]
        vec = [0.0] * self.dim
        for t in toks:
            i, sign = self._idx(t)
            vec[i] += sign * (0.5 if t.startswith("#") else 1.0)
        norm = math.sqrt(sum(x * x for x in vec)) or 1.0
        return [x / norm for x in vec]


def cosine(a: list[float], b: list[float]) -> float:
    return sum(x * y for x, y in zip(a, b))
