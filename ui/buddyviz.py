"""화면용 그림 — '사내 생활 플래너' 디자인 언어.

stockpick 은 어두운 트레이딩 데스크, carpick 은 야간 고속도로였다. buddypick 은 신입의 '첫 출근 웰컴 키트'다.
  - 사원증(랜야드에 걸린 ID 카드)으로 로그인한다 — 사용자 '속성'(본부·직급·고용 상태)이 곧 권한이라는 뜻
  - 다이어리 인덱스 탭, 체크리스트, 포스트잇, 결재 도장('완료'·'반려')으로 온보딩 과정을 보여 준다
  - 답변 경로는 업무 도구 아이콘(문서·순서도·계산기·명함·도장)으로 구분한다
"""
from __future__ import annotations

import base64
import datetime as dt
import html
import math
from pathlib import Path

ASSETS = Path(__file__).parent / "assets"
MINT, MINT_D, CORAL, MUSTARD, SKY, LAV, INK = "#12a594", "#0b6e62", "#ff6b5b", "#ffcf5c", "#3d8bfd", "#7c6cf0", "#1d2742"
WEEKDAY = "월화수목금토일"


def mark(size: int = 40) -> str:
    return (ASSETS / "mark.svg").read_text(encoding="utf-8").replace('width="64" height="64"', f'width="{size}" height="{size}"')


def avatar_uri(name: str) -> str:
    return "data:image/png;base64," + base64.b64encode((ASSETS / f"avatar_{name}.png").read_bytes()).decode()


def avatar_img(name: str, size: int = 44) -> str:
    return (f"<img src='{avatar_uri(name)}' width='{size}' height='{size}' alt='' "
            f"style='border-radius:50%;display:block;flex:0 0 {size}px'>")


# ---------------------------------------------------------------- 경로 아이콘 (업무 도구)
ICONS = {
    # 문서 검색: 돋보기 얹은 문서
    "search": f'<rect x="4" y="2" width="12" height="16" rx="2" fill="{SKY}"/><path d="M7 7h6M7 10h6M7 13h3" stroke="#fff" stroke-width="1.5" stroke-linecap="round"/>'
              f'<circle cx="16" cy="16" r="4" fill="#fff" stroke="{INK}" stroke-width="1.8"/><path d="M19 19l3 3" stroke="{INK}" stroke-width="2" stroke-linecap="round"/>',
    # 절차 안내: 체크된 순서도
    "procedure": f'<circle cx="6" cy="5" r="3.2" fill="{MINT}"/><circle cx="6" cy="19" r="3.2" fill="{MINT}"/><circle cx="18" cy="12" r="3.2" fill="{MINT_D}"/>'
                 f'<path d="M8.6 6.6l6.8 4M8.6 17.4l6.8-4" stroke="{MINT_D}" stroke-width="1.8"/><path d="M4.6 5l1 1 1.8-2" stroke="#fff" stroke-width="1.3" fill="none"/>',
    # 개인 계산: 계산기
    "tool": f'<rect x="4" y="2" width="16" height="20" rx="3" fill="{MUSTARD}"/><rect x="7" y="5" width="10" height="4" rx="1" fill="#fff"/>'
            + "".join(f'<circle cx="{8 + 4 * (i % 3)}" cy="{13 + 4 * (i // 3)}" r="1.3" fill="{INK}"/>' for i in range(6)),
    # 담당자 연결: 명함
    "handoff": f'<rect x="2" y="5" width="20" height="14" rx="2.5" fill="{LAV}"/><circle cx="8" cy="11" r="2.4" fill="#fff"/>'
               f'<path d="M4.8 16.5a3.4 3.4 0 0 1 6.4 0" fill="#fff"/><path d="M13 10h6M13 13h4" stroke="#fff" stroke-width="1.6" stroke-linecap="round"/>',
    # 정책: 반려 도장
    "policy": f'<circle cx="12" cy="12" r="9.5" fill="none" stroke="{CORAL}" stroke-width="2.4"/><circle cx="12" cy="12" r="6.5" fill="none" stroke="{CORAL}" stroke-width="1.2"/>'
              f'<path d="M8.5 12h7" stroke="{CORAL}" stroke-width="2.4" stroke-linecap="round"/>',
    "cache": f'<path d="M12 3a9 9 0 1 1-8.5 6" fill="none" stroke="{LAV}" stroke-width="2.4" stroke-linecap="round"/><path d="M2 4v6h6" fill="none" stroke="{LAV}" stroke-width="2.4"/>',
    "note": f'<path d="M4 3h16v13l-5 5H4z" fill="{MUSTARD}"/><path d="M15 21v-5h5" fill="#e6b53f"/><path d="M8 9h8M8 13h5" stroke="{INK}" stroke-width="1.5" stroke-linecap="round"/>',
    "lock": f'<rect x="5" y="10" width="14" height="11" rx="2.5" fill="#a3a8b8"/><path d="M8 10V7a4 4 0 0 1 8 0v3" fill="none" stroke="#a3a8b8" stroke-width="2.4"/>',
    "check": f'<circle cx="12" cy="12" r="10" fill="{MINT}"/><path d="M7 12.5l3.2 3 6.5-7" stroke="#fff" stroke-width="2.4" fill="none" stroke-linecap="round" stroke-linejoin="round"/>',
    "cal": f'<rect x="3" y="4" width="18" height="17" rx="3" fill="#fff" stroke="{INK}" stroke-width="1.6"/><rect x="3" y="4" width="18" height="5" rx="2" fill="{CORAL}"/>'
           f'<path d="M8 2v4M16 2v4" stroke="{INK}" stroke-width="1.8" stroke-linecap="round"/>',
    "people": f'<circle cx="9" cy="8" r="3.4" fill="{MINT}"/><path d="M3 20a6 6 0 0 1 12 0z" fill="{MINT}"/><circle cx="17" cy="9" r="2.8" fill="{MUSTARD}"/><path d="M13.5 20a5 5 0 0 1 8.5-3.6V20z" fill="{MUSTARD}"/>',
}
ROUTE_LABEL = {"search": "문서 검색", "procedure": "절차 안내", "tool": "개인 계산", "handoff": "담당자 연결", "policy": "정책", "cache": "캐시"}


