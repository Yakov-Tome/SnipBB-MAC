"""Generates app/Resources/icon.icns — a simple camera+upload-arrow glyph
on a rounded gradient square. Dev-only build helper, not shipped."""

import subprocess
from pathlib import Path

from PIL import Image, ImageDraw

SIZE = 1024
HERE = Path(__file__).parent
ICONSET = HERE / "icon.iconset"
RESOURCES = HERE / "Resources"


def rounded_square_mask(size, radius_ratio=0.22):
    mask = Image.new("L", (size, size), 0)
    d = ImageDraw.Draw(mask)
    r = int(size * radius_ratio)
    d.rounded_rectangle([0, 0, size - 1, size - 1], radius=r, fill=255)
    return mask


def gradient(size, top, bottom):
    img = Image.new("RGB", (size, size), top)
    d = ImageDraw.Draw(img)
    for y in range(size):
        t = y / (size - 1)
        c = tuple(int(top[i] + (bottom[i] - top[i]) * t) for i in range(3))
        d.line([(0, y), (size, y)], fill=c)
    return img


def build_base():
    bg = gradient(SIZE, (66, 133, 244), (25, 60, 150))
    mask = rounded_square_mask(SIZE)
    canvas = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))
    canvas.paste(bg, (0, 0), mask)

    draw = ImageDraw.Draw(canvas)

    # camera body
    body_w, body_h = int(SIZE * 0.5), int(SIZE * 0.34)
    body_x = (SIZE - body_w) // 2
    body_y = int(SIZE * 0.40)
    draw.rounded_rectangle(
        [body_x, body_y, body_x + body_w, body_y + body_h],
        radius=int(SIZE * 0.045), fill=(255, 255, 255, 235),
    )
    # viewfinder bump
    bump_w, bump_h = int(SIZE * 0.16), int(SIZE * 0.07)
    bump_x = body_x + int(body_w * 0.22)
    bump_y = body_y - bump_h + int(SIZE * 0.015)
    draw.rounded_rectangle(
        [bump_x, bump_y, bump_x + bump_w, bump_y + bump_h * 2],
        radius=int(SIZE * 0.02), fill=(255, 255, 255, 235),
    )
    # lens
    lens_r = int(SIZE * 0.115)
    lens_cx = body_x + body_w // 2
    lens_cy = body_y + body_h // 2 + int(SIZE * 0.01)
    draw.ellipse(
        [lens_cx - lens_r, lens_cy - lens_r, lens_cx + lens_r, lens_cy + lens_r],
        fill=(66, 133, 244, 255),
    )
    inner_r = int(lens_r * 0.55)
    draw.ellipse(
        [lens_cx - inner_r, lens_cy - inner_r, lens_cx + inner_r, lens_cy + inner_r],
        fill=(255, 255, 255, 255),
    )

    # upload arrow badge, bottom-right
    badge_r = int(SIZE * 0.185)
    badge_cx = int(SIZE * 0.755)
    badge_cy = int(SIZE * 0.775)
    draw.ellipse(
        [badge_cx - badge_r, badge_cy - badge_r, badge_cx + badge_r, badge_cy + badge_r],
        fill=(46, 204, 113, 255), outline=(255, 255, 255, 255),
        width=int(SIZE * 0.018),
    )
    aw = int(SIZE * 0.014)
    shaft_h = int(badge_r * 0.85)
    draw.line(
        [(badge_cx, badge_cy + shaft_h * 0.45), (badge_cx, badge_cy - shaft_h * 0.55)],
        fill=(255, 255, 255, 255), width=aw * 2,
    )
    head = int(badge_r * 0.5)
    draw.polygon(
        [
            (badge_cx, badge_cy - shaft_h * 0.55 - head * 0.15),
            (badge_cx - head, badge_cy - shaft_h * 0.55 + head * 0.55),
            (badge_cx + head, badge_cy - shaft_h * 0.55 + head * 0.55),
        ],
        fill=(255, 255, 255, 255),
    )

    return canvas


def main():
    RESOURCES.mkdir(parents=True, exist_ok=True)
    ICONSET.mkdir(parents=True, exist_ok=True)
    base = build_base()
    base.save(RESOURCES / "icon_source.png")

    sizes = [16, 32, 128, 256, 512]
    for s in sizes:
        img = base.resize((s, s), Image.LANCZOS)
        img.save(ICONSET / f"icon_{s}x{s}.png")
        img2x = base.resize((s * 2, s * 2), Image.LANCZOS)
        img2x.save(ICONSET / f"icon_{s}x{s}@2x.png")

    subprocess.run(
        ["iconutil", "-c", "icns", str(ICONSET), "-o", str(RESOURCES / "icon.icns")],
        check=True,
    )
    print("Wrote", RESOURCES / "icon.icns")


if __name__ == "__main__":
    main()
