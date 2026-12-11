"""buddypick 브랜드 자산 생성기 — 마스코트 '버디' 심볼(SVG)과 파비콘·아바타(PNG)를 같은 좌표로 만든다.

심볼: 민트색 말풍선(=묻고 답하는 챗봇) 위에 사원증 클립(=회사 생활)이 달려 있고, 웃는 얼굴(=옆자리 선배 버디).
오른쪽 위 코랄 점은 '새 소식' 배지 — 신입에게 먼저 말을 거는 도우미라는 뜻.
실행: python ui/assets/make_brand.py
"""
from pathlib import Path

from PIL import Image, ImageDraw

OUT = Path(__file__).parent
MINT, MINT_D, CORAL, CREAM, WHITE = "#12a594", "#0b6e62", "#ff6b5b", "#fff8ec", "#ffffff"

SVG = f"""<svg xmlns="http://www.w3.org/2000/svg" width="64" height="64" viewBox="0 0 64 64">
  <rect x="24" y="3" width="16" height="13" rx="4" fill="{MINT_D}"/>
  <rect x="28" y="7" width="8" height="3" rx="1.5" fill="{WHITE}"/>
  <path d="M20 12h24a14 14 0 0 1 14 14v12a14 14 0 0 1-14 14H27l-11 8 2-9.4A14 14 0 0 1 6 38V26a14 14 0 0 1 14-14z" fill="{MINT}"/>
  <circle cx="24" cy="30" r="3.4" fill="{WHITE}"/>
  <circle cx="40" cy="30" r="3.4" fill="{WHITE}"/>
  <path d="M23 38q9 8 18 0" fill="none" stroke="{WHITE}" stroke-width="3.6" stroke-linecap="round"/>
  <circle cx="53" cy="14" r="5.5" fill="{CORAL}" stroke="{WHITE}" stroke-width="2"/>
</svg>
"""


def draw_mark(size: int, bg: str | None = None, pad: float = 0.0) -> Image.Image:
    S = 8  # 슈퍼샘플링
    W = size * S
    img = Image.new("RGBA", (W, W), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    if bg:
        d.ellipse([0, 0, W - 1, W - 1], fill=bg)
    k = W * (1 - 2 * pad) / 64
    o = W * pad

    def T(x, y):
        return (o + x * k, o + y * k)

    def R(x0, y0, x1, y1):
        return [*T(x0, y0), *T(x1, y1)]

    d.rounded_rectangle(R(24, 3, 40, 16), radius=4 * k, fill=MINT_D)
    d.rounded_rectangle(R(28, 7, 36, 10), radius=1.5 * k, fill=WHITE)
    d.rounded_rectangle(R(6, 12, 58, 52), radius=14 * k, fill=MINT)
    d.polygon([T(18, 49), T(16, 60), T(29, 51)], fill=MINT)
    for cx in (24, 40):
        d.ellipse(R(cx - 3.4, 26.6, cx + 3.4, 33.4), fill=WHITE)
    d.arc(R(22, 30, 42, 44), 20, 160, fill=WHITE, width=int(3.6 * k))
    d.ellipse(R(47.5, 8.5, 58.5, 19.5), fill=WHITE)
    d.ellipse(R(49.5, 10.5, 56.5, 17.5), fill=CORAL)
    return img.resize((size, size), Image.LANCZOS)


if __name__ == "__main__":
    (OUT / "mark.svg").write_text(SVG, encoding="utf-8")
    draw_mark(64).save(OUT / "favicon.png")
    draw_mark(32).save(OUT / "favicon-32.png")
    draw_mark(180, bg=CREAM, pad=0.14).save(OUT / "apple-touch-icon.png")
    draw_mark(128, bg=CREAM, pad=0.16).save(OUT / "avatar_bot.png")
    print("ok")
