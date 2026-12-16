"""buddypick 화면 부품 — 디자인 자산 · 아이콘 · 온보딩 메트로 노선 · 사원증 · 계기판. 모든 동적 텍스트는 esc() 를 거친다(OWASP LLM05).

디자인 콘셉트 '온보딩 메트로': 입사 첫날부터 정규직 전환까지를 지하철 노선 하나로 본다.
  - 상단 고정 '노선 안내판'에 지금 내가 있는 역(D+N)이 깜빡인다
  - 내 온보딩은 세로 노선도(역 = 단계, 정차역 = 과제), 로그인은 개찰구에 사원증을 태그하는 화면
  - 답변 경로 다섯 가지는 업무 도구 아이콘(문서 검색·노선·계산기·명함·도장)과 색으로 구분한다
- load_assets(): 웹폰트(눈누 Pretendard·Paperlogy, 구글 Outfit·JetBrains Mono·Gaegu)·Font Awesome → theme.css → tailwind.css
- show(): HTML 조각을 그린다(st.markdown). 인라인 SVG(링·게이지·바코드)를 지우지 않도록 st.html 대신 마크다운 경로를 쓴다.
"""
from __future__ import annotations

import base64
import datetime as dt
import html
import math
from pathlib import Path

import streamlit as st

UI = Path(__file__).resolve().parent
ASSETS = UI / "assets"
WEB_FONTS = ("https://cdn.jsdelivr.net/gh/orioncactus/pretendard@v1.3.9/dist/web/variable/pretendardvariable-dynamic-subset.min.css",
             "https://fonts.googleapis.com/css2?family=Outfit:wght@500;600;700;800&family=JetBrains+Mono:wght@500;700&family=Gaegu:wght@700&display=swap",
             "https://cdnjs.cloudflare.com/ajax/libs/font-awesome/6.7.2/css/all.min.css")
NOONNU = "https://cdn.jsdelivr.net/gh/projectnoonnu/2408-3@1.0"   # 눈누 · Paperlogy(제목용)
WEEK = "월화수목금토일"
INK = "#101828"

# ---------------------------------------------------------------- 사진 (Unsplash 무료 라이선스)
IMG = {"welcome": "1600880292203-757bb62b4baf", "mentor": "1531482615713-2afd69097998", "workshop": "1552664730-d307ca884978",
       "team": "1522071820081-009f0129c71c", "office": "1606857521015-7f9fcf423740", "desk": "1519389950473-47ba0277781c",
       "hands": "1600880292089-90a7e086ee0c", "talk": "1556761175-5973dc0f32e7"}


def unsplash(key: str, w: int = 1200, h: int | None = None, q: int = 75) -> str:
    return f"https://images.unsplash.com/photo-{IMG[key]}?auto=format&fit=crop&w={w}{f'&h={h}' if h else ''}&q={q}"


# 맨 위로 버튼(푸터의 data-totop) — Streamlit 은 window 가 아니라 stMain 이 스크롤하므로 가장 가까운 스크롤 컨테이너를 올린다.
# DOMPurify 가 onclick 속성을 지우므로 문서에 위임 리스너를 한 번만 심는다(세션마다 window 플래그로 중복 방지). 담긴 요소는 theme.css 가 숨긴다.
TOTOP_JS = """<script id="totop-js">(() => {
  if (window.__totop) return; window.__totop = true;
  document.addEventListener("click", (ev) => {
    const btn = ev.target.closest && ev.target.closest("[data-totop]");
    if (!btn) return;
    ev.preventDefault();
    const behavior = window.matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth";
    for (let n = btn.parentElement; n && n !== document.documentElement; n = n.parentElement) {
      const oy = getComputedStyle(n).overflowY;
      if ((oy === "auto" || oy === "scroll" || oy === "overlay") && n.scrollHeight > n.clientHeight + 1) { n.scrollTo({top: 0, behavior}); return; }
    }
    window.scrollTo({top: 0, behavior});
  });
})();</script>"""


