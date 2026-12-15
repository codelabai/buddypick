/** buddypick Tailwind 설정 — Streamlit 위에 얹으므로 preflight(전역 리셋)는 끄고, ui/*.py 의 클래스만 생성한다.
 *  빌드: npm run build:css  →  ui/tailwind.css (커밋 대상, Streamlit Cloud 에는 Node 가 필요 없다)
 *  important: "#root" — 유틸리티 앞에 #root 를 붙여 Streamlit 마크다운 기본 스타일(p·h4 여백 등)보다 우선하게 한다.
 *    팝오버·툴팁 본문은 #root 밖(body 의 #stFloatingOverlayPortal)에 그려지므로 둘 다 범위에 넣는다 — 빠지면 팝오버 안 flex·gap 이 전부 사라진다.
 *  주의: 클래스 이름은 파이썬 문자열에 '완전한 형태'로 써야 스캔된다(f"bg-{tone}" 금지 — bp_components.TONE 같은 맵을 쓸 것).
 *        space-x/space-y/divide 유틸리티는 쓰지 않는다 — 결과 CSS 에 꺾쇠(>)가 생겨 st.html 이 style 을 지운다. */
module.exports = {
  content: ["./ui/**/*.py"],
  important: ":is(#root, #stFloatingOverlayPortal)",
  corePlugins: { preflight: false, container: false },
  theme: {
    extend: {
      colors: {
        ink: { DEFAULT: "#101828", 2: "#344054" },
        sub: "#5B6476",
        muted: "#98A2B3",
        line: "#E6E8EE",
        paper: "#F6F7F9",
        cloud: "#EEF1F5",
        night: { DEFAULT: "#0E1A2B", 2: "#16263D", 3: "#20344F" },
        brand: { DEFAULT: "#12A594", dark: "#0B6E62", soft: "#E3F6F2", deep: "#08483F" },
        coral: { DEFAULT: "#FF6B5B", dark: "#D9473A", soft: "#FFEDEA" },
        honey: { DEFAULT: "#F5A524", dark: "#A86A00", soft: "#FFF5DF" },
        cobalt: { DEFAULT: "#3D7BFD", dark: "#1F56C8", soft: "#EAF1FF" },
        grape: { DEFAULT: "#7C5CF0", dark: "#5636C9", soft: "#F0ECFF" },
      },
      fontFamily: {
        sans: ['"Pretendard Variable"', "Pretendard", "-apple-system", "system-ui", '"Malgun Gothic"', "sans-serif"],
        display: ['"Paperlogy"', '"Pretendard Variable"', "sans-serif"],
        num: ['"Outfit"', '"Pretendard Variable"', "sans-serif"],
        mono: ['"JetBrains Mono"', '"Pretendard Variable"', "ui-monospace", "Consolas", "monospace"],   // JetBrains Mono 에는 한글이 없다 → 한글은 Pretendard 로
        hand: ['"Gaegu"', '"Pretendard Variable"', "cursive"],
      },
      boxShadow: {
        soft: "0 1px 2px rgba(16,24,40,.04), 0 4px 16px rgba(16,24,40,.06)",
        lift: "0 24px 48px -20px rgba(16,24,40,.35)",
        brand: "0 18px 40px -18px rgba(18,165,148,.6)",
      },
      maxWidth: { site: "1240px" },
    },
  },
};