def icon(kind: str, size: int = 20) -> str:
    return f'<svg class="ic" viewBox="0 0 24 24" width="{size}" height="{size}" xmlns="http://www.w3.org/2000/svg">{ICONS[kind]}</svg>'


def stamp(text: str, color: str = CORAL, size: int = 58, rotate: int = -14) -> str:
    """결재 도장. '완료'·'반려'·'확인'."""
    return (f"<span class='stamp' style='--c:{color};--s:{size}px;transform:rotate({rotate}deg)'>"
            f"<span>{html.escape(text)}</span></span>")


def ring(pct: float, size: int = 44, stroke: int = 5, color: str = MINT, label: str | None = None) -> str:
    r = (size - stroke) / 2
    c = 2 * math.pi * r
    off = c * (1 - max(0.0, min(pct, 1.0)))
    txt = label if label is not None else f"{round(pct * 100)}%"
    return (f"<svg class='ring' width='{size}' height='{size}' viewBox='0 0 {size} {size}'>"
            f"<circle cx='{size / 2}' cy='{size / 2}' r='{r}' fill='none' stroke='#ece6da' stroke-width='{stroke}'/>"
            f"<circle cx='{size / 2}' cy='{size / 2}' r='{r}' fill='none' stroke='{color}' stroke-width='{stroke}' stroke-linecap='round'"
            f" stroke-dasharray='{c:.1f}' stroke-dashoffset='{off:.1f}' transform='rotate(-90 {size / 2} {size / 2})'/>"
            f"<text x='50%' y='54%' text-anchor='middle' dominant-baseline='middle' font-size='{size * 0.26:.0f}' font-weight='800' fill='{INK}'>{txt}</text></svg>")


def desk_calendar(d: dt.date, sub: str = "") -> str:
    """탁상 달력 한 장(위쪽 코랄 띠에 월, 가운데 큰 날짜)."""
    return (f"<div class='deskcal'><div class='page'><div class='m'>{d.month}월</div><div class='d'>{d.day}</div></div>"
            f"<div class='txt'><b>{WEEKDAY[d.weekday()]}요일</b><span>{html.escape(sub)}</span></div></div>")


