# buddypick — 작업 인계 문서

신입사원 온보딩 RAG 챗봇(가람소프트 '버디'). 라이브: https://buddypick.streamlit.app · 포트폴리오: `index.html`(GitHub Pages).
기능 범위는 MCP Agentic AI 과정의 RAG 까지(Day002~043). LangGraph·MCP 는 쓰지 않는다.

## 실행 · 검증

- 가상환경: `py -3.15 -m venv .venv && .venv/Scripts/python -m pip install -r requirements.txt` (`run.bat` 이 처음 한 번 해 준다)
- 실행: `run.bat` 또는 `.venv/Scripts/python -m streamlit run ui/app.py --server.port 8501` — 인가 서버(:8021)·API(:8020)는 화면이 자동으로 띄운다
  (boot_api, `app/` 코드 해시가 다르면 그 포트의 서버를 **죽이고** 재기동). 8501 이 다른 프로젝트에 쓰이고 있으면 `--server.port` 만 바꾸면 된다.
- 테스트: `PYTHONUTF8=1 .venv/Scripts/python -m pytest -q` (81개, 약 60초 — pgserver 설치 시 실제 Postgres 왕복·끊김 복구 포함. 없으면 pgserver 테스트만 skip)
- 린트: `.venv/Scripts/python -m pyflakes ui app eval tests`
- 평가: `PYTHONUTF8=1 .venv/Scripts/python -m eval.run_eval` — 시간 수치만 바뀌었으면 커밋하지 말 것
- 계정(비밀번호 demo1234): kim.new 김모란(개발·사원·수습) · lee.sales 이오리(영업·선임·정규) · hong.lead 홍기흥(개발·팀장) · park.hr 박미금(인사팀, step-up 으로 hr:admin)
- 로그인: 아이디·비밀번호 폼(scope 를 비워 요청 → 인가 서버가 역할별 기본 scope). 시연 계정 목록은 `DEMO_LOGIN=1`(기본)일 때만 — 이때 폼은 시연 계정이 주인공이라 접힌 칸에 두고(로그인 실패 시 펼침), `DEMO_LOGIN=0` 이면 폼을 펼쳐 둔다. 연속 5회 실패 시 5분 잠금(`aserver.FAILS`), 계정별 솔트(`CREDENTIALS`), `hr:admin` step-up 은 비밀번호 재입력 + 10분 토큰(만료되면 화면이 기본 토큰으로 복귀), 로그인 감사는 `state_dir/auth_audit.jsonl`(기본 data/state, 테스트는 임시 폴더).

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

## 외부 DB 연동 (2026-12-15 추가, Postgres·Neo4j·Redis)

- 원칙: 전부 '설정하면 실제 DB, 비우거나 장애면 인메모리 자동 대체'. 대화·캐시·체크리스트는 REDIS_URL(기존), 벡터 검색은 BUDDY_DATABASE_URL(또는 DATABASE_URL)의 PostgreSQL + pgvector, 절차 그래프는 NEO4J_URI·NEO4J_USER·NEO4J_PASSWORD 의 Neo4j.
- 벡터(pgstore.py): `::vector` 문자열 캐스팅 한 경로만 쓴다 — pgvector 파이썬 클라이언트는 의존에 넣지 않는다(리스트 더미가 타입 추론에 민감). register_vector 를 쓸 거면 CREATE EXTENSION '먼저' — 등록 시점에 타입을 조회한다.
- 권한은 저장소와 무관하게 같아야 한다: 벡터는 '보이는 청크 ID'를 ANY 조건으로, 그래프는 '보이는 근거 ID'를 Cypher 매개변수로 넘긴다. 두 경로의 hits 가 같은 것을 실DB(pgserver) 테스트로 고정했다.
- 노드·관계는 scope 속성(NEO4J_SCOPE 기본 buddypick)을 달고 동기화·질의 모두 scope 안에서만 — 무료 AuraDB 1개를 6개 프로젝트가 나눠 쓴다. 전체 삭제(MATCH (n) DETACH DELETE n) 금지.
- neo4j 질의 결과는 인메모리 위상·관계 순서로 재정렬해 두 경로 출력이 같다 — 테스트가 실제 색인으로 일치를 검증. Neo4j 실서버 왕복은 미검증(테스트는 가짜 드라이버).
- dead 플래그: 한 번 실패한 저장소는 프로세스 재시작까지 쓰지 않는다 — 매 질문마다 2초 타임아웃을 기다리지 않게. 단 pgvector 는 연결이 끊긴 경우(Neon 유휴 정지)만 한 번 재접속해 보고, 그것도 실패하면 dead. pgvector 연결은 autocommit — 아니면 `SELECT 1` 이 연 트랜잭션 안에서 transaction() 이 세이브포인트가 돼 스키마·싱크가 커밋되지 않았다(2026-12-16 수정).
- pgserver 는 requirements.txt 에 넣지 않는다(테스트 전용 선택 설치, cafepick 과 같은 원칙): `pip install pgserver==0.1.4`
- settings 는 frozen dataclass — 테스트에서 바꿀 때는 object.__setattr__ 우회 후 반드시 원복.
- conftest 가 REDIS_URL·BUDDY_DATABASE_URL·DATABASE_URL·NEO4J_* 를 빈 값으로 고정한다 — 사용자 .env 에 실제 DB 가 있어도 테스트는 인메모리 경로.
