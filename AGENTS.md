# buddypick — 작업 인계 문서

신입사원 온보딩 RAG 챗봇(가람소프트 '버디'). 라이브: https://buddypick.streamlit.app · 포트폴리오: `index.html`(GitHub Pages).
기능 범위는 MCP Agentic AI 과정의 RAG 까지(Day002~043). LangGraph·MCP 는 쓰지 않는다.

## 실행 · 검증

- 가상환경: `py -3.11 -m venv .venv && .venv/Scripts/python -m pip install -r requirements.txt` (`run.bat` 이 처음 한 번 해 준다)
- 실행: `run.bat` 또는 `.venv/Scripts/python -m streamlit run ui/app.py --server.port 8501` — 인가 서버(:8021)·API(:8020)는 화면이 자동으로 띄운다
  (boot_api, `app/` 코드 해시가 다르면 그 포트의 서버를 **죽이고** 재기동). 8501 이 다른 프로젝트에 쓰이고 있으면 `--server.port` 만 바꾸면 된다.
- 테스트: `PYTHONUTF8=1 .venv/Scripts/python -m pytest -q` (56개, 약 10초)
- 린트: `.venv/Scripts/python -m pyflakes ui app eval tests`
- 평가: `PYTHONUTF8=1 .venv/Scripts/python -m eval.run_eval` — 시간 수치만 바뀌었으면 커밋하지 말 것
- 계정(비밀번호 demo1234): kim.new 김모란(개발·사원·수습) · lee.sales 이오리(영업·선임·정규) · hong.lead 홍기흥(개발·팀장) · park.hr 박미금(인사팀, step-up 으로 hr:admin)

## UI 디자인 시스템 ('온보딩 메트로')

- **구조**: `ui/app.py`(부팅·라우터) → `bp_public.landing()`(로그인 전) / `bp_shell.app_shell()`(로그인 후: 노선 안내판·사이드바·채팅·레일) → `bp_pages`(내 온보딩·문서함·답변 과정·품질·운영).
  세션·API·OAuth·SSE 는 `bp_client`, HTML 부품은 `bp_components`.
- **Tailwind**: `ui/tailwind.css` 는 미리 컴파일해 커밋한다(Streamlit Cloud 에 Node 불필요). ui/*.py 의 클래스를 바꾸면 `npm install` 후 `npm run build:css`.
  preflight 끔 · `important: ":is(#root, #stFloatingOverlayPortal)"` — 팝오버 본문은 #root 밖 포털에 그려져 `#root` 만 두면 팝오버 안 flex·gap 이 사라진다(계정 메뉴가 깨졌던 원인, 2026-12-15) · 테마 색(ink·brand·coral·honey·cobalt·grape·night)은 `ui/tailwind.config.js`, 공용 컴포넌트(`bp-card`·`bp-pill`·`bp-th`/`bp-td`…)는 `ui/tailwind.in.css`.
  클래스는 완전한 문자열로 쓸 것(f"bg-{tone}" 금지 — `bp_components.TONE`/`ICO_TONE` 맵 사용). space-*·divide-* 금지(꺾쇠가 생김).
- **theme.css**: Streamlit 위젯 재단장 + 반응형 셸 + 노선·사원증·도장. `st.html` 로 주입되므로 **꺾쇠 문자를 쓰지 말 것**(DOMPurify 가 style 을 통째로 지움).
  빌드 후 `grep -c ">" ui/tailwind.css ui/theme.css` 가 둘 다 0 이어야 한다. 매 실행 다시 읽으므로 CSS 는 재시작 없이 반영.
- **HTML 은 `bp_components.show()`(= st.markdown)**. 인라인 SVG(링·게이지·바코드)가 지워지지 않게 st.html 은 스타일 주입에만 쓴다. 동적 텍스트는 `esc()`.
- 위젯이 들어가는 카드는 HTML 로 감싸지 말고 `st.container(key=...)` → CSS `.st-key-<키>`. 키 접두사: `pubnav`·`gate`·`person_`·`directlogin`(랜딩)
  `topbar`·`tb_metro`·`shell`·`side`·`sidecard`·`nav`·`main`·`rail`·`suggest`·`fu_`(셸) `phase_N`·`task_<status>_<id>`·`card_*`(페이지).
- **sticky** 는 컨테이너가 아니라 감싼 래퍼에: `[data-testid=stLayoutWrapper]:has(.st-key-topbar)`.
- **라디오 메뉴 아이콘**은 라벨에 HTML 을 못 넣으므로 `nav_icons(key, icons)` 가 Font Awesome 유니코드로 `::before` CSS 를 만든다 — 새 아이콘은 `FA_CODE` 에 코드포인트 추가.
- **폰트·아이콘·사진**: 본문 Pretendard Variable · 제목 Paperlogy(눈누 @font-face) · 숫자 Outfit · 코드 JetBrains Mono · 손글씨 Gaegu(구글) · Font Awesome 6.7.2 Free
  (free 세트에 있는 이름인지 확인) · 사진 Unsplash(`bp_components.IMG`).
- **스크린샷 검증**: `pip install playwright` 후 설치된 Chrome(`channel="chrome"`)으로 1440 · 900 · 390 폭 확인. Streamlit 은 `stMain` 이 스크롤하므로 full_page 대신 뷰포트 높이를 크게 잡는다.
  `docs/images/` 12장은 1600×1000 으로 찍었다.
- **파이썬 UI 모듈을 고친 뒤에는 Streamlit 을 재시작**하고 확인할 것(bp_* 모듈은 다시 불러오지 않는다).