# 모바일 시스템 상태 서랍(theme.css .bp-sys)을 닫을 때도 부드럽게. Streamlit 팝오버는 바깥을 누르는 순간 요소를 지워 CSS 로는 닫힘을 그릴 수 없다.
# 그래서 서랍이 열려 있을 때 바깥 탭을 라이브러리보다 먼저(캡처 단계) 받아 막고, data-closing 으로 닫힘 애니메이션을 재생한 뒤 Esc 로 닫는다.
# Streamlit 내부(팝오버가 Esc 로 닫힘)에 기대므로, Esc 로 안 닫히면 펼친 버튼을 다시 눌러 닫는다 — 최악이어도 지금처럼 바로 닫힌다.
# 폰 폭(640px 이하)에서만, 모션 줄이기 설정이면 가로채지 않는다(바로 닫힘). 담긴 요소는 theme.css 가 숨긴다.
DRAWER_JS = """<script id="drawer-js">(() => {
  if (window.__bpDrawer) return; window.__bpDrawer = true;
  const phone = window.matchMedia("(max-width: 640px)"), calm = window.matchMedia("(prefers-reduced-motion: reduce)");
  let bypass = false;
  const openDrawer = () => document.querySelector('[data-testid="stPopoverBody"]:has(.bp-sys)');
  const outside = (ev) => {
    if (bypass || !phone.matches || calm.matches) return null;
    const d = openDrawer();
    return d && !d.contains(ev.target) ? d : null;
  };
  const close = (d) => {
    if (d.dataset.closing) return;
    d.dataset.closing = "1";
    let fired = false;
    const finish = () => {
      if (fired) return; fired = true;
      document.dispatchEvent(new KeyboardEvent("keydown", {key: "Escape", code: "Escape", keyCode: 27, bubbles: true}));
      setTimeout(() => {
        if (!d.isConnected) return;
        const btn = document.querySelector('[data-testid="stPopoverButton"][aria-expanded="true"]');
        bypass = true; btn ? btn.click() : delete d.dataset.closing; bypass = false;
      }, 300);
    };
    d.addEventListener("animationend", finish, {once: true});
    setTimeout(finish, 450);
  };
  for (const type of ["pointerdown", "mousedown", "touchstart", "click"]) {
    document.addEventListener(type, (ev) => {
      const d = outside(ev);
      if (!d) return;
      ev.stopPropagation();
      if (ev.cancelable) ev.preventDefault();
      if (type === "pointerdown" || type === "touchstart") close(d);
    }, {capture: true, passive: false});
  }
})();</script>"""


def load_assets() -> None:
    """웹폰트·아이콘(@import) → 디자인 시스템(theme.css) → Tailwind 유틸리티. 스타일만 있는 st.html 은 공간을 차지하지 않는다."""
    faces = "".join(f"@font-face{{font-family:'Paperlogy';src:url('{NOONNU}/Paperlogy-{n}.woff2') format('woff2');font-weight:{w};font-display:swap}}"
                    for n, w in (("6SemiBold", 600), ("8ExtraBold", 800)))
    st.html("<style>" + "".join(f'@import url("{u}");' for u in WEB_FONTS) + faces + "</style>")
    st.html(UI / "theme.css")
    st.html(UI / "tailwind.css")
    st.html(TOTOP_JS, unsafe_allow_javascript=True)
    st.html(DRAWER_JS, unsafe_allow_javascript=True)


def totop() -> str:
    """푸터의 맨 위로 버튼 — 꾸밈은 theme.css 의 .bp-top, 동작은 TOTOP_JS."""
    return ('<button type="button" class="bp-top" data-totop aria-label="맨 위로 이동" title="맨 위로"><span class="bp-top-st" aria-hidden="true"><i class="fa-solid fa-arrow-up"></i></span><span class="bp-top-tx"><b>출발역으로</b><small>Back to top</small></span></button>')


def show(markup: str, container=None) -> None:
    """HTML 조각을 그린다. 줄바꿈은 &#10; 로 바꿔 한 줄 HTML 블록으로 만든다(마크다운이 문단·코드 블록으로 해석하지 않게)."""
    (container or st).markdown("<div class='bp-html'>" + markup.replace("\n", "&#10;") + "</div>", unsafe_allow_html=True)


def esc(s) -> str:
    return html.escape(str(s if s is not None else ""), quote=True)


def icon(name: str, cls: str = "") -> str:
    style = "fa-regular" if name.startswith("r:") else "fa-solid"
    return f"<i class='{style} {name.split(':')[-1]} {cls}' aria-hidden='true'></i>"


