#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Лёгкий редактор: обрезка видео/аудио и кадрирование фото."""

from __future__ import annotations

import os
import queue
import shutil
import subprocess
import tempfile
import threading
import tkinter as tk
from pathlib import Path
from tkinter import messagebox

from PIL import Image, ImageDraw, ImageOps, ImageTk

from ffmpeg_core import FFMPEG, probe_media
from i18n import format_time, t
from ui_kit import (
    Animator, RoundButton, RoundSelect, apply_titlebar_theme,
    round_window_corners, rounded_photo, ui_font,
)


def _popen_kwargs() -> dict:
    if os.name == "nt":
        return {"creationflags": 0x08000000}
    return {}


def _run_ffmpeg(args: list[str], timeout: int = 90) -> tuple[bool, str]:
    try:
        proc = subprocess.run(
            args, capture_output=True, text=True, encoding="utf-8",
            errors="replace", timeout=timeout, **_popen_kwargs(),
        )
    except Exception as exc:
        return False, str(exc)
    if proc.returncode != 0:
        lines = (proc.stderr or proc.stdout or "").strip().splitlines()
        return False, lines[-1] if lines else "ffmpeg failed"
    return True, ""


def _fit_thumb(image: Image.Image, size: tuple[int, int]) -> Image.Image:
    return ImageOps.fit(image, size, Image.Resampling.LANCZOS)