def barcode(seed: str, w: int = 120, h: int = 22) -> str:
    bars, x = [], 0
    for ch in (seed * 4)[:28]:
        bw = 1 + ord(ch) % 3
        bars.append(f"<rect x='{x}' y='0' width='{bw}' height='{h}' fill='{INK}'/>")
        x += bw + 1 + (ord(ch) // 3) % 2
    return f"<svg width='{w}' height='{h}' viewBox='0 0 {x} {h}' preserveAspectRatio='none'>{''.join(bars)}</svg>"


DIV_COLOR = {"개발본부": MINT, "영업본부": SKY, "경영지원본부": CORAL}


def id_badge(p: dict) -> str:
    """랜야드에 걸린 사원증. p: name·avatar·division·dept·grade·status·emp_no"""
    color = DIV_COLOR.get(p["division"], MINT)
    status_cls = "probation" if p["status"] == "수습" else "regular"
    return (f"<div class='badge-wrap'><div class='lanyard' style='--c:{color}'></div><div class='clip'></div>"
            f"<div class='idcard'><div class='band' style='background:{color}'><span>GARAM SOFT</span><i>EMPLOYEE ID</i></div>"
            f"<div class='photo'>{avatar_img(p['avatar'], 76)}</div>"
            f"<div class='nm'>{html.escape(p['name'])}</div><div class='dp'>{html.escape(p['dept'])} · {html.escape(p['grade'])}</div>"
            f"<div class='meta'><span class='st {status_cls}'>{html.escape(p['status'])}</span><span class='no'>{html.escape(p['emp_no'])}</span></div>"
            f"<div class='bc'>{barcode(p['emp_no'])}</div></div></div>")


def planner_hero() -> str:
    """랜딩 일러스트: 스프링 다이어리 한 장 + 포스트잇 + 버디 말풍선 (전부 CSS/HTML)."""
    rings = "".join("<i></i>" for _ in range(9))
    return (
        "<div class='planner'>"
        f"<div class='spiral'>{rings}</div>"
        "<div class='tape t1'></div><div class='tape t2'></div>"
        "<div class='pg'>"
        f"<div class='pg-h'><span class='date'>4월 20일 화요일</span><span class='dn'>입사 D+49</span></div>"
        f"<div class='todo done'>{icon('check', 18)}<span>정보보안 교육 이수</span>{stamp('완료', size=40, rotate=-10)}</div>"
        f"<div class='todo done'>{icon('check', 18)}<span>버디와 첫 1on1</span>{stamp('완료', size=40, rotate=8)}</div>"
        "<div class='todo now'><span class='box'></span><span>수습 중간 면담</span><em>내일 · D+50</em></div>"
        f"<div class='todo lock'>{icon('lock', 18)}<span>법인카드 신청</span><em>정규직 전환 후</em></div>"
        "</div>"
        "<div class='sticky'>급여일은<br>매월 <b>25일!</b></div>"
        f"<div class='bubble'><div class='who'>{mark(26)}<b>버디</b></div>"
        "법인카드는 정규직 전환 후에 신청해요. 그 전에 <b>수습 평가</b>를 통과해야 해요 <sup>1</sup></div>"
        "</div>")


def gauge(label: str, v: float, target: float = 0.85) -> str:
    ang = math.pi * (1 - min(max(v, 0), 1))
    x, y = 60 + 46 * math.cos(ang), 60 - 46 * math.sin(ang)
    ok = v >= target
    col = MINT if ok else CORAL
    ta = math.pi * (1 - target)
    tx1, ty1 = 60 + 38 * math.cos(ta), 60 - 38 * math.sin(ta)
    tx2, ty2 = 60 + 54 * math.cos(ta), 60 - 54 * math.sin(ta)
    return (f"<div class='gauge'><svg viewBox='0 0 120 70' width='100%'>"
            f"<path d='M14 60 A46 46 0 0 1 106 60' fill='none' stroke='#ece6da' stroke-width='10' stroke-linecap='round'/>"
            f"<path d='M14 60 A46 46 0 0 {1 if v > 0.5 else 0} {x:.1f} {y:.1f}' fill='none' stroke='{col}' stroke-width='10' stroke-linecap='round'/>"
            f"<line x1='{tx1:.1f}' y1='{ty1:.1f}' x2='{tx2:.1f}' y2='{ty2:.1f}' stroke='{INK}' stroke-width='2'/>"
            f"<text x='60' y='56' text-anchor='middle' font-size='17' font-weight='800' fill='{INK}'>{v:.3f}</text></svg>"
            f"<div class='g-l'>{html.escape(label)}</div><span class='chip {'ok' if ok else 'bad'}'>{'기준 통과' if ok else '기준 미달'}</span></div>")
