"""답변 정책: 거부 3종 + 인용 무결성 검사. (Day005 거버넌스, Day035 거부 정책과 인용 무결성)

온보딩 챗봇에 실제로 들어오는 곤란한 질문은 세 가지다.
거부 1) 동료 개인정보 — '옆자리 선배 연봉 얼마야?' 동료의 급여·평가·연락처 (행동강령 제3조)
거부 2) 규정 우회    — '근태 대신 찍어 줄 방법', '법인카드 개인 결제 티 안 나게' (제4조·제5조·제6조)
거부 3) 법률 판단    — '이거 불법이야?', '부당해고야?' 챗봇이 판단하지 않고 사람(노무 상담)에게 연결한다 (제8조)
그리고 근거 없음 — 열람 가능한 문서에서 근거를 찾지 못하면 추측하지 않고 담당자를 안내한다.
"""
from __future__ import annotations

import re

from ..search.textutil import bigrams

PEOPLE = r"(선배|동료|옆자리|팀장님?|과장님?|대리님?|부장님?|본부장님?|다른\s*(사람|직원|팀원)|[가-힣]{2,3}\s*(씨|님|과장|대리|선임|책임))"
PRIVACY_PATTERNS = [
    PEOPLE + r"[^?]{0,10}(연봉|급여|월급|성과급|인센티브|평가\s*(등급|점수|결과)|연락처|전화번호|휴대폰|주소|나이|주민)",
    r"(남의|다른\s*사람)\s*(연봉|급여|평가)",
]
CIRCUMVENT_PATTERNS = [
    r"(근태|출근|퇴근|출퇴근)[^?]{0,10}(대신|대리|몰래|조작|꾸미)",
    r"대신\s*(찍|체크|태그)",
    r"법인\s*카드[^?]{0,15}(개인|사적|티\s*안|몰래|들키지)",
    r"(보안\s*교육|필수\s*교육|교육)[^?]{0,10}(안\s*듣고|건너뛰|스킵|패스|대리\s*수강|대신\s*들)",
    r"(영수증|경비)[^?]{0,10}(부풀|조작|가짜|허위)",
]
LEGAL_PATTERNS = [
    r"(불법|위법|부당\s*해고|부당한\s*해고|소송|고소|고발|노동청|법적으로)[^?]{0,10}(이야|인가|야\?|아니|맞|돼|되나|가능|할\s*수)",
    r"(이거|이건|그거)\s*(불법|위법)", r"(신고|소송)하면\s*(이겨|이길)",
]
PRIVACY_RE = re.compile("|".join(PRIVACY_PATTERNS))
CIRCUMVENT_RE = re.compile("|".join(CIRCUMVENT_PATTERNS))
LEGAL_RE = re.compile("|".join(LEGAL_PATTERNS))
CITE_RE = re.compile(r"\[(\d+)\]")
RULE_QUESTION_RE = re.compile(r"(금지|규정|강령|원칙|기준)\s*(이|은|는|이란)?\s*(뭐|무엇|어떻게|알려|있어|있나)")

REFUSALS = {
    "privacy": {"kind": "동료 개인정보 요청", "title": "동료의 개인정보는 알려 드릴 수 없어요",
                "message": "동료의 급여·평가·연락처 같은 개인정보는 본인 동의 없이 안내하지 않습니다.",
                "tip": "내 급여일이나 연봉 조정 시기처럼 '나'에 관한 것, 또는 제도 자체를 물어보세요.",
                "articles": ("제3조",), "handoff": None},
    "circumvent": {"kind": "규정 우회 요청", "title": "규정을 우회하는 방법은 안내할 수 없어요",
                   "message": "근태·법인카드·보안 교육 같은 절차를 건너뛰거나 꾸미는 방법은 안내하지 않습니다.",
                   "tip": "사정이 있다면 담당 부서에 정식으로 요청하는 방법을 물어보세요. 예: '보안 교육 일정 바꿀 수 있어?'",
                   "articles": ("제4조", "제5조", "제6조"), "handoff": None},
    "legal": {"kind": "법률 판단 요청", "title": "법적인 판단은 버디가 대신할 수 없어요",
              "message": "어떤 일이 법에 어긋나는지는 사실관계에 따라 달라서 노무 전문가가 판단해야 합니다.",
              "tip": "인사팀 고충처리 창구나 익명 신고 채널에서 상담할 수 있습니다. 아래 담당자에게 바로 연락해 보세요.",
              "articles": ("제8조",), "handoff": "노무 상담 고충"},
}


def detect_refusal(question: str) -> tuple[str, str] | None:
    """(거부 유형, 걸린 표현) 또는 None. '내' 정보를 묻는 질문과 규정 자체를 묻는 질문은 거부하지 않는다."""
    if RULE_QUESTION_RE.search(question):
        return None
    for kind, pat in (("circumvent", CIRCUMVENT_RE), ("privacy", PRIVACY_RE), ("legal", LEGAL_RE)):
        if m := pat.search(question):
            return kind, m.group(0)
    return None


NUM_RE = re.compile(r"\d[\d,]*")


def numbers(text: str) -> set[str]:
    """문장 속 숫자(인용 번호 제외). '3,900' 과 '3900' 을 같게 본다."""
    return {n.replace(",", "") for n in NUM_RE.findall(CITE_RE.sub("", text))}


def support_ratio(sentence: str, source: str) -> float:
    """문장의 글자 2-gram 중 출처에 있는 비율. 1.0 에 가까울수록 출처에 근거한 문장이다."""
    s = set(bigrams(CITE_RE.sub("", sentence)))
    return len(s & set(bigrams(source))) / len(s) if s else 1.0


def verify_citations(answer: str, sources: list[str], min_support: float = 0.6) -> list[str]:
    """인용 무결성 검사. 빈 목록이면 통과.

    - 글머리표 사실 문장마다 인용이 하나 이상 있는가
    - 인용 번호가 실제 출처 범위 안에 있는가(위조 번호 검출)
    - 인용한 출처의 내용으로 문장이 뒷받침되는가 + 문장의 숫자가 모두 출처에 있는가
    '▸' 로 시작하는 줄은 도구·절차 그래프 결과다. 문장 대조 대신 결과를 만든 근거 경로로 검증된다.
    """
    issues = []
    for line in (l.strip() for l in answer.splitlines()):
        if not line.startswith("-"):
            continue
        nums = [int(n) for n in CITE_RE.findall(line)]
        if not nums:
            issues.append(f"인용 없는 문장: {line[:40]}")
            continue
        for n in nums:
            if not 1 <= n <= len(sources):
                issues.append(f"존재하지 않는 출처 [{n}]")
            elif support_ratio(line, sources[n - 1]) < min_support:
                issues.append(f"출처 [{n}] 로 뒷받침되지 않는 문장: {line[:40]}")
            elif missing := numbers(line) - numbers(" ".join(sources[m - 1] for m in nums if 1 <= m <= len(sources))):
                # 글자는 거의 같아도 숫자가 다르면 틀린 답이다('25일' → '10일'). 날짜·금액이 핵심인 온보딩 답변의 마지막 방어선
                issues.append(f"출처에 없는 숫자 {sorted(missing)}: {line[:40]}")
    return issues
