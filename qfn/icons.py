"""4x supersampled anti-aliased vector icon renderer powered by Pillow.

Rendering icons at 4x resolution and downsampling with Lanczos eliminates
Tk canvas stair-stepping so buttons, stars, and swatches look crisp on any DPI.
"""

from __future__ import annotations

from typing import Dict, Optional, Tuple

from PIL import Image, ImageDraw, ImageTk

SSAA = 4
_IMAGE_CACHE: Dict[tuple, Image.Image] = {}
_TK_CACHE: Dict[tuple, ImageTk.PhotoImage] = {}


def _hex_rgba(hex_color: str, alpha: int = 255) -> Tuple[int, int, int, int]:
    clean = str(hex_color).strip().lstrip("#")
    if len(clean) != 6:
        return (255, 255, 255, alpha)
    return (
        int(clean[0:2], 16),
        int(clean[2:4], 16),
        int(clean[4:6], 16),
        alpha,
    )


def _draw_rounded_line(draw: ImageDraw.ImageDraw, pts: list, color: tuple, width: int) -> None:
    draw.line(pts, fill=color, width=width, joint="curve")
    r = width / 2.0
    for x, y in (pts[0], pts[-1]):
        draw.ellipse((x - r, y - r, x + r, y + r), fill=color)


def _render_glyph(draw: ImageDraw.ImageDraw, icon: str, fg: tuple, active: bool, s: int) -> None:
    k = s / 26.0
    w = max(2, round(1.75 * k))
    sc = lambda v: v * k

    if icon == "close":
        _draw_rounded_line(draw, [(sc(9), sc(9)), (sc(17), sc(17))], fg, w)
        _draw_rounded_line(draw, [(sc(17), sc(9)), (sc(9), sc(17))], fg, w)
    elif icon == "minimize":
        _draw_rounded_line(draw, [(sc(8.5), sc(13.5)), (sc(17.5), sc(13.5))], fg, w)
    elif icon == "expand":
        _draw_rounded_line(draw, [(sc(8.5), sc(14.5)), (sc(13), sc(10)), (sc(17.5), sc(14.5))], fg, w)
    elif icon == "up":
        _draw_rounded_line(draw, [(sc(8.5), sc(15)), (sc(13), sc(10.5)), (sc(17.5), sc(15))], fg, w)
    elif icon == "down":
        _draw_rounded_line(draw, [(sc(8.5), sc(11)), (sc(13), sc(15.5)), (sc(17.5), sc(11))], fg, w)
    elif icon == "size":
        for x, y in ((7.3, 7.3), (14.1, 7.3), (7.3, 14.1), (14.1, 14.1)):
            draw.rounded_rectangle(
                (sc(x), sc(y), sc(x + 4.8), sc(y + 4.8)),
                radius=sc(1.5),
                fill=fg,
            )
    elif icon == "pin":
        draw.ellipse(
            (sc(8.8), sc(5.5), sc(17.2), sc(13.9)),
            fill=fg if active else None,
            outline=fg,
            width=w,
        )
        _draw_rounded_line(draw, [(sc(13), sc(13.8)), (sc(13), sc(19.5))], fg, w)
    elif icon == "copy":
        draw.rounded_rectangle(
            (sc(10.5), sc(6.5), sc(19.0), sc(15.0)),
            radius=sc(2.0),
            outline=fg,
            width=max(2, round(1.5 * k)),
        )
        draw.rounded_rectangle(
            (sc(7.0), sc(10.5), sc(15.5), sc(19.0)),
            radius=sc(2.0),
            outline=fg,
            width=max(2, round(1.5 * k)),
        )
    elif icon == "plus":
        _draw_rounded_line(draw, [(sc(13), sc(8)), (sc(13), sc(18))], fg, w)
        _draw_rounded_line(draw, [(sc(8), sc(13)), (sc(18), sc(13))], fg, w)
    elif icon == "trash":
        tw = max(2, round(1.5 * k))
        _draw_rounded_line(draw, [(sc(7.5), sc(9.5)), (sc(18.5), sc(9.5))], fg, tw)
        _draw_rounded_line(draw, [(sc(11), sc(6.5)), (sc(15), sc(6.5))], fg, tw)
        _draw_rounded_line(draw, [(sc(9.5), sc(9.5)), (sc(10.3), sc(18.5))], fg, tw)
        _draw_rounded_line(draw, [(sc(16.5), sc(9.5)), (sc(15.7), sc(18.5))], fg, tw)
        _draw_rounded_line(draw, [(sc(10.3), sc(18.5)), (sc(15.7), sc(18.5))], fg, tw)
    elif icon == "search":
        draw.ellipse((sc(7.2), sc(7.2), sc(15.6), sc(15.6)), outline=fg, width=w)
        _draw_rounded_line(draw, [(sc(14.5), sc(14.5)), (sc(18.8), sc(18.8))], fg, w)
    elif icon == "command":
        _draw_rounded_line(draw, [(sc(7.5), sc(9.5)), (sc(11.6), sc(13.0)), (sc(7.5), sc(16.5))], fg, w)
        _draw_rounded_line(draw, [(sc(13.0), sc(16.5)), (sc(18.5), sc(16.5))], fg, w)
    elif icon == "star":
        pts = [
            (sc(13), sc(6.2)),
            (sc(15.2), sc(10.8)),
            (sc(19.8), sc(13)),
            (sc(15.2), sc(15.2)),
            (sc(13), sc(19.8)),
            (sc(10.8), sc(15.2)),
            (sc(6.2), sc(13)),
            (sc(10.8), sc(10.8)),
        ]
        if active:
            draw.polygon(pts, fill=fg)
        else:
            draw.polygon(pts, outline=fg, width=max(2, round(1.4 * k)))
    elif icon == "swatch":
        # Double-ring color dot: outer subtle ring + vibrant filled center
        draw.ellipse((sc(6.5), sc(6.5), sc(19.5), sc(19.5)), outline=fg, width=max(2, round(1.5 * k)))
        draw.ellipse((sc(9.5), sc(9.5), sc(16.5), sc(16.5)), fill=fg)
    elif icon == "check":
        _draw_rounded_line(draw, [(sc(8.2), sc(13.2)), (sc(11.6), sc(16.6)), (sc(17.8), sc(9.4))], fg, w)