def mark_img(size: int = 34) -> str:
    b = base64.b64encode((ASSETS / "mark.svg").read_bytes()).decode()
    return f"<img src='data:image/svg+xml;base64,{b}' width='{size}' height='{size}' alt='버디' style='display:block'/>"


def brand(size: int = 36, dark: bool = False, sub: str = "") -> str:
    tc = "text-white" if dark else "text-ink"
    return (f"<div class='flex items-center gap-2.5'>{mark_img(size)}<div class='leading-none'>"
            f"<div class='font-num text-[1.35rem] font-extrabold tracking-tight {tc}'>buddy<span class='text-brand'>pick</span>"
            f"<span class='ml-1.5 rounded bg-brand px-1.5 py-0.5 align-middle font-sans text-[.6rem] font-extrabold tracking-widest text-white'>RAG</span></div>"
            + (f"<div class='mt-1 text-[.66rem] font-bold tracking-wide {'text-white/60' if dark else 'text-sub'}'>{esc(sub)}</div>" if sub else "")
            + "</div></div>")


def avatar_uri(name: str) -> str:
    return "data:image/png;base64," + base64.b64encode((ASSETS / f"avatar_{name}.png").read_bytes()).decode()


def avatar_img(name: str, size: int = 44, ring: str = "") -> str:
    return (f"<img src='{avatar_uri(name)}' width='{size}' height='{size}' alt='' class='block flex-none rounded-full {ring}' "
            f"style='width:{size}px;height:{size}px'>")


TONE = {"gray": "bg-cloud text-ink-2", "brand": "bg-brand-soft text-brand-dark", "coral": "bg-coral-soft text-coral-dark",
        "honey": "bg-honey-soft text-honey-dark", "cobalt": "bg-cobalt-soft text-cobalt-dark", "grape": "bg-grape-soft text-grape-dark",
        "night": "bg-night text-white", "outline": "bg-white text-sub ring-1 ring-inset ring-line",
        "glass": "bg-white/10 text-white ring-1 ring-inset ring-white/20"}
ICO_TONE = {"brand": "bg-brand-soft text-brand-dark", "coral": "bg-coral-soft text-coral-dark", "honey": "bg-honey-soft text-honey-dark",
            "cobalt": "bg-cobalt-soft text-cobalt-dark", "grape": "bg-grape-soft text-grape-dark", "gray": "bg-cloud text-ink-2",
            "night": "bg-night text-white"}


def pill(text: str, tone: str = "gray", ico: str = "", dot: bool = False) -> str:
    lead = "<i class='bp-dot'></i>" if dot else icon(ico, "text-[.7em]") if ico else ""
    return f"<span class='bp-pill {TONE.get(tone, TONE['gray'])}'>{lead}{esc(text)}</span>"


def policy_tag(text: str) -> str:
    return (f"<span class='inline-flex items-center gap-1 rounded-md border border-dashed border-line bg-paper px-1.5 py-0.5 font-sans "
            f"text-[.74rem] font-semibold leading-tight tracking-[-.01em] text-ink-2'>{icon('fa-key', 'text-[.62rem] text-muted')}{esc(text)}</span>")


# ---------------------------------------------------------------- 답변 경로 다섯 가지
ROUTE = {"search": ("문서 검색", "fa-magnifying-glass", "cobalt"), "procedure": ("절차 안내", "fa-route", "brand"),
         "tool": ("개인 계산", "fa-calculator", "honey"), "handoff": ("담당자 연결", "fa-address-card", "grape"),
         "policy": ("정책", "fa-stamp", "coral"), "cache": ("캐시 적중", "fa-bolt", "gray")}
ROUTES = [("search", "규정·가이드 질문은 BM25·벡터·절차 그래프 3채널로 찾아 출처와 함께 답해요"),
          ("procedure", "'○○ 하려면 뭐부터?'는 선행 과제를 거슬러 올라가 순서와 내 날짜로 알려 줘요"),
          ("tool", "연차·수습 종료일·마감일·이용 자격은 내 입사일과 고용 상태로 계산해요"),
          ("handoff", "자료에 없으면 지어내지 않고, 물어볼 담당자와 내선을 찾아 줘요"),
          ("policy", "동료 개인정보·규정 우회·법률 판단은 행동강령을 인용해 멈춰요")]


