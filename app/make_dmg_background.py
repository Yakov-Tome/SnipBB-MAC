"""Generates app/Resources/dmg_background.png — used by build_dmg.sh."""

from pathlib import Path
from PIL import Image, ImageDraw, ImageFont
from bidi.algorithm import get_display

W, H = 660, 420
HERE = Path(__file__).parent
OUT = HERE / "Resources" / "dmg_background.png"


def rtl(s):
    return get_display(s)


def find_latin_font():
    candidates = [
        "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
        "/System/Library/Fonts/Supplemental/Arial.ttf",
        "/System/Library/Fonts/SFNS.ttf",
    ]
    for c in candidates:
        if Path(c).exists():
            return c
    return None


def is_hebrew(ch):
    return "֐" <= ch <= "׿"


def draw_mixed(d, xy, text, hebrew_font, latin_font, fill):
    """Draw a bidi-reordered string, picking the Hebrew font for Hebrew
    codepoints and the Latin font for everything else (digits, Latin
    letters, punctuation), run by run, left to right."""
    x, y = xy
    runs = []
    cur, cur_is_heb = "", None
    for ch in text:
        heb = is_hebrew(ch)
        if cur and heb != cur_is_heb and ch != " ":
            runs.append((cur, cur_is_heb))
            cur = ""
        cur += ch
        cur_is_heb = heb if ch != " " else cur_is_heb
    if cur:
        runs.append((cur, cur_is_heb))

    total_w = 0
    measured = []
    for chunk, heb in runs:
        font = hebrew_font if heb else latin_font
        bbox = d.textbbox((0, 0), chunk, font=font)
        w = bbox[2] - bbox[0]
        measured.append((chunk, font, w))
        total_w += w

    cx = x
    for chunk, font, w in measured:
        d.text((cx, y), chunk, fill=fill, font=font)
        cx += w
    return total_w


def find_hebrew_font():
    candidates = [
        "/System/Library/Fonts/SFHebrew.ttf",
        "/System/Library/Fonts/SFHebrewRounded.ttf",
        "/System/Library/Fonts/GeezaPro.ttc",
    ]
    for c in candidates:
        if Path(c).exists():
            return c
    return None


def main():
    img = Image.new("RGB", (W, H), (245, 246, 250))
    d = ImageDraw.Draw(img)

    # subtle top gradient band
    for y in range(90):
        t = y / 89
        c = tuple(int(66 + (245 - 66) * t) for _ in [0])
        color = (int(230 + (245 - 230) * t),) * 3
        d.line([(0, y), (W, y)], fill=color)

    heb_path = find_hebrew_font()
    lat_path = find_latin_font()
    title_heb = ImageFont.truetype(heb_path, 28) if heb_path else ImageFont.load_default()
    title_lat = ImageFont.truetype(lat_path, 28) if lat_path else ImageFont.load_default()
    sub_heb = ImageFont.truetype(heb_path, 18) if heb_path else ImageFont.load_default()
    sub_lat = ImageFont.truetype(lat_path, 18) if lat_path else ImageFont.load_default()

    title = rtl("התקנת SnipBB")
    tw = draw_mixed(d, (0, -1000), title, title_heb, title_lat, (40, 44, 52))
    draw_mixed(d, ((W - tw) / 2, 32), title, title_heb, title_lat, (40, 44, 52))

    sub = rtl("גררו את הסמל אל תוך תיקיית Applications")
    sw = draw_mixed(d, (0, -1000), sub, sub_heb, sub_lat, (90, 96, 110))
    draw_mixed(d, ((W - sw) / 2, 250), sub, sub_heb, sub_lat, (90, 96, 110))

    # arrow between the two icon slots (Finder places icons at ~ (160,190) and (490,190) for a 660x420 icon-view window at 128px icon size)
    arrow_y = 170
    x1, x2 = 230, 420
    d.line([(x1, arrow_y), (x2, arrow_y)], fill=(120, 170, 250), width=6)
    d.polygon(
        [(x2, arrow_y - 14), (x2, arrow_y + 14), (x2 + 22, arrow_y)],
        fill=(120, 170, 250),
    )

    img.save(OUT)
    print("Wrote", OUT)


if __name__ == "__main__":
    main()