def build_filmstrip(src: Path, duration: float, tempdir: Path,
                    colors: dict, steps: int = 6,
                    size: tuple[int, int] = (660, 100)) -> Image.Image | None:
    """Кадры, равномерно распределённые по всей длительности."""
    frame_w = max(1, size[0] // steps)
    frame_h = max(1, size[1])
    strip = Image.new("RGBA", (frame_w * steps, frame_h), (0, 0, 0, 0))
    for index in range(steps):
        at = max(0.0, min(duration * (index + 0.5) / steps, duration - 0.05))
        out = tempdir / f"frame_{index}.png"
        ok, _message = _run_ffmpeg([
            FFMPEG, "-v", "error", "-y", "-ss", f"{at:.3f}",
            "-i", str(src), "-frames:v", "1",
            "-vf", f"scale={frame_w}:{frame_h}:"
                   "force_original_aspect_ratio=increase,"
                   f"crop={frame_w}:{frame_h}",
            str(out),
        ], timeout=30)
        if ok and out.exists():
            try:
                with Image.open(out) as raw:
                    frame = _fit_thumb(raw.convert("RGBA"), (frame_w, frame_h))
            except Exception:
                frame = Image.new("RGBA", (frame_w, frame_h), (0, 0, 0, 0))
        else:
            frame = Image.new("RGBA", (frame_w, frame_h), (0, 0, 0, 0))
            draw = ImageDraw.Draw(frame)
            draw.rectangle([0, 0, frame_w - 1, frame_h - 1],
                           outline=colors["border"])
        strip.paste(frame, (index * frame_w, 0))
    return strip


def build_waveform(src: Path, tempdir: Path, colors: dict,
                   size: tuple[int, int] = (1200, 240)) -> Image.Image | None:
    out = tempdir / "wave.png"
    ok, _message = _run_ffmpeg([
        FFMPEG, "-v", "error", "-y", "-i", str(src),
        "-filter_complex",
        f"aformat=channel_layouts=mono,showwavespic=s={size[0]}x{size[1]}"
        ":colors=white",
        "-frames:v", "1", str(out),
    ], timeout=90)
    if not ok or not out.exists():
        return None
    try:
        with Image.open(out) as raw:
            if "A" in raw.getbands():
                alpha = raw.getchannel("A")
            else:
                alpha = raw.convert("L")
    except Exception:
        return None
    # Тихая запись даёт тонкую полоску — растягиваем её по высоте.
    box = alpha.getbbox()
    if box:
        alpha = alpha.crop((0, box[1], alpha.width, box[3]))
    target_h = max(1, int(size[1] * 0.88))
    alpha = alpha.resize((size[0], target_h), Image.Resampling.LANCZOS)
    canvas = Image.new("L", size, 0)
    canvas.paste(alpha, (0, (size[1] - target_h) // 2))
    color = colors["muted"]
    rgb = tuple(int(color[i:i + 2], 16) for i in (1, 3, 5))
    wave = Image.new("RGBA", size, (*rgb, 0))
    wave.putalpha(canvas)
    return wave


# --------------------------------------------------------------------------- #
#  Таймлайн обрезки
# --------------------------------------------------------------------------- #

class TrimCanvas(tk.Canvas):
    PAD = 10
    WIDTH = 680
    HEIGHT = 150

    def __init__(self, parent, colors, image: Image.Image, duration: float,
                 start: float, end: float, on_change):
        super().__init__(parent, width=self.WIDTH, height=self.HEIGHT,
                         bg=colors["card"], highlightthickness=0, bd=0)
        self.c = colors
        self.duration = max(0.1, float(duration))
        self.start = max(0.0, min(float(start), self.duration))
        self.end = max(self.start + 0.05, min(float(end), self.duration))
        self.on_change = on_change
        self.w, self.h = self.WIDTH, self.HEIGHT
        self.iw = self.w - 2 * self.PAD
        self.y0 = self.PAD
        self.y1 = self.h - 40
        band = (self.iw, self.y1 - self.y0)
        self.base = Image.new("RGBA", (self.w, self.h), (0, 0, 0, 0))
        if image.size != band:
            image = ImageOps.fit(image, band, Image.Resampling.LANCZOS)
        self.base.alpha_composite(image, (self.PAD, self.y0))
        self._photo = None
        self._mode = None
        self._offset = 0.0
        self.bind("<ButtonPress-1>", self._press)
        self.bind("<B1-Motion>", self._drag)
        self.bind("<ButtonRelease-1>", self._release)
        self.bind("<Motion>", self._hover)
        self._render()

    def _x(self, seconds: float) -> float:
        return self.PAD + self.iw * seconds / self.duration

    def _time(self, x: float) -> float:
        return max(0.0, min(self.duration,
                            (x - self.PAD) / self.iw * self.duration))

    def _min_len(self) -> float:
        return max(0.2, min(1.0, self.duration * 0.01))

    def get_range(self) -> tuple[float, float]:
        return self.start, self.end

    def set_range(self, start: float, end: float):
        self.start = max(0.0, min(float(start), self.duration))
        self.end = max(self.start + self._min_len(),
                       min(float(end), self.duration))
        self._render()
        self.on_change(self.start, self.end)

    def _press(self, event):
        x = event.x
        x0, x1 = self._x(self.start), self._x(self.end)
        if abs(x - x0) <= 14:
            self._mode = "start"
        elif abs(x - x1) <= 14:
            self._mode = "end"
        elif x0 < x < x1:
            self._mode = "move"
            self._offset = self._time(x) - self.start
        else:
            self._mode = "start" if x < x0 else "end"
            self._set_edge(self._mode, self._time(x))
        self._drag(event)

    def _drag(self, event):
        if self._mode is None:
            return
        value = self._time(event.x)
        if self._mode == "move":
            length = self.end - self.start
            new_start = max(0.0, min(value - self._offset,
                                     self.duration - length))
            self.start = new_start
            self.end = new_start + length
        else:
            self._set_edge(self._mode, value)
        self._render()
        self.on_change(self.start, self.end)

    def _set_edge(self, edge: str, value: float):
        gap = self._min_len()
        if edge == "start":
            self.start = max(0.0, min(value, self.end - gap))
        else:
            self.end = min(self.duration, max(value, self.start + gap))

    def _release(self, _event=None):
        self._mode = None

    def _hover(self, event):
        x0, x1 = self._x(self.start), self._x(self.end)
        x = event.x
        if abs(x - x0) <= 14 or abs(x - x1) <= 14:
            self.configure(cursor="sb_h_double_arrow")
        elif x0 < x < x1:
            self.configure(cursor="fleur")
        else:
            self.configure(cursor="hand2")

    def _render(self):
        x0, x1 = self._x(self.start), self._x(self.end)
        top, bottom = self.y0, self.y1
        img = self.base.copy()
        overlay = Image.new("RGBA", (self.w, self.h), (0, 0, 0, 0))
        draw = ImageDraw.Draw(overlay)
        if x0 > self.PAD:
            draw.rectangle([self.PAD, top, x0, bottom], fill=(0, 0, 0, 150))
        if x1 < self.PAD + self.iw:
            draw.rectangle([x1, top, self.PAD + self.iw, bottom],
                           fill=(0, 0, 0, 150))
        img = Image.alpha_composite(img, overlay)
        draw = ImageDraw.Draw(img)
        draw.rectangle([x0, top, x1, bottom],
                       outline=self.c["fg"], width=2)
        middle = (top + bottom) / 2
        for x in (x0, x1):
            draw.rounded_rectangle([x - 4, middle - 22, x + 4, middle + 22],
                                   radius=4, fill=self.c["fg"])

        self._photo = ImageTk.PhotoImage(img)
        self.delete("all")
        self.create_image(0, 0, anchor="nw", image=self._photo)
        self.create_text(self.PAD, bottom + 5, anchor="nw",
                         text=format_time(self.start, True),
                         fill=self.c["muted"], font=ui_font(8))
        self.create_text(self.PAD + self.iw, bottom + 5, anchor="ne",
                         text=format_time(self.end, True),
                         fill=self.c["muted"], font=ui_font(8))
        self.create_text(self.PAD + self.iw / 2, bottom + 5, anchor="n",
                         text=format_time(self.end - self.start, True),
                         fill=self.c["fg"], font=ui_font(8, True))


# --------------------------------------------------------------------------- #
#  Кадрирование фото
# --------------------------------------------------------------------------- #

class CropCanvas(tk.Canvas):
    def __init__(self, parent, colors, image: Image.Image,
                 orig_size: tuple[int, int],
                 crop: tuple[int, int, int, int] | None,
                 on_change, aspect: float | None = None):
        super().__init__(parent, width=640, height=340,
                         bg=colors["card"], highlightthickness=0, bd=0)
        self.c = colors
        self.w, self.h = 640, 340
        self.orig_w, self.orig_h = orig_size
        self.on_change = on_change
        self.aspect = aspect
        self._photo = None
        self._mode = None
        self._start_sel = None
        self._anchor = (0, 0)
        self._move_off = (0, 0)

        pad = 10
        available_w = self.w - 2 * pad
        available_h = self.h - 2 * pad
        scale = min(available_w / self.orig_w, available_h / self.orig_h)
        self.dw = max(1, int(round(self.orig_w * scale)))
        self.dh = max(1, int(round(self.orig_h * scale)))
        self.ox = (self.w - self.dw) // 2
        self.oy = (self.h - self.dh) // 2
        self.sx = self.dw / self.orig_w
        self.sy = self.dh / self.orig_h

        self.base = Image.new("RGBA", (self.w, self.h), (0, 0, 0, 0))
        self.base.alpha_composite(
            image.resize((self.dw, self.dh), Image.Resampling.LANCZOS),
            (self.ox, self.oy),
        )
        if crop:
            cx, cy, cw, ch = crop
            self.sel = [self.ox + cx * self.sx, self.oy + cy * self.sy,
                        self.ox + (cx + cw) * self.sx,
                        self.oy + (cy + ch) * self.sy]
        else:
            self.sel = [float(self.ox), float(self.oy),
                        float(self.ox + self.dw), float(self.oy + self.dh)]

        self.bind("<ButtonPress-1>", self._press)
        self.bind("<B1-Motion>", self._drag)
        self.bind("<ButtonRelease-1>", self._release)
        self.bind("<Motion>", self._hover)
        self._render()

    # -- границы -----------------------------------------------------------
    def _bounds(self):
        return (self.ox, self.oy, self.ox + self.dw, self.oy + self.dh)

    def _clamp_sel(self):
        left, top, right, bottom = self._bounds()
        x0, y0, x1, y1 = self.sel
        x0 = max(left, min(x0, right - 10))
        y0 = max(top, min(y0, bottom - 10))
        x1 = max(x0 + 10, min(x1, right))
        y1 = max(y0 + 10, min(y1, bottom))
        self.sel = [x0, y0, x1, y1]

    def _ratio(self) -> float | None:
        if not self.aspect:
            return None
        return self.aspect

    def set_aspect(self, aspect: float | None):
        self.aspect = aspect
        ratio = self._ratio()
        if ratio:
            cx = (self.sel[0] + self.sel[2]) / 2
            cy = (self.sel[1] + self.sel[3]) / 2
            ow = (self.sel[2] - self.sel[0]) / self.sx
            oh = (self.sel[3] - self.sel[1]) / self.sy
            if ow / oh > ratio:
                ow = oh * ratio
            else:
                oh = ow / ratio
            left, top, right, bottom = self._bounds()
            fit = min(1.0, (right - left) / self.sx / ow,
                      (bottom - top) / self.sy / oh)
            width = ow * fit * self.sx
            height = oh * fit * self.sy
            self.sel = [cx - width / 2, cy - height / 2,
                        cx + width / 2, cy + height / 2]
            self._clamp_sel()
        self._render()
        self._notify()

    def reset(self):
        self.sel = [float(self.ox), float(self.oy),
                    float(self.ox + self.dw), float(self.oy + self.dh)]
        if self._ratio():
            self.set_aspect(self._ratio())
            return
        self._render()
        self._notify()

    # -- мышь --------------------------------------------------------------
    def _handles(self):
        x0, y0, x1, y1 = self.sel
        cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
        return {
            "nw": (x0, y0), "n": (cx, y0), "ne": (x1, y0),
            "e": (x1, cy), "se": (x1, y1), "s": (cx, y1),
            "sw": (x0, y1), "w": (x0, cy),
        }

    def _hit(self, x: float, y: float) -> str:
        for name, (hx, hy) in self._handles().items():
            if abs(x - hx) <= 10 and abs(y - hy) <= 10:
                return name
        x0, y0, x1, y1 = self.sel
        if x0 <= x <= x1 and y0 <= y <= y1:
            return "move"
        return "box"

    def _press(self, event):
        self._mode = self._hit(event.x, event.y)
        self._start_sel = list(self.sel)
        left, top, right, bottom = self._bounds()
        if self._mode == "box":
            x = max(left, min(event.x, right))
            y = max(top, min(event.y, bottom))
            self._anchor = (x, y)
            self.sel = [x, y, x, y]
        elif self._mode == "move":
            self._move_off = (event.x - self.sel[0], event.y - self.sel[1])
        self._drag(event)

    def _drag(self, event):
        if self._mode is None:
            return
        left, top, right, bottom = self._bounds()
        x = max(left, min(event.x, right))
        y = max(top, min(event.y, bottom))

        if self._mode == "box":
            ax, ay = self._anchor
            self.sel = [min(ax, x), min(ay, y), max(ax, x), max(ay, y)]
        elif self._mode == "move":
            width = self._start_sel[2] - self._start_sel[0]
            height = self._start_sel[3] - self._start_sel[1]
            sx = max(left, min(x - self._move_off[0], right - width))
            sy = max(top, min(y - self._move_off[1], bottom - height))
            self.sel = [sx, sy, sx + width, sy + height]
        else:
            x0, y0, x1, y1 = self._start_sel
            if "w" in self._mode:
                x0 = x
            if "e" in self._mode:
                x1 = x
            if "n" in self._mode:
                y0 = y
            if "s" in self._mode:
                y1 = y
            if x1 - x0 < 10:
                if "w" in self._mode:
                    x0 = x1 - 10
                else:
                    x1 = x0 + 10
            if y1 - y0 < 10:
                if "n" in self._mode:
                    y0 = y1 - 10
                else:
                    y1 = y0 + 10
            self.sel = [x0, y0, x1, y1]

        self._clamp_sel()
        self._apply_ratio_live()
        self._clamp_sel()
        self._render()
        self._notify()

    def _apply_ratio_live(self):
        ratio = self._ratio()
        if not ratio:
            return
        x0, y0, x1, y1 = self.sel
        ow = (x1 - x0) / self.sx
        oh = (y1 - y0) / self.sy
        if ow / oh > ratio:
            ow = oh * ratio
        else:
            oh = ow / ratio
        left, top, right, bottom = self._bounds()
        fit = min(1.0, (right - left) / self.sx / ow,
                  (bottom - top) / self.sy / oh)
        width = ow * fit * self.sx
        height = oh * fit * self.sy
        mode = self._mode or ""
        if "w" in mode:
            x0 = x1 - width
        elif "e" in mode:
            x1 = x0 + width
        else:
            cx = (x0 + x1) / 2
            x0, x1 = cx - width / 2, cx + width / 2
        if "n" in mode:
            y0 = y1 - height
        elif "s" in mode:
            y1 = y0 + height
        else:
            cy = (y0 + y1) / 2
            y0, y1 = cy - height / 2, cy + height / 2
        self.sel = [x0, y0, x1, y1]

    def _release(self, _event=None):
        self._mode = None

    def _hover(self, event):
        mode = self._hit(event.x, event.y)
        cursor = {
            "nw": "size_nw_se", "se": "size_nw_se",
            "ne": "size_ne_sw", "sw": "size_ne_sw",
            "n": "sb_v_double_arrow", "s": "sb_v_double_arrow",
            "e": "sb_h_double_arrow", "w": "sb_h_double_arrow",
            "move": "fleur", "box": "crosshair",
        }.get(mode, "")
        self.configure(cursor=cursor)

    # -- результат ---------------------------------------------------------
    def get_crop(self) -> tuple[int, int, int, int] | None:
        x0, y0, x1, y1 = self.sel
        cx = round((x0 - self.ox) / self.sx)
        cy = round((y0 - self.oy) / self.sy)
        cw = round((x1 - x0) / self.sx)
        ch = round((y1 - y0) / self.sy)
        cx = max(0, min(cx, self.orig_w - 1))
        cy = max(0, min(cy, self.orig_h - 1))
        cw = max(1, min(cw, self.orig_w - cx))
        ch = max(1, min(ch, self.orig_h - cy))
        if cx == 0 and cy == 0 and cw >= self.orig_w and ch >= self.orig_h:
            return None
        return cx, cy, cw, ch

    def display_size(self) -> tuple[int, int]:
        crop = self.get_crop()
        if crop is None:
            return self.orig_w, self.orig_h
        return crop[2], crop[3]

    def _notify(self):
        self.on_change(*self.display_size())

    def _render(self):
        img = self.base.copy()
        x0, y0, x1, y1 = self.sel
        left, top, right, bottom = self._bounds()
        overlay = Image.new("RGBA", (self.w, self.h), (0, 0, 0, 0))
        draw = ImageDraw.Draw(overlay)
        if y0 > top:
            draw.rectangle([left, top, right, y0], fill=(0, 0, 0, 150))
        if y1 < bottom:
            draw.rectangle([left, y1, right, bottom], fill=(0, 0, 0, 150))
        if x0 > left:
            draw.rectangle([left, y0, x0, y1], fill=(0, 0, 0, 150))
        if x1 < right:
            draw.rectangle([x1, y0, right, y1], fill=(0, 0, 0, 150))
        img = Image.alpha_composite(img, overlay)
        draw = ImageDraw.Draw(img)
        draw.rectangle([x0, y0, x1, y1], outline=self.c["fg"], width=2)

        # правило третей
        for part in (1 / 3, 2 / 3):
            gx = x0 + (x1 - x0) * part
            gy = y0 + (y1 - y0) * part
            draw.line([gx, y0, gx, y1], fill=(255, 255, 255, 90))
            draw.line([x0, gy, x1, gy], fill=(255, 255, 255, 90))

        for hx, hy in self._handles().values():
            draw.ellipse([hx - 5, hy - 5, hx + 5, hy + 5],
                         fill="#ffffff", outline=self.c["fg"], width=1)

        self._photo = ImageTk.PhotoImage(img)
        self.delete("all")
        self.create_image(0, 0, anchor="nw", image=self._photo)


# --------------------------------------------------------------------------- #
#  Окно редактора
# --------------------------------------------------------------------------- #

class EditorWindow:
    WIDTH = 760
    PAD = 22

    def __init__(self, app, job):
        self.app = app
        self.job = job
        self.c = app.c
        self.win = None
        self.body = None
        self.timeline = None
        self.crop_canvas = None
        self.duration = 0.0
        self._tempdir = None
        self._closed = False
        self._assets = queue.Queue()
        self._preview_queue = queue.Queue()
        self._preview_busy = False
        self._preview_count = 0
        self._start_var = tk.StringVar(value="0:00.0")
        self._end_var = tk.StringVar(value="0:00.0")
        self._length_var = tk.StringVar(value="0:00.0")
        self._size_var = tk.StringVar(value="")
        self._aspect_var = tk.StringVar(value=t("aspect_free"))
        self._is_image = job.kind == "image"

    # -- окно --------------------------------------------------------------
    def open(self):
        if self.win is not None:
            try:
                if self.win.winfo_exists():
                    self.focus()
                    return
            except Exception:
                pass
            self.win = None
        if self._tempdir is None or not self._tempdir.exists():
            self._tempdir = Path(tempfile.mkdtemp(prefix="dropconvert-edit-"))

        c = self.c
        win = tk.Toplevel(self.app.root)
        self.win = win
        win.withdraw()
        title_key = "editor_crop_title" if self._is_image else "editor_trim_title"
        win.title(f"{t(title_key)} — {self.job.src.name}")
        win.configure(bg=c["bg"])
        win.resizable(False, False)
        win.transient(self.app.root)
        win.protocol("WM_DELETE_WINDOW", self.close)
        if self.app.icon_path.exists():
            try:
                win.iconbitmap(str(self.app.icon_path))
            except Exception:
                pass

        outer = tk.Frame(win, bg=c["bg"], padx=self.PAD, pady=16)
        outer.pack(fill="both", expand=True)

        header = tk.Frame(outer, bg=c["bg"])
        header.pack(fill="x", pady=(0, 10))
        tk.Label(header, text=self.job.src.name, bg=c["bg"], fg=c["fg"],
                 font=ui_font(12, True), anchor="w").pack(anchor="w")
        self._subtitle = tk.Label(
            header, text="", bg=c["bg"], fg=c["muted"],
            font=ui_font(8), anchor="w")
        self._subtitle.pack(anchor="w")

        self.body = tk.Frame(outer, bg=c["bg"])
        self.body.pack(fill="x")

        footer = tk.Frame(outer, bg=c["bg"])
        footer.pack(fill="x", pady=(12, 0))
        if not self._is_image:
            self.preview_btn = RoundButton(
                footer, t("editor_preview"), self.preview, c, kind="ghost",
                height=34, radius=10, bg=c["bg"])
            self.preview_btn.pack(side="left")
        RoundButton(footer, t("reset"), self.reset, c, kind="ghost",
                    height=34, radius=10, bg=c["bg"]).pack(
                        side="left", padx=(8, 0))
        RoundButton(footer, t("editor_apply"), self.apply, c, kind="primary",
                    height=34, radius=10, bg=c["bg"]).pack(side="right")
        RoundButton(footer, t("cancel"), self.close, c, kind="ghost",
                    height=34, radius=10, bg=c["bg"]).pack(
                        side="right", padx=(0, 8))

        if not self._is_image:
            hint = tk.Label(
                outer, text=t("editor_preview_hint"), bg=c["bg"],
                fg=c["muted"], font=ui_font(8), anchor="w")
            hint.pack(fill="x", pady=(6, 0))

        win.bind("<Escape>", lambda _e: self.close())
        win.bind("<Return>", lambda _e: self.apply())

        self._place(win, 760, 420 if not self._is_image else 620)
        self._show(win)

        if self._is_image:
            self._build_crop()
        else:
            self._show_loading()
            threading.Thread(target=self._load_trim_assets, daemon=True).start()
            self._poll_assets()

    def _place(self, win, width: int, height: int):
        root = self.app.root
        rw, rh = root.winfo_width(), root.winfo_height()
        rx, ry = root.winfo_rootx(), root.winfo_rooty()
        x = rx + (rw - width) // 2
        y = ry + (rh - height) // 2
        sw, sh = win.winfo_screenwidth(), win.winfo_screenheight()
        x = max(8, min(x, sw - width - 8))
        y = max(8, min(y, sh - height - 8))
        win.geometry(f"{width}x{height}+{x}+{y}")

    def _show(self, win):
        try:
            win.attributes("-alpha", 0.0)
        except Exception:
            pass
        win.deiconify()
        win.update_idletasks()
        apply_titlebar_theme(win, self.app.dark)
        round_window_corners(win)
        win.lift()
        win.focus_force()
        try:
            win.after(60, lambda: apply_titlebar_theme(win, self.app.dark))
        except Exception:
            pass
        anim = Animator(win)

        def frame(progress):
            try:
                win.attributes("-alpha", progress)
            except Exception:
                pass

        def done():
            try:
                win.attributes("-alpha", 1.0)
            except Exception:
                pass

        anim.run(150, frame, on_done=done)

    def focus(self):
        if self.win is None:
            return
        try:
            self.win.deiconify()
            self.win.lift()
            self.win.focus_force()
        except Exception:
            pass

    def close(self):
        if self._closed:
            return
        self._closed = True
        try:
            if self.win is not None:
                self.win.destroy()
        except Exception:
            pass
        self.win = None
        if self._tempdir is not None:
            shutil.rmtree(self._tempdir, ignore_errors=True)
            self._tempdir = None
        self.app.editor_closed(self)

    # -- карточка ----------------------------------------------------------
    def _card(self, height: int):
        c = self.c
        width = self.WIDTH - 2 * self.PAD
        holder = tk.Canvas(self.body, bg=c["bg"], width=width, height=height,
                           highlightthickness=0, bd=0)
        holder.pack(fill="x", pady=(0, 10))
        photo = rounded_photo(width, height, 14, c["card"])
        if photo is not None:
            holder.create_image(0, 0, anchor="nw", image=photo)
            holder._bg_photo = photo
        inner = tk.Frame(holder, bg=c["card"])
        holder.create_window(14, 14, anchor="nw", window=inner,
                             width=width - 28)
        return inner

    # -- видео/аудио -------------------------------------------------------
    def _show_loading(self):
        c = self.c
        box = tk.Frame(self.body, bg=c["bg"], height=250)
        box.pack(fill="x")
        tk.Label(box, text=t("editor_preparing"), bg=c["bg"], fg=c["muted"],
                 font=ui_font(10)).pack(pady=100)

    def _load_trim_assets(self):
        try:
            duration, has_video, has_audio = probe_media(self.job.src)
        except Exception as exc:
            self._assets.put(("error", str(exc)))
            return
        if not duration or duration <= 0:
            self._assets.put(("error", t("editor_no_duration")))
            return
        if self._closed or self._tempdir is None:
            return
        band = (TrimCanvas.WIDTH - 2 * TrimCanvas.PAD,
                TrimCanvas.HEIGHT - 40 - TrimCanvas.PAD)
        if has_video:
            image = build_filmstrip(self.job.src, duration, self._tempdir,
                                    self.c, size=band)
        elif has_audio:
            image = build_waveform(self.job.src, self._tempdir, self.c,
                                   size=band)
        else:
            image = None
        if image is None:
            self._assets.put(("error", t("editor_preview_error", message="")))
            return
        self._assets.put(("ok", duration, image))

    def _poll_assets(self):
        if self._closed or self.win is None:
            return
        try:
            kind, *rest = self._assets.get_nowait()
        except queue.Empty:
            self.win.after(80, self._poll_assets)
            return
        if kind == "error":
            messagebox.showerror(t("editor_error_title"),
                                 t("editor_error_text", message=rest[0]),
                                 parent=self.win)
            self.close()
            return

        duration, image = rest
        self.duration = float(duration)
        self._build_trim(image)

    def _build_trim(self, image: Image.Image):
        if self.win is None or self._closed:
            return
        for child in self.body.winfo_children():
            child.destroy()
        self._subtitle.configure(
            text=t("editor_trim_subtitle", kind=t(f"kind_{self.job.kind}"),
                   duration=format_time(self.duration)))

        inner = self._card(230)
        start, end = self.job.trim or (0.0, self.duration)
        start = max(0.0, min(start, self.duration))
        end = max(start + 0.1, min(end, self.duration))
        self.timeline = TrimCanvas(
            inner, self.c, image, self.duration, start, end,
            self._times_changed)
        self.timeline.pack()

        row = tk.Frame(inner, bg=self.c["card"])
        row.pack(fill="x", padx=2, pady=(4, 0))
        for index, (caption, var) in enumerate((
                (t("editor_start"), self._start_var),
                (t("editor_length"), self._length_var),
                (t("editor_end"), self._end_var))):
            cell = tk.Frame(row, bg=self.c["card"])
            cell.grid(row=0, column=index, sticky="ew")
            row.grid_columnconfigure(index, weight=1)
            tk.Label(cell, text=caption, bg=self.c["card"],
                     fg=self.c["muted"], font=ui_font(8),
                     anchor="w").pack(anchor="w")
            tk.Label(cell, textvariable=var, bg=self.c["card"],
                     fg=self.c["fg"], font=ui_font(9, True),
                     anchor="w").pack(anchor="w")

        tk.Label(self.body, text=t("editor_trim_hint"), bg=self.c["bg"],
                 fg=self.c["muted"], font=ui_font(8), anchor="w",
                 wraplength=self.WIDTH - 2 * self.PAD,
                 justify="left").pack(fill="x")
        self._times_changed(start, end)

    def _times_changed(self, start: float, end: float):
        self._start_var.set(format_time(start, True))
        self._end_var.set(format_time(end, True))
        self._length_var.set(format_time(end - start, True))

    def preview(self):
        if self._preview_busy or self.timeline is None or self._tempdir is None:
            return
        start, end = self.timeline.get_range()
        if end - start < 0.1:
            return
        self._preview_busy = True
        self.preview_btn.set_text(t("editor_preparing"))
        self.preview_btn.set_enabled(False)
        self._preview_count += 1
        index = self._preview_count
        threading.Thread(
            target=self._make_preview, args=(start, end, index),
            daemon=True,
        ).start()
        self.win.after(80, self._poll_preview)

    def _make_preview(self, start: float, end: float, index: int):
        duration = max(0.1, end - start)
        _duration, has_video, has_audio = probe_media(self.job.src)
        if has_video:
            out = self._tempdir / f"preview_{index}.mp4"
            args = [
                FFMPEG, "-v", "error", "-y", "-ss", f"{start:.3f}",
                "-i", str(self.job.src), "-t", f"{duration:.3f}",
                "-map", "0:v:0", "-map", "0:a:0?",
                "-c:v", "libx264", "-preset", "veryfast", "-crf", "26",
                "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "160k",
                "-movflags", "+faststart", str(out),
            ]
        elif has_audio:
            out = self._tempdir / f"preview_{index}.mp3"
            args = [
                FFMPEG, "-v", "error", "-y", "-ss", f"{start:.3f}",
                "-i", str(self.job.src), "-t", f"{duration:.3f}",
                "-vn", "-c:a", "libmp3lame", "-b:a", "192k", str(out),
            ]
        else:
            self._preview_queue.put(("error", t("editor_no_duration")))
            return
        ok, message = _run_ffmpeg(args, timeout=180)
        if ok and out.exists():
            self._preview_queue.put(("ok", out))
        else:
            self._preview_queue.put(("error", message))

    def _poll_preview(self):
        if self._closed or self.win is None:
            return
        try:
            kind, payload = self._preview_queue.get_nowait()
        except queue.Empty:
            self.win.after(100, self._poll_preview)
            return
        self._preview_busy = False
        self.preview_btn.set_text(t("editor_preview"))
        self.preview_btn.set_enabled(True)
        if kind == "error":
            messagebox.showerror(
                t("editor_error_title"),
                t("editor_preview_error", message=payload or ""),
                parent=self.win)
            return
        try:
            if os.name == "nt":
                os.startfile(str(payload))
            else:
                subprocess.Popen(["xdg-open", str(payload)])
        except Exception as exc:
            messagebox.showerror(
                t("editor_error_title"),
                t("editor_preview_error", message=str(exc)),
                parent=self.win)

    # -- изображения -------------------------------------------------------
    def _build_crop(self):
        try:
            with Image.open(self.job.src) as raw:
                image = ImageOps.exif_transpose(raw).convert("RGBA")
        except Exception as exc:
            messagebox.showerror(t("editor_error_title"),
                                 t("editor_error_text", message=str(exc)),
                                 parent=self.win)
            self.close()
            return
        self.orig_size = image.size
        self._subtitle.configure(text=t(
            "editor_crop_subtitle", kind=t("kind_image"),
            w=self.orig_size[0], h=self.orig_size[1]))

        row = tk.Frame(self.body, bg=self.c["bg"])
        row.pack(fill="x", pady=(0, 8))
        tk.Label(row, text=t("editor_aspect"), bg=self.c["bg"],
                 fg=self.c["muted"], font=ui_font(8)).pack(side="left")
        options = [
            t("aspect_free"), t("aspect_original"), t("aspect_square"),
            t("aspect_4_3"), t("aspect_3_2"), t("aspect_16_9"),
        ]
        self._aspects = {
            t("aspect_free"): None,
            t("aspect_original"): self.orig_size[0] / self.orig_size[1],
            t("aspect_square"): 1.0,
            t("aspect_4_3"): 4 / 3,
            t("aspect_3_2"): 3 / 2,
            t("aspect_16_9"): 16 / 9,
        }
        RoundSelect(row, options, self._aspect_var, self.c,
                    width=170, height=30, bg=self.c["bg"],
                    command=self._aspect_changed).pack(side="right")

        inner = self._card(400)
        self.crop_canvas = CropCanvas(
            inner, self.c, image, self.orig_size, self.job.crop,
            self._crop_changed)
        self.crop_canvas.pack()
        tk.Label(inner, textvariable=self._size_var, bg=self.c["card"],
                 fg=self.c["fg"], font=ui_font(9, True),
                 anchor="w").pack(fill="x", padx=2, pady=(6, 0))
        tk.Label(self.body, text=t("editor_crop_hint"), bg=self.c["bg"],
                 fg=self.c["muted"], font=ui_font(8), anchor="w",
                 wraplength=self.WIDTH - 2 * self.PAD,
                 justify="left").pack(fill="x")
        self._crop_changed(*self.crop_canvas.display_size())

    def _aspect_changed(self, label: str):
        if self.crop_canvas is None:
            return
        self.crop_canvas.set_aspect(self._aspects.get(label))

    def _crop_changed(self, width: int, height: int):
        self._size_var.set(t("editor_size", w=width, h=height))

    # -- действия ----------------------------------------------------------
    def reset(self):
        if self.timeline is not None:
            self.timeline.set_range(0.0, self.duration)
        elif self.crop_canvas is not None:
            self.crop_canvas.reset()

    def apply(self):
        if self._closed:
            return
        if self._is_image:
            if self.crop_canvas is None:
                return
            crop = self.crop_canvas.get_crop()
            if crop and crop[2] >= self.orig_size[0] and \
                    crop[3] >= self.orig_size[1]:
                crop = None
            self.app.apply_edit(self.job, trim=None, crop=crop)
        else:
            if self.timeline is None:
                return
            start, end = self.timeline.get_range()
            if start <= 0.01 and end >= self.duration - 0.01:
                trim = None
            else:
                trim = (start, end)
            self.app.apply_edit(self.job, trim=trim, crop=None)
        self.close()