def route_badge(route: str) -> str:
    label, ico, tone = ROUTE.get(route, ROUTE["policy"])
    return pill(label, tone, ico)


def route_cards(cols: str = "grid-cols-1 sm:grid-cols-2 xl:grid-cols-5") -> str:
    return (f"<div class='grid gap-3 {cols}'>" + "".join(
        f"<div class='bp-card p-4 transition hover:-translate-y-0.5 hover:shadow-lift'><span class='bp-ico mb-3 {ICO_TONE[ROUTE[k][2]]}'>{icon(ROUTE[k][1])}</span>"
        f"<div class='text-[.95rem] font-extrabold text-ink'>{ROUTE[k][0]}</div><p class='mb-0 mt-1 text-[.8rem] leading-relaxed text-sub'>{esc(d)}</p></div>"
        for k, d in ROUTES) + "</div>")


# ---------------------------------------------------------------- 온보딩 메트로 노선
PHASES = [(0, 0, "입사 첫날", "#FF6B5B", "fa-door-open", "근로계약 · 사원증 · 노트북"),
          (1, 7, "첫 주", "#F5A524", "fa-mug-hot", "보안 교육 · VPN · 버디 1on1"),
          (8, 30, "첫 달", "#12A594", "fa-laptop-code", "개발 서버 · CRM 계정"),
          (31, 91, "수습 기간", "#3D7BFD", "fa-user-clock", "중간 면담 · 수습 평가 · 검진"),
          (92, 10 ** 6, "정규직 전환", "#7C5CF0", "fa-flag-checkered", "법인카드 · 재택근무 · 온콜")]


def phase_index(day_n: int, status: str = "수습") -> int:
    """지금 역. 정규직(경력 입사로 수습 면제)은 입사 일수와 상관없이 '정규직 전환' 역에 있다."""
    day_idx = next(i for i, (lo, hi, *_) in enumerate(PHASES) if lo <= day_n <= hi)
    return len(PHASES) - 1 if status == "정규" and day_n >= 1 else day_idx


def metro_line(day_n: int, big: bool = False, done_all: bool = False, status: str = "수습") -> str:
    """노선 안내판. 지난 역은 색으로 채우고, 지금 역은 맥박 링, 다음 역은 회색 점선. big=True 는 랜딩용(역 설명 포함)."""
    cur = len(PHASES) if done_all else phase_index(day_n, status)
    out = []
    for i, (lo, _hi, name, color, ico, desc) in enumerate(PHASES):
        state = "past" if i < cur else "now" if i == cur else "next"
        if i:
            out.append(f"<span class='mseg {'on' if i <= cur else ''}' style='--c:{PHASES[i - 1][3]};--c2:{color}'></span>")
        tag = f"<em>D+{day_n} 지금 여기</em>" if state == "now" and big else ""
        sub = (f"<small>{esc(desc)}</small>" if big else f"<small class='here'>D+{day_n} 지금</small>" if state == "now"
               else f"<small>D+{lo}</small>")
        out.append(f"<span class='mst {state}' style='--c:{color}'><i class='mdot'>{icon(ico) if big else ''}</i>"
                   f"<b>{esc(name)}</b>{sub}{tag}</span>")
    return f"<div class='metro {'big' if big else ''}'>{''.join(out)}</div>"


# ---------------------------------------------------------------- 사원증 (개찰구 태그용)
DIV_COLOR = {"개발본부": "#12A594", "영업본부": "#3D7BFD", "경영지원본부": "#FF6B5B"}


