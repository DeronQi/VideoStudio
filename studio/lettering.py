from PIL import Image, ImageDraw, ImageFont, ImageFilter
from functools import lru_cache
import numpy as np
from pathlib import Path
import os

W, H = 1920, 1080


@lru_cache(25)
def font(name, sz, w=0):
    # No embedded font files. Select a licensed CJK family on this machine.
    fonts = Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts"
    primary = os.getenv("FILM_TITLE_FONT" if name == "STXINGKA.TTF" else "FILM_FONT")
    choices = [Path(x) for x in [primary, os.getenv("FILM_FONT")] if x]
    choices.extend(
        [
            fonts / name,
            fonts / "msyh.ttc",
            fonts / "simsun.ttc",
            Path("/usr/share/fonts/opentype/noto/NotoSerifCJK-Regular.ttc"),
        ]
    )
    p = next((p for p in choices if p.is_file()), None)
    if not p:
        raise FileNotFoundError("请将 FILM_FONT 指向可用的中文字体文件")
    ft = ImageFont.truetype(str(p), sz)
    if w and p.name == name:
        ft.set_variation_by_axes([w])
    return ft


def line(txt, name, size, weight=0, stroke=1, tracking=1, ss=3):
    f = font(name, int(size * ss), weight)
    lengths = [f.getlength(c) for c in txt]
    w = sum(lengths) + (len(txt) - 1) * tracking * ss
    canvas = Image.new("L", (int(w + ss * 48) + 1, int(size * 1.8 * ss + 24 * ss)))
    draw = ImageDraw.Draw(canvas)
    px = 24 * ss
    for c, ln in zip(txt, lengths):
        draw.text(
            (round(px), ss * 10), c, fill=255, font=f, stroke_width=round(stroke * ss), stroke_fill=255
        )
        px += ln + tracking * ss
    return canvas.crop(canvas.getbbox())


def label(text, kind="serif", size=54):
    face, weight = {
        "sans": ("NotoSansSC-VF.ttf", 520),
        "serif": ("NotoSerifSC-VF.ttf", 630),
        "kai": ("STKAITI.TTF", 0),
    }[kind]
    ss = 3
    ink = line(text, face, size, weight, stroke=0, tracking=1, ss=ss)
    if ink.width > W * ss * 0.90:
        if size < 36:
            raise ValueError("字幕过长，请用 | 分句")
        return label(text, kind, size - 2)
    pad = ss * 30
    fig = Image.new("L", (ink.width + 2 * pad, ink.height + 2 * pad))
    fig.paste(ink, (pad, pad))
    o = fig.filter(ImageFilter.MaxFilter(9))
    shade = Image.new("L", fig.size)
    shade.paste(o, (0, ss * 3))
    shade = shade.filter(ImageFilter.GaussianBlur(ss * 4))
    # The glyph and the two shadow depths become the three planes of the type layer.
    wh = tuple(round(d / ss) for d in fig.size)
    src = np.asarray(Image.merge("RGB", (fig, o, shade)).resize(wh, Image.Resampling.LANCZOS))
    return src, round((W - wh[0]) / 2), round(H * 0.891 - wh[1] / 2)


def title(spec):
    """Render one or two lines. Layout [x,y,size,tracking] uses full-HD pixels."""
    ss = 2
    canvas = Image.new("L", (W * ss, H * ss))
    lines = spec.get("title_lines") or [spec["title"]]
    layout = spec.get("title_layout")
    for i, text in enumerate(lines):
        if layout:
            x, y, size, spacing = layout[i]
        else:
            x, y, size, spacing = 132, round(435 - (len(lines) - 1) * 99 + 188 * i), 138, 6
        ink = line(text, "STXINGKA.TTF", size, stroke=0.32, tracking=spacing, ss=ss)
        available = (W - x - 115) * ss
        if ink.width > available:
            factor = available / ink.width
            if factor < 0.43:
                raise ValueError("片名过长，请设置 title_lines 分行")
            ink = ink.resize((available, round(ink.height * factor)), Image.Resampling.LANCZOS)
        if y * ss + ink.height > H * ss:
            raise ValueError("片名高度超出画面")
        canvas.paste(ink, (int(x * ss), int(y * ss)), ink)
    small = canvas.resize((W, H), Image.Resampling.LANCZOS)
    shade = small.filter(ImageFilter.GaussianBlur(7.0))
    return np.stack([np.asarray(small), np.asarray(shade)], axis=2)
