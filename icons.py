#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Иконки интерфейса DropConvert.

Пиктограммы рисуются Pillow в крупном масштабе (24 × 8 пикселей на единицу
сетки) и уменьшаются LANCZOS, поэтому на любом размере выглядят гладко.
Готовые картинки кешируются по имени, размеру и цвету.
"""

from __future__ import annotations

import math

try:
    from PIL import Image, ImageDraw, ImageTk
    HAS_PIL = True
except Exception:  # pragma: no cover - Pillow лежит в vendor
    HAS_PIL = False

_RENDER = 192                 # внутренний холст: 24 единицы сетки × 8
_UNIT = _RENDER / 24.0
_CACHE: dict = {}


def _rgba(color: str):
    color = color.lstrip("#")
    return (int(color[0:2], 16), int(color[2:4], 16), int(color[4:6], 16), 255)


class _Pen:
    """Карандаш в координатах сетки 24 × 24 с круглыми концами линий."""

    def __init__(self, draw, color):
        self.d = draw
        self.fill = _rgba(color)

    def line(self, pts, w=2.0, closed=False):
        scaled = [(x * _UNIT, y * _UNIT) for x, y in pts]
        if closed:
            scaled = scaled + [scaled[0]]
        width = max(1, int(round(w * _UNIT)))
        self.d.line(scaled, fill=self.fill, width=width, joint="curve")
        r = width / 2.0
        for x, y in scaled:
            self.d.ellipse((x - r, y - r, x + r, y + r), fill=self.fill)

    def poly(self, pts, round_w=1.0):
        scaled = [(x * _UNIT, y * _UNIT) for x, y in pts]
        self.d.polygon(scaled, fill=self.fill)
        width = max(1, int(round(round_w * _UNIT)))
        self.d.line(scaled + [scaled[0]], fill=self.fill, width=width,
                    joint="curve")

    def blk(self, x1, y1, x2, y2, radius):
        self.d.rounded_rectangle(
            (x1 * _UNIT, y1 * _UNIT, x2 * _UNIT, y2 * _UNIT),
            radius=radius * _UNIT, fill=self.fill)

    def circle(self, cx, cy, r, w=2.0):
        width = max(1, int(round(w * _UNIT)))
        rr = r * _UNIT + width / 2.0
        cxp, cyp = cx * _UNIT, cy * _UNIT
        self.d.ellipse((cxp - rr, cyp - rr, cxp + rr, cyp + rr),
                       outline=self.fill, width=width)


# --------------------------------------------------------------------------- #
#  Пиктограммы
# --------------------------------------------------------------------------- #

def _plus(p):
    p.line([(12, 5.0), (12, 19.0)], 2.2)
    p.line([(5.0, 12), (19.0, 12)], 2.2)


def _x(p):
    p.line([(6.4, 6.4), (17.6, 17.6)], 2.2)
    p.line([(17.6, 6.4), (6.4, 17.6)], 2.2)


def _check(p):
    p.line([(4.8, 12.4), (9.8, 17.4), (19.2, 7.4)], 2.4)


def _chevron(p):
    p.line([(6.4, 9.4), (12, 15.0), (17.6, 9.4)], 2.2)


def _gear(p):
    """Шестерёнка: зубчатый контур и круглая прорезь по центру."""
    n = 8
    pitch = 2 * math.pi / n
    r_tip, r_root = 10.3, 7.3
    a_tip, a_root = math.radians(10.5), math.radians(16.0)
    pts = []
    for i in range(n):
        a = i * pitch - math.pi / 2
        for ang, rr in ((a - a_root, r_root), (a - a_tip, r_tip),
                        (a - a_tip * 0.45, r_tip), (a + a_tip * 0.45, r_tip),
                        (a + a_tip, r_tip), (a + a_root, r_root)):
            pts.append((12 + rr * math.cos(ang), 12 + rr * math.sin(ang)))
    scaled = [(x * _UNIT, y * _UNIT) for x, y in pts]
    p.d.polygon(scaled, fill=p.fill)
    w = max(1, int(round(0.8 * _UNIT)))
    p.d.line(scaled + [scaled[0]], fill=p.fill, width=w, joint="curve")
    hx, hr = 12 * _UNIT, 3.5 * _UNIT
    p.d.ellipse((hx - hr, hx - hr, hx + hr, hx + hr), fill=(0, 0, 0, 0))


def _trash(p):
    p.line([(4.6, 6.9), (19.4, 6.9)], 2.1)
    p.line([(9.3, 6.6), (9.3, 5.0), (14.7, 5.0), (14.7, 6.6)], 2.0)
    p.line([(6.6, 7.8), (7.5, 19.0), (16.5, 19.0), (17.4, 7.8)], 2.1)
    p.line([(10.2, 10.6), (10.6, 16.3)], 1.7)
    p.line([(13.8, 10.6), (13.4, 16.3)], 1.7)


def _folder(p):
    p.line([(3.8, 19.0), (3.8, 5.6), (9.0, 5.6), (11.4, 8.4),
            (20.2, 8.4), (20.2, 19.0)], 2.0, closed=True)


def _pencil(p):
    p.line([(16.6, 3.6), (20.4, 7.4), (7.6, 20.2), (3.4, 20.6),
            (3.8, 16.4)], 1.8, closed=True)
    p.line([(14.4, 5.7), (18.3, 9.6)], 1.8)


def _play(p):
    p.poly([(7.8, 4.8), (19.4, 12.0), (7.8, 19.2)], 1.8)


def _pause(p):
    p.blk(6.4, 5.0, 10.4, 19.0, 1.9)
    p.blk(13.6, 5.0, 17.6, 19.0, 1.9)


def _stop(p):
    p.blk(6.0, 6.0, 18.0, 18.0, 2.6)


def _bolt(p):
    p.poly([(13.6, 2.6), (5.2, 13.4), (11.0, 13.4), (10.2, 21.4),
            (18.8, 10.6), (13.0, 10.6)], 1.4)


def _download(p):
    p.line([(12, 4.2), (12, 14.4)], 2.2)
    p.line([(7.2, 9.6), (12, 14.6), (16.8, 9.6)], 2.2)
    p.line([(4.6, 15.4), (4.6, 19.4), (19.4, 19.4), (19.4, 15.4)], 2.2)


def _rotate(p):
    w = 2.2
    width = max(1, int(round(w * _UNIT)))
    cx, cy, r = 12.2, 12.9, 8.3
    rc = r - w / 2.0
    p.d.arc(((cx - r) * _UNIT, (cy - r) * _UNIT,
             (cx + r) * _UNIT, (cy + r) * _UNIT),
            300, 250, fill=p.fill, width=width)
    a = math.radians(300)
    sx, sy = (cx + rc * math.cos(a)) * _UNIT, (cy + rc * math.sin(a)) * _UNIT
    rr = width / 2.0
    p.d.ellipse((sx - rr, sy - rr, sx + rr, sy + rr), fill=p.fill)
    e = math.radians(250)
    ex, ey = cx + rc * math.cos(e), cy + rc * math.sin(e)
    tx, ty = -math.sin(e), math.cos(e)
    nx, ny = math.cos(e), math.sin(e)
    tip = (ex + tx * 4.4, ey + ty * 4.4)
    b1 = (ex + nx * 3.1 - tx * 0.9, ey + ny * 3.1 - ty * 0.9)
    b2 = (ex - nx * 3.1 - tx * 0.9, ey - ny * 3.1 - ty * 0.9)
    p.poly([tip, b1, b2], 1.0)


_DRAW = {
    "plus": _plus,
    "x": _x,
    "check": _check,
    "chevron_down": _chevron,
    "gear": _gear,
    "trash": _trash,
    "folder": _folder,
    "pencil": _pencil,
    "play": _play,
    "pause": _pause,
    "stop": _stop,
    "bolt": _bolt,
    "download": _download,
    "rotate": _rotate,
}

NAMES = tuple(_DRAW)


def render_icon(name: str, size: int, color: str):
    """Pillow-картинка иконки (RGBA) заданного размера."""
    drawer = _DRAW.get(name)
    if drawer is None or not HAS_PIL:
        return None
    img = Image.new("RGBA", (_RENDER, _RENDER), (0, 0, 0, 0))
    drawer(_Pen(ImageDraw.Draw(img), color))
    return img.resize((int(size), int(size)), Image.LANCZOS)


def icon_photo(name: str, size: int = 16, color: str = "#ffffff"):
    """ImageTk-картинка иконки для Canvas (кешируется)."""
    if not HAS_PIL:
        return None
    key = (name, int(size), str(color).lower())
    photo = _CACHE.get(key)
    if photo is not None:
        return photo
    if len(_CACHE) > 600:
        _CACHE.clear()
    img = render_icon(name, size, color)
    if img is None:
        return None
    photo = ImageTk.PhotoImage(img)
    _CACHE[key] = photo
    return photo