def barcode(seed: str, h: int = 22) -> str:
    bars, x = [], 0
    for ch in (seed * 4)[:28]:
        bw = 1 + ord(ch) % 3
        bars.append(f"<rect x='{x}' y='0' width='{bw}' height='{h}' fill='{INK}'/>")
        x += bw + 1 + (ord(ch) // 3) % 2
    return f"<svg width='110' height='{h}' viewBox='0 0 {x} {h}' preserveAspectRatio='none'>{''.join(bars)}</svg>"


def id_card(p: dict) -> str:
    """사원증: 본부 색 띠 · 사진 · 이름 · 부서/직급 · 수습/정규 · 할 수 있는 것/없는 것 · 사번 바코드."""
    color = DIV_COLOR.get(p["division"], "#12A594")
    status = pill(p["status"], "honey" if p["status"] == "수습" else "brand", dot=True)
    can = "".join(f"<li class='flex items-start gap-2'>{icon('fa-circle-check', 'mt-0.5 text-brand')}<span>{esc(x)}</span></li>" for x in p["can"][:3])
    cannot = "".join(f"<li class='flex items-start gap-2 text-muted'>{icon('fa-lock', 'mt-0.5')}<span>{esc(x)}</span></li>" for x in p["cannot"][:2])
    return (f"<div class='idc' style='--c:{color}'><div class='idc-band'><span class='idc-hole'></span>"
            f"<span class='font-num text-[.7rem] font-extrabold tracking-[.25em]'>GARAM SOFT</span>"
            f"<span class='font-num text-[.62rem] font-bold tracking-[.2em] opacity-80'>{esc(p['division'])}</span></div>"
            f"<div class='flex items-center gap-3.5 px-5 pt-4'>{avatar_img(p['avatar'], 64, 'ring-4 ring-white shadow-soft')}"
            f"<div class='min-w-0'><div class='font-display text-[1.25rem] font-extrabold text-ink'>{esc(p['name'])}</div>"
            f"<div class='text-[.8rem] font-semibold text-sub'>{esc(p['dept'])} · {esc(p['grade'])}</div><div class='mt-1.5'>{status}</div></div></div>"
            f"<div class='px-5 pt-3 text-[.78rem] font-bold text-ink-2'>{esc(p['line'])}</div>"
            f"<ul class='m-0 mt-2 flex min-h-[7.6rem] list-none flex-col gap-1 px-5 text-[.78rem] leading-snug text-ink-2'>{can}{cannot}</ul>"
            f"<div class='idc-foot'><span class='font-mono text-[.72rem] font-bold text-sub'>{esc(p['emp_no'])}</span>{barcode(p['emp_no'])}</div></div>")


def mini_card(p: dict, u: dict) -> str:
    """사이드바 위의 내 사원증(작게) — 속성 = 권한."""
    color = DIV_COLOR.get(u["division"], "#12A594")
    return (f"<div class='idc mini' style='--c:{color}'><div class='idc-band'><span class='idc-hole'></span>"
            f"<span class='font-num text-[.62rem] font-extrabold tracking-[.25em]'>GARAM SOFT</span></div>"
            f"<div class='flex items-center gap-3 px-4 py-3'>{avatar_img(p['avatar'], 46, 'ring-2 ring-white shadow-soft')}"
            f"<div class='min-w-0 leading-tight'><div class='text-[1rem] font-extrabold text-ink'>{esc(u['name'])}</div>"
            f"<div class='truncate text-[.74rem] text-sub'>{esc(u['dept'])} · {esc(u['grade'])}</div>"
            f"<div class='mt-1 flex items-center gap-1.5'>{pill(u['status'], 'honey' if u['status'] == '수습' else 'brand', dot=True)}"
            f"<span class='font-mono text-[.66rem] font-bold text-muted'>{esc(u.get('emp_no') or '')}</span></div></div></div></div>")


# ---------------------------------------------------------------- 지표 · 그림
def ring(pct: float, size: int = 44, stroke: int = 5, color: str = "#12A594", label: str | None = None) -> str:
    r = (size - stroke) / 2
    c = 2 * math.pi * r
    off = c * (1 - max(0.0, min(pct, 1.0)))
    txt = label if label is not None else f"{round(pct * 100)}%"
    return (f"<svg class='flex-none' width='{size}' height='{size}' viewBox='0 0 {size} {size}'>"
            f"<circle cx='{size / 2}' cy='{size / 2}' r='{r}' fill='none' stroke='#EEF1F5' stroke-width='{stroke}'/>"
            f"<circle cx='{size / 2}' cy='{size / 2}' r='{r}' fill='none' stroke='{color}' stroke-width='{stroke}' stroke-linecap='round'"
            f" stroke-dasharray='{c:.1f}' stroke-dashoffset='{off:.1f}' transform='rotate(-90 {size / 2} {size / 2})'/>"
            f"<text x='50%' y='54%' text-anchor='middle' dominant-baseline='middle' font-family='Outfit,sans-serif' font-size='{size * 0.26:.0f}'"
            f" font-weight='800' fill='{INK}'>{txt}</text></svg>")


def gauge(label: str, v: float, target: float = 0.85) -> str:
    ang = math.pi * (1 - min(max(v, 0), 1))
    x, y = 60 + 46 * math.cos(ang), 60 - 46 * math.sin(ang)
    ok = v >= target
    col = "#12A594" if ok else "#FF6B5B"
    ta = math.pi * (1 - target)
    tx1, ty1 = 60 + 38 * math.cos(ta), 60 - 38 * math.sin(ta)
    tx2, ty2 = 60 + 54 * math.cos(ta), 60 - 54 * math.sin(ta)
    return (f"<div class='bp-card p-4 text-center'><svg viewBox='0 0 120 70' width='100%' style='max-width:190px'>"
            f"<path d='M14 60 A46 46 0 0 1 106 60' fill='none' stroke='#EEF1F5' stroke-width='10' stroke-linecap='round'/>"
            f"<path d='M14 60 A46 46 0 0 {1 if v > 0.5 else 0} {x:.1f} {y:.1f}' fill='none' stroke='{col}' stroke-width='10' stroke-linecap='round'/>"
            f"<line x1='{tx1:.1f}' y1='{ty1:.1f}' x2='{tx2:.1f}' y2='{ty2:.1f}' stroke='{INK}' stroke-width='2'/>"
            f"<text x='60' y='56' text-anchor='middle' font-family='Outfit,sans-serif' font-size='18' font-weight='800' fill='{INK}'>{v:.3f}</text></svg>"
            f"<div class='mb-2 mt-1 text-[.85rem] font-extrabold text-ink'>{esc(label)}</div>"
            f"{pill('기준 통과' if ok else '기준 미달', 'brand' if ok else 'coral', 'fa-check' if ok else 'fa-xmark')}</div>")


def stamp(text: str, color: str = "#E5484D", size: int = 58, rotate: int = -14) -> str:
    """결재 도장. '완료'·'반려'·'통과'."""
    return (f"<span class='stamp' style='--c:{color};--s:{size}px;transform:rotate({rotate}deg)'>"
            f"<span>{esc(text)}</span></span>")


def kdate(d: dt.date, year: bool = False) -> str:
    return (f"{d.year}년 " if year else "") + f"{d.month}월 {d.day}일 {WEEK[d.weekday()]}요일"


def kpi(ico: str, label: str, value: str, sub: str = "", tone: str = "brand", visual: str = "") -> str:
    lead = visual or f"<span class='bp-ico h-12 w-12 text-lg {ICO_TONE.get(tone, ICO_TONE['brand'])}'>{icon(ico)}</span>"
    return (f"<div class='bp-card flex items-center gap-4 p-4'>{lead}<div class='min-w-0'>"
            f"<div class='text-[.74rem] font-bold text-muted'>{esc(label)}</div>"
            f"<div class='font-num text-[1.5rem] font-extrabold leading-tight tracking-tight text-ink'>{value}</div>"
            + (f"<div class='truncate text-[.74rem] text-sub'>{sub}</div>" if sub else "") + "</div></div>")


def kpis(cards: list[str], cols: str = "grid-cols-2 xl:grid-cols-4") -> str:
    return f"<div class='mb-4 grid gap-3 {cols}'>{''.join(cards)}</div>"


def page_head(title: str, sub: str = "", eyebrow: str = "", ico: str = "", right: str = "") -> str:
    eb = f"<div class='bp-eyebrow mb-2'>{icon(ico) if ico else ''}{esc(eyebrow)}</div>" if eyebrow else ""
    return (f"<div class='mb-5 flex flex-wrap items-end justify-between gap-4'><div class='min-w-0'>{eb}"
            f"<div class='bp-title text-[1.55rem] leading-tight md:text-[1.85rem]'>{esc(title)}</div>"
            + (f"<p class='mb-0 mt-2 max-w-3xl text-[.9rem] leading-relaxed text-sub'>{sub}</p>" if sub else "")
            + f"</div><div class='flex flex-wrap items-center gap-2'>{right}</div></div>")


def card_head(title: str, ico: str = "", right: str = "", tone: str = "brand") -> str:
    lead = f"<span class='bp-ico h-8 w-8 text-[.85rem] {ICO_TONE.get(tone, ICO_TONE['brand'])}'>{icon(ico)}</span>" if ico else ""
    return (f"<div class='mb-3 flex flex-wrap items-center justify-between gap-2'><div class='flex items-center gap-2.5'>{lead}"
            f"<div class='text-[1rem] font-extrabold text-ink'>{esc(title)}</div></div><div class='flex flex-wrap items-center gap-2'>{right}</div></div>")


def empty_state(ico: str, title: str, body: str = "") -> str:
    return (f"<div class='flex flex-col items-center justify-center rounded-3xl border border-dashed border-line bg-white px-6 py-14 text-center'>"
            f"<span class='bp-ico mb-4 h-14 w-14 bg-brand-soft text-xl text-brand-dark'>{icon(ico)}</span>"
            f"<div class='text-base font-extrabold text-ink'>{esc(title)}</div><p class='mb-0 mt-1 max-w-md text-sm text-sub'>{body}</p></div>")


def callout(kind: str, title: str, body: str) -> str:
    tone, ico = {"ok": ("bg-brand-soft ring-brand/30 text-brand-dark", "fa-circle-check"),
                 "lock": ("bg-coral-soft ring-coral/30 text-coral-dark", "fa-lock"),
                 "info": ("bg-cobalt-soft ring-cobalt/30 text-cobalt-dark", "fa-circle-info")}[kind]
    return (f"<div class='my-2 flex items-start gap-3 rounded-2xl p-4 ring-1 ring-inset {tone}'>{icon(ico, 'mt-0.5 text-lg')}"
            f"<div class='min-w-0 text-ink-2'><div class='mb-0.5 font-extrabold text-ink'>{esc(title)}</div><div class='text-[.84rem] leading-relaxed'>{body}</div></div></div>")


def tbl(headers: list[str], rows: list[list[str]]) -> str:
    """HTML 표. 셀 값은 이미 이스케이프된 HTML 이어야 한다."""
    head = "".join(f"<th class='bp-th'>{esc(h)}</th>" for h in headers)
    body = "".join("<tr>" + "".join(f"<td class='bp-td'>{c}</td>" for c in r) + "</tr>" for r in rows)
    return (f"<div class='overflow-x-auto rounded-xl border border-solid border-line bg-white'>"
            f"<table class='w-full border-collapse'><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table></div>")


# ---------------------------------------------------------------- 문서 형식
FMT = {"HWP": ("fa-file-lines", "bg-[#1e64c8]"), "HWPX": ("fa-file-lines", "bg-[#2f86e6]"), "DOCX": ("fa-file-word", "bg-[#2b579a]"),
       "MD": ("fa-file-code", "bg-[#475467]"), "XLSX": ("fa-file-excel", "bg-[#1f7a46]"), "CSV": ("fa-file-csv", "bg-[#0f9d58]"),
       "HTML": ("fa-file-code", "bg-[#e34c26]")}


def fmt_badge(fmt: str) -> str:
    ico, bg = FMT.get(fmt, ("fa-file", "bg-[#475467]"))
    return (f"<span class='inline-flex items-center gap-1 rounded-md px-1.5 py-0.5 font-num text-[.66rem] font-extrabold tracking-wide text-white {bg}'>"
            f"{icon(ico)}{esc(fmt)}</span>")


# ---------------------------------------------------------------- 라디오 메뉴 아이콘
FA_CODE = {"fa-comments": "f086", "fa-train-subway": "f239", "fa-folder-open": "f07c", "fa-diagram-project": "f542", "fa-chart-line": "f201"}


def nav_icons(key: str, icons: list[str]) -> None:
    """key 라디오의 n번째 항목 앞에 icons[n] 아이콘을 붙이는 CSS(라벨에는 HTML 을 넣을 수 없다)."""
    css = "".join(f".st-key-{key} [data-testid='stRadioOption']:has(input[value='{i}']) p::before{{content:'\\{FA_CODE[ic]}'}}"
                  for i, ic in enumerate(icons) if ic in FA_CODE)
    st.html(f"<style>{css}</style>")