SUPPORTED_ICONS = (
    "close",
    "minimize",
    "expand",
    "up",
    "down",
    "size",
    "pin",
    "copy",
    "plus",
    "trash",
    "search",
    "command",
    "star",
    "swatch",
    "check",
)


def render_icon_pil(
    icon: str,
    size: int,
    fg_hex: str,
    bg_hex: str,
    pill_hex: Optional[str] = None,
    active: bool = False,
    radius: int = 7,
) -> Image.Image:
    """Render an anti-aliased icon image via 4x supersampling."""
    key = (icon, size, fg_hex.upper(), bg_hex.upper(), (pill_hex or "").upper(), bool(active), radius)
    cached = _IMAGE_CACHE.get(key)
    if cached is not None:
        return cached

    hi = size * SSAA
    img = Image.new("RGBA", (hi, hi), _hex_rgba(bg_hex, 255))
    draw = ImageDraw.Draw(img)

    if pill_hex:
        pad = SSAA
        draw.rounded_rectangle(
            (pad, pad, hi - pad, hi - pad),
            radius=radius * SSAA,
            fill=_hex_rgba(pill_hex, 255),
        )

    _render_glyph(draw, icon, _hex_rgba(fg_hex, 255), active, hi)
    down = img.resize((size, size), Image.Resampling.LANCZOS)
    if len(_IMAGE_CACHE) > 2048:
        _IMAGE_CACHE.clear()
    _IMAGE_CACHE[key] = down
    return down


def render_icon_tk(
    icon: str,
    size: int,
    fg_hex: str,
    bg_hex: str,
    pill_hex: Optional[str] = None,
    active: bool = False,
    radius: int = 7,
) -> ImageTk.PhotoImage:
    """Return a cached ``ImageTk.PhotoImage`` for immediate use in Tk widgets."""
    key = (icon, size, fg_hex.upper(), bg_hex.upper(), (pill_hex or "").upper(), bool(active), radius)
    cached = _TK_CACHE.get(key)
    if cached is not None:
        return cached
    pil_img = render_icon_pil(icon, size, fg_hex, bg_hex, pill_hex, active, radius)
    tk_img = ImageTk.PhotoImage(pil_img)
    if len(_TK_CACHE) > 2048:
        _TK_CACHE.clear()
    _TK_CACHE[key] = tk_img
    return tk_img
