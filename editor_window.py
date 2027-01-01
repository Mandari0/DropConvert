#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Редактор DropConvert: предпросмотр видео, обрезка и кадрирование."""

from __future__ import annotations

import io
import os
import queue
import shutil
import subprocess
import tempfile
import threading
import time
import tkinter as tk
from collections import deque
from pathlib import Path
from tkinter import messagebox

from PIL import Image, ImageDraw, ImageOps, ImageTk

try:
    import winsound
except Exception:  # не Windows — звук предпросмотра недоступен
    winsound = None

from ffmpeg_core import FFMPEG, probe_media
from i18n import format_time, t
from ui_kit import (
    Animator, RoundButton, RoundSelect, apply_titlebar_theme,
    round_window_corners, rounded_photo, ui_font,
)


# Тёмный «экран» монитора предпросмотра — одинаковый в обеих темах.
SCREEN_BG = "#0e1015"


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
#  Предпросмотр видео: кадры напрямую из ffmpeg, без временных файлов
# --------------------------------------------------------------------------- #

def grab_frame(src: Path, at: float, dw: int | None = None,
               dh: int | None = None) -> Image.Image | None:
    """Один кадр в момент `at`: ffmpeg отдаёт PNG в pipe, на диск ничего не пишем."""
    args = [
        FFMPEG, "-hide_banner", "-loglevel", "error", "-nostdin",
        "-ss", f"{max(0.0, float(at)):.3f}", "-i", str(src),
        "-frames:v", "1", "-an",
    ]
    if dw and dh:
        args += ["-vf", f"scale={int(dw)}:{int(dh)}:flags=bilinear"]
    args += ["-f", "image2pipe", "-vcodec", "png", "-"]
    try:
        proc = subprocess.run(args, stdout=subprocess.PIPE,
                              stderr=subprocess.DEVNULL, timeout=30,
                              **_popen_kwargs())
    except Exception:
        return None
    if not proc.stdout:
        return None
    try:
        with Image.open(io.BytesIO(proc.stdout)) as raw:
            raw.load()
            return raw.convert("RGB")
    except Exception:
        return None


def fit_size(ow: int, oh: int, mw: int, mh: int) -> tuple[int, int]:
    """Вписать кадр ow×oh в область mw×mh с сохранением пропорций."""
    ow, oh = max(1, int(ow)), max(1, int(oh))
    scale = min(mw / ow, mh / oh)
    return max(2, int(round(ow * scale))), max(2, int(round(oh * scale)))


class FrameSeeker(threading.Thread):
    """Фоновый поток «покадрового» предпросмотра.

    Держит только последний запрос: пока мышь ведут по дорожке, промежуточные
    позиции пропускаются и ffmpeg не запускается на каждый пиксель.
    """

    def __init__(self, src: Path, results: queue.Queue, dw: int, dh: int):
        super().__init__(daemon=True)
        self.src = src
        self.results = results
        self.dw = int(dw)
        self.dh = int(dh)
        self._cond = threading.Condition()
        self._at = None
        self._token = 0
        self._closed = False

    def request(self, at: float, token: int):
        with self._cond:
            self._at = float(at)
            self._token = int(token)
            self._cond.notify()

    def close(self):
        with self._cond:
            self._closed = True
            self._cond.notify()

    def run(self):
        while True:
            with self._cond:
                while self._at is None and not self._closed:
                    self._cond.wait()
                if self._closed:
                    return
                at, token = self._at, self._token
                self._at = None
            image = grab_frame(self.src, at, self.dw, self.dh)
            if self._closed:
                return
            self.results.put(("seek_frame", token, at, image))


class FrameStream(threading.Thread):
    """Декодирует выбранный фрагмент в поток RGB-кадров (rawvideo pipe).

    Никакого рендера и временных файлов: ffmpeg отдаёт готовые кадры нужного
    размера, а окно показывает их по мере поступления.
    """

    def __init__(self, src: Path, start: float, end: float, dw: int, dh: int,
                 results: queue.Queue, gen: int, fps: int):
        super().__init__(daemon=True)
        self.src = src
        self.t0 = float(start)
        self.t1 = float(end)
        self.dw = int(dw)
        self.dh = int(dh)
        self.results = results
        self.gen = int(gen)
        self.fps = int(fps)
        self.stop_event = threading.Event()
        self.proc = None
        self._frame_bytes = self.dw * self.dh * 3

    def run(self):
        duration = max(0.05, self.t1 - self.t0)
        args = [
            FFMPEG, "-hide_banner", "-loglevel", "error", "-nostdin",
            "-ss", f"{self.t0:.3f}", "-i", str(self.src),
            "-t", f"{duration:.3f}", "-an",
            "-vf", f"fps={self.fps},scale={self.dw}:{self.dh}:flags=bilinear",
            "-f", "rawvideo", "-pix_fmt", "rgb24", "-",
        ]
        try:
            self.proc = subprocess.Popen(
                args, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                bufsize=self._frame_bytes * 2, **_popen_kwargs(),
            )
        except Exception:
            self.results.put(("stream_end", self.gen))
            return
        size = self._frame_bytes
        try:
            while not self.stop_event.is_set():
                data = self.proc.stdout.read(size)
                if not data or len(data) < size:
                    break
                image = Image.frombytes("RGB", (self.dw, self.dh), data)
                while not self.stop_event.is_set():
                    try:
                        self.results.put(("frame", self.gen, image), timeout=0.1)
                        break
                    except queue.Full:
                        continue
        except Exception:
            pass
        finally:
            self._kill()
        self.results.put(("stream_end", self.gen))

    def _kill(self):
        proc = self.proc
        self.proc = None
        if proc is not None:
            try:
                proc.terminate()
            except Exception:
                pass
            try:
                proc.stdout.close()
            except Exception:
                pass

    def stop(self):
        self.stop_event.set()
        self._kill()


# --------------------------------------------------------------------------- #
#  Таймлайн обрезки
# --------------------------------------------------------------------------- #

class TrimCanvas(tk.Canvas):
    PAD = 10
    WIDTH = 680
    HEIGHT = 150

    def __init__(self, parent, colors, image: Image.Image | None,
                 duration: float, start: float, end: float, on_change,
                 on_seek=None):
        super().__init__(parent, width=self.WIDTH, height=self.HEIGHT,
                         bg=colors["card"], highlightthickness=0, bd=0)
        self.c = colors
        self.duration = max(0.1, float(duration))
        self.start = max(0.0, min(float(start), self.duration))
        self.end = max(self.start + 0.05, min(float(end), self.duration))
        self.on_change = on_change
        self.on_seek = on_seek
        self.playhead = self.start
        self.w, self.h = self.WIDTH, self.HEIGHT
        self.iw = self.w - 2 * self.PAD
        self.y0 = self.PAD
        self.y1 = self.h - 40
        band = (self.iw, self.y1 - self.y0)
        self.base = Image.new("RGBA", (self.w, self.h), (0, 0, 0, 0))
        if image is not None:
            if image.size != band:
                image = ImageOps.fit(image, band, Image.Resampling.LANCZOS)
            self.base.alpha_composite(image.convert("RGBA"), (self.PAD, self.y0))
        self._photo = None
        self._mode = None
        self._offset = 0.0
        self._press_x = 0
        self._moved = False
        self._edge_off = 0.0
        self._ph_line = None
        self._ph_knob = None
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

    # -- курсор воспроизведения (двигается без перерисовки картинки) --------
    def set_playhead(self, value: float):
        self.playhead = max(0.0, min(self.duration, float(value)))
        self._place_playhead()

    def _place_playhead(self):
        if self._ph_line is None or self._ph_knob is None:
            return
        x = self._x(self.playhead)
        self.coords(self._ph_line, x, self.y0 + 2, x, self.y1)
        self.coords(self._ph_knob, x - 5, self.y0 - 5, x + 5, self.y0 + 5)

    def _draw_playhead(self):
        x = self._x(self.playhead)
        self._ph_line = self.create_line(x, self.y0 + 2, x, self.y1,
                                         fill=self.c["fg"], width=2)
        self._ph_knob = self.create_oval(x - 5, self.y0 - 5, x + 5, self.y0 + 5,
                                         fill=self.c["fg"],
                                         outline=self.c["card"], width=1)

    def _seek(self, value: float):
        self.set_playhead(value)
        if self.on_seek is not None:
            self.on_seek(self.playhead)

    # -- мышь ----------------------------------------------------------------
    def _press(self, event):
        x = event.x
        x0, x1 = self._x(self.start), self._x(self.end)
        self._press_x = x
        self._moved = False
        self._edge_off = 0.0
        if abs(x - x0) <= 14:
            self._mode = "start"
            self._edge_off = self._time(x) - self.start
        elif abs(x - x1) <= 14:
            self._mode = "end"
            self._edge_off = self._time(x) - self.end
        elif x0 < x < x1:
            self._mode = "move"
            self._offset = self._time(x) - self.start
        else:
            self._mode = "scrub"
        self._drag(event)

    def _drag(self, event):
        if self._mode is None:
            return
        if abs(event.x - self._press_x) > 2:
            self._moved = True
        value = self._time(event.x)
        if self._mode == "scrub":
            self._seek(value)
            return
        if self._mode == "move":
            length = self.end - self.start
            new_start = max(0.0, min(value - self._offset,
                                     self.duration - length))
            self.start = new_start
            self.end = new_start + length
            self._render()
            self.on_change(self.start, self.end)
            return
        self._set_edge(self._mode, value - self._edge_off)
        self._render()
        self.on_change(self.start, self.end)
        self._seek(self.start if self._mode == "start" else self.end)

    def _set_edge(self, edge: str, value: float):
        gap = self._min_len()
        if edge == "start":
            self.start = max(0.0, min(value, self.end - gap))
        else:
            self.end = min(self.duration, max(value, self.start + gap))

    def _release(self, _event=None):
        mode, self._mode = self._mode, None
        if mode == "move" and not self._moved:
            # клик без перетаскивания внутри выделения — просто перейти к кадру
            self._seek(self._time(self._press_x))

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
                       outline=self.c["accent"], width=2)
        middle = (top + bottom) / 2
        for x in (x0, x1):
            draw.rounded_rectangle([x - 4, middle - 22, x + 4, middle + 22],
                                   radius=4, fill=self.c["accent"])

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
        self._draw_playhead()


# --------------------------------------------------------------------------- #
#  Монитор предпросмотра видео с рамкой кадрирования
# --------------------------------------------------------------------------- #

class VideoMonitor(tk.Canvas):
    """Экран предпросмотра: кадр видео + рамка обрезки краёв поверх него."""

    W, H = 688, 387
    OVPAD = 8

    def __init__(self, parent, colors, orig_size: tuple[int, int], on_change,
                 aspect: float | None = None):
        super().__init__(parent, width=self.W, height=self.H, bg=SCREEN_BG,
                         highlightthickness=0, bd=0, cursor="crosshair")
        self.c = colors
        self.orig_w, self.orig_h = int(orig_size[0]), int(orig_size[1])
        self.dw, self.dh = fit_size(self.orig_w, self.orig_h, self.W, self.H)
        self.ox = (self.W - self.dw) // 2
        self.oy = (self.H - self.dh) // 2
        self.sx = self.dw / self.orig_w
        self.sy = self.dh / self.orig_h
        self.aspect = aspect
        self.on_change = on_change
        self.sel = [float(self.ox), float(self.oy),
                    float(self.ox + self.dw), float(self.oy + self.dh)]
        self._mode = None
        self._start_sel = None
        self._anchor = (0, 0)
        self._move_off = (0, 0)
        self._photo = None
        self._ov_photo = None
        self._frame_item = self.create_image(self.ox, self.oy, anchor="nw")
        self._ov_item = self.create_image(self.ox - self.OVPAD,
                                          self.oy - self.OVPAD, anchor="nw")
        self.bind("<ButtonPress-1>", self._press)
        self.bind("<B1-Motion>", self._drag)
        self.bind("<ButtonRelease-1>", self._release)
        self.bind("<Motion>", self._hover)
        self._redraw_overlay()

    # -- кадр ---------------------------------------------------------------
    def show_frame(self, image: Image.Image):
        if image is None:
            return
        if image.size != (self.dw, self.dh):
            image = image.resize((self.dw, self.dh), Image.Resampling.LANCZOS)
        try:
            if image.mode != "RGB":
                image = image.convert("RGB")
            photo = ImageTk.PhotoImage(image)
        except Exception:
            return
        self._photo = photo
        try:
            self.itemconfigure(self._frame_item, image=photo)
        except Exception:
            pass

    # -- границы и рамка -----------------------------------------------------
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

    def _ratio(self):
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
        self._redraw_overlay()
        self._notify()

    def reset(self):
        self.sel = [float(self.ox), float(self.oy),
                    float(self.ox + self.dw), float(self.oy + self.dh)]
        if self._ratio():
            self.set_aspect(self._ratio())
            return
        self._redraw_overlay()
        self._notify()

    # -- мышь ----------------------------------------------------------------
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
        inside = (left <= event.x <= right and top <= event.y <= bottom)
        if not inside:
            self._mode = None
            return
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
        self._redraw_overlay()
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
        if self._mode is not None:
            return
        mode = self._hit(event.x, event.y)
        cursor = {
            "nw": "size_nw_se", "se": "size_nw_se",
            "ne": "size_ne_sw", "sw": "size_ne_sw",
            "n": "sb_v_double_arrow", "s": "sb_v_double_arrow",
            "e": "sb_h_double_arrow", "w": "sb_h_double_arrow",
            "move": "fleur", "box": "crosshair",
        }.get(mode, "arrow")
        self.configure(cursor=cursor)

    # -- результат -----------------------------------------------------------
    def get_crop(self) -> tuple[int, int, int, int] | None:
        x0, y0, x1, y1 = self.sel
        cx = round((x0 - self.ox) / self.sx)
        cy = round((y0 - self.oy) / self.sy)
        cw = round((x1 - x0) / self.sx)
        ch = round((y1 - y0) / self.sy)
        cx = max(0, min(cx, self.orig_w - 2))
        cy = max(0, min(cy, self.orig_h - 2))
        cw = max(2, min(cw, self.orig_w - cx))
        ch = max(2, min(ch, self.orig_h - cy))
        # кодеки видео (yuv420p) любят чётные размеры и смещения
        cx -= cx % 2
        cy -= cy % 2
        cw -= cw % 2
        ch -= ch % 2
        cw = max(2, min(cw, self.orig_w - cx))
        ch = max(2, min(ch, self.orig_h - cy))
        if cx == 0 and cy == 0 and cw >= self.orig_w - 1 and ch >= self.orig_h - 1:
            return None
        return cx, cy, cw, ch

    def display_size(self) -> tuple[int, int]:
        crop = self.get_crop()
        if crop is None:
            return self.orig_w, self.orig_h
        return crop[2], crop[3]

    def _notify(self):
        self.on_change(*self.display_size())

    def _redraw_overlay(self):
        dw, dh, p = self.dw, self.dh, self.OVPAD
        ow, oh = dw + 2 * p, dh + 2 * p
        ov = Image.new("RGBA", (ow, oh), (0, 0, 0, 0))
        draw = ImageDraw.Draw(ov, "RGBA")
        x0, y0, x1, y1 = self.sel
        fx0, fy0, fx1, fy1 = p, p, p + dw, p + dh
        sx0, sy0 = x0 - self.ox + p, y0 - self.oy + p
        sx1, sy1 = x1 - self.ox + p, y1 - self.oy + p
        dim = (6, 8, 12, 155)
        if sy0 > fy0:
            draw.rectangle([fx0, fy0, fx1, sy0], fill=dim)
        if sy1 < fy1:
            draw.rectangle([fx0, sy1, fx1, fy1], fill=dim)
        if sx0 > fx0:
            draw.rectangle([fx0, sy0, sx0, sy1], fill=dim)
        if sx1 < fx1:
            draw.rectangle([sx1, sy0, fx1, sy1], fill=dim)
        for part in (1 / 3, 2 / 3):
            gx = sx0 + (sx1 - sx0) * part
            gy = sy0 + (sy1 - sy0) * part
            draw.line([gx, sy0, gx, sy1], fill=(255, 255, 255, 80))
            draw.line([sx0, gy, sx1, gy], fill=(255, 255, 255, 80))
        accent = self.c["accent"]
        draw.rectangle([sx0, sy0, sx1, sy1], outline=accent, width=2)
        for hx, hy in self._handles().values():
            px = hx - self.ox + p
            py = hy - self.oy + p
            draw.ellipse([px - 5, py - 5, px + 5, py + 5],
                         fill="#ffffff", outline=accent, width=1)
        try:
            photo = ImageTk.PhotoImage(ov)
        except Exception:
            return
        self._ov_photo = photo
        try:
            self.itemconfigure(self._ov_item, image=photo)
        except Exception:
            pass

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
        draw.rectangle([x0, y0, x1, y1], outline=self.c["accent"], width=2)

        # правило третей
        for part in (1 / 3, 2 / 3):
            gx = x0 + (x1 - x0) * part
            gy = y0 + (y1 - y0) * part
            draw.line([gx, y0, gx, y1], fill=(255, 255, 255, 90))
            draw.line([x0, gy, x1, gy], fill=(255, 255, 255, 90))

        for hx, hy in self._handles().values():
            draw.ellipse([hx - 5, hy - 5, hx + 5, hy + 5],
                         fill="#ffffff", outline=self.c["accent"], width=1)

        self._photo = ImageTk.PhotoImage(img)
        self.delete("all")
        self.create_image(0, 0, anchor="nw", image=self._photo)


# --------------------------------------------------------------------------- #
#  Окно редактора
# --------------------------------------------------------------------------- #

class EditorWindow:
    WIDTH = 760
    PAD = 22
    FPS = 24

    def __init__(self, app, job):
        self.app = app
        self.job = job
        self.c = app.c
        self.win = None
        self._outer = None
        self.body = None
        self.timeline = None
        self.crop_canvas = None
        self.monitor = None
        self.play_btn = None
        self.duration = 0.0
        self.has_video = False
        self.has_audio = False
        self._orig_size = (0, 0)
        self._tempdir = None
        self._closed = False
        self._assets = queue.Queue()
        self._events = queue.Queue()
        self._pump_job = None
        self._seeker = None
        self._stream = None
        self._playing = None
        self._play_gen = 0
        self._seek_id = 0
        self._start_var = tk.StringVar(value="0:00.0")
        self._end_var = tk.StringVar(value="0:00.0")
        self._length_var = tk.StringVar(value="0:00.0")
        self._time_var = tk.StringVar(value="")
        self._size_var = tk.StringVar(value="")
        self._aspect_var = tk.StringVar(value=t("aspect_free"))
        self._aspects = {}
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
        self._outer = outer

        header = tk.Frame(outer, bg=c["bg"])
        header.pack(fill="x", pady=(0, 10))
        tk.Label(header, text=self.job.src.name, bg=c["bg"], fg=c["fg"],
                 font=ui_font(14, True), anchor="w").pack(anchor="w")
        self._subtitle = tk.Label(
            header, text="", bg=c["bg"], fg=c["muted"],
            font=ui_font(9), anchor="w")
        self._subtitle.pack(anchor="w")

        self.body = tk.Frame(outer, bg=c["bg"])
        self.body.pack(fill="x")

        footer = tk.Frame(outer, bg=c["bg"])
        footer.pack(fill="x", pady=(12, 0))
        RoundButton(footer, t("reset"), self.reset, c, kind="ghost",
                    height=38, radius=10, bg=c["bg"], icon="rotate",
                    icon_size=15).pack(side="left")
        RoundButton(footer, t("editor_apply"), self.apply, c, kind="primary",
                    height=38, radius=10, bg=c["bg"], icon="check",
                    icon_size=16).pack(side="right")
        RoundButton(footer, t("cancel"), self.close, c, kind="ghost",
                    height=38, radius=10, bg=c["bg"], icon="x",
                    icon_size=15).pack(side="right", padx=(0, 10))

        win.bind("<Escape>", lambda _e: self.close())
        win.bind("<Return>", lambda _e: self.apply())
        win.bind("<space>", self._on_space)
        win.bind("<Left>", lambda _e: self._step_frame(-1))
        win.bind("<Right>", lambda _e: self._step_frame(1))

        self._place(win, self.WIDTH, 420 if not self._is_image else 620)
        self._show(win)

        if self._is_image:
            self._build_crop()
            self._fit_window()
        else:
            self._show_loading()
            threading.Thread(target=self._load_assets, daemon=True).start()
            self._pump()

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

    def _fit_window(self):
        if self._closed or self.win is None or self._outer is None:
            return
        try:
            self.win.update_idletasks()
            height = int(self._outer.winfo_reqheight())
            sh = self.win.winfo_screenheight()
            height = min(height, max(420, sh - 60))
            self._place(self.win, self.WIDTH, height)
            self.win.update_idletasks()
            apply_titlebar_theme(self.win, self.app.dark)
        except Exception:
            pass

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
        self._playing = None
        self._stop_stream()
        self._stop_sound()
        seeker, self._seeker = self._seeker, None
        if seeker is not None:
            try:
                seeker.close()
            except Exception:
                pass
        if self._pump_job is not None:
            try:
                if self.win is not None:
                    self.win.after_cancel(self._pump_job)
            except Exception:
                pass
            self._pump_job = None
        try:
            if self.win is not None:
                self.win.destroy()
        except Exception:
            pass
        self.win = None
        # Отпускаем ссылки на виджеты и Tk-переменные прямо здесь, в главном
        # потоке: иначе циклический сборщик может собрать их в рабочем потоке
        # предпросмотра, и Tk ругается на обращение из чужого потока.
        self.timeline = None
        self.crop_canvas = None
        self.monitor = None
        self.play_btn = None
        self.body = None
        self._outer = None
        for name in ("_start_var", "_end_var", "_length_var",
                     "_time_var", "_size_var", "_aspect_var"):
            setattr(self, name, None)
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
        photo = rounded_photo(width, height, 14, c["card"],
                              c["card_border"], 1)
        if photo is not None:
            holder.create_image(0, 0, anchor="nw", image=photo)
            holder._bg_photo = photo
        inner = tk.Frame(holder, bg=c["card"])
        holder.create_window(14, 14, anchor="nw", window=inner,
                             width=width - 28)
        return inner

    def _show_loading(self):
        c = self.c
        box = tk.Frame(self.body, bg=c["bg"], height=250)
        box.pack(fill="x")
        tk.Label(box, text=t("editor_preparing"), bg=c["bg"], fg=c["muted"],
                 font=ui_font(10)).pack(pady=100)

    # -- фоновая подготовка ------------------------------------------------
    def _load_assets(self):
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
        info = {"duration": float(duration), "has_video": bool(has_video),
                "has_audio": bool(has_audio), "strip": None}
        try:
            if has_video:
                frame = grab_frame(self.job.src, 0.0)
                if frame is None:
                    frame = grab_frame(self.job.src, max(0.0, duration * 0.5))
                if frame is None:
                    self._assets.put(
                        ("error", t("editor_preview_error", message="")))
                    return
                info["orig_size"] = frame.size
                dw, dh = fit_size(frame.size[0], frame.size[1],
                                  VideoMonitor.W, VideoMonitor.H)
                info["view_size"] = (dw, dh)
                if frame.size != (dw, dh):
                    frame = frame.resize((dw, dh), Image.Resampling.LANCZOS)
                info["frame"] = frame
                info["strip"] = build_filmstrip(self.job.src, duration,
                                                self._tempdir, self.c,
                                                size=band)
            elif has_audio:
                info["strip"] = build_waveform(self.job.src, self._tempdir,
                                               self.c, size=band)
        except Exception as exc:
            self._assets.put(("error", str(exc)))
            return
        if not info["has_video"] and info["strip"] is None:
            self._assets.put(("error", t("editor_preview_error", message="")))
            return
        self._assets.put(("ok", info))

    def _pump(self):
        self._pump_job = None
        if self._closed or self.win is None:
            return
        try:
            while True:
                item = self._assets.get_nowait()
                self._handle_asset(item)
                if self._closed or self.win is None:
                    return
        except queue.Empty:
            pass
        try:
            while True:
                self._handle_event(self._events.get_nowait())
        except queue.Empty:
            pass
        self._advance_playback()
        if self._closed or self.win is None:
            return
        try:
            self._pump_job = self.win.after(15, self._pump)
        except Exception:
            self._pump_job = None

    def _drain_events(self):
        try:
            while True:
                self._events.get_nowait()
        except queue.Empty:
            pass

    def _handle_asset(self, item):
        kind, payload = item
        if self._closed or self.win is None:
            return
        if kind == "error":
            messagebox.showerror(t("editor_error_title"),
                                 t("editor_error_text", message=payload),
                                 parent=self.win)
            self.close()
            return
        info = payload
        self.duration = float(info["duration"])
        self.has_video = bool(info["has_video"])
        self.has_audio = bool(info["has_audio"])
        if info["has_video"]:
            self._build_video_editor(info)
        else:
            self._build_audio_editor(info)

    # -- сборка интерфейса ---------------------------------------------------
    def _aspect_options(self, width: int, height: int):
        options = [t("aspect_free"), t("aspect_original"), t("aspect_square"),
                   t("aspect_4_3"), t("aspect_3_2"), t("aspect_16_9")]
        self._aspects = {
            t("aspect_free"): None,
            t("aspect_original"): width / height,
            t("aspect_square"): 1.0,
            t("aspect_4_3"): 4 / 3,
            t("aspect_3_2"): 3 / 2,
            t("aspect_16_9"): 16 / 9,
        }
        return options

    def _build_video_editor(self, info):
        if self.win is None or self._closed:
            return
        c = self.c
        for child in self.body.winfo_children():
            child.destroy()
        self._orig_size = info["orig_size"]
        self._subtitle.configure(text=t(
            "editor_video_subtitle", w=self._orig_size[0],
            h=self._orig_size[1], duration=format_time(self.duration)))
        self._aspect_var.set(t("aspect_free"))

        row = tk.Frame(self.body, bg=c["bg"])
        row.pack(fill="x", pady=(0, 8))
        tk.Label(row, text=t("editor_aspect"), bg=c["bg"], fg=c["muted"],
                 font=ui_font(9)).pack(side="left")
        options = self._aspect_options(*self._orig_size)
        RoundSelect(row, options, self._aspect_var, c, width=170, height=34,
                    bg=c["bg"], command=self._aspect_changed).pack(side="right")

        inner = self._card(VideoMonitor.H + 28)
        self.monitor = VideoMonitor(inner, c, self._orig_size,
                                    self._crop_changed)
        self.monitor.pack()
        if info.get("frame") is not None:
            self.monitor.show_frame(info["frame"])

        self._build_transport(with_size=True)
        self._build_timeline(info["strip"], t("editor_video_hint"))
        self._crop_changed(*self.monitor.display_size())

        dw, dh = self.monitor.dw, self.monitor.dh
        self._seeker = FrameSeeker(self.job.src, self._events, dw, dh)
        self._seeker.start()
        start, _end = self.timeline.get_range()
        self.timeline.set_playhead(start)
        self._update_time_label(start)
        self._request_seek(start)
        self._fit_window()

    def _build_audio_editor(self, info):
        if self.win is None or self._closed:
            return
        for child in self.body.winfo_children():
            child.destroy()
        self._subtitle.configure(text=t(
            "editor_trim_subtitle", kind=t("kind_audio"),
            duration=format_time(self.duration)))
        self._build_transport(with_size=False)
        self._build_timeline(info["strip"], t("editor_audio_hint"))
        start, _end = self.timeline.get_range()
        self.timeline.set_playhead(start)
        self._update_time_label(start)
        self._fit_window()

    def _build_transport(self, with_size: bool):
        c = self.c
        bar = tk.Frame(self.body, bg=c["bg"])
        bar.pack(fill="x", pady=(0, 10))
        self.play_btn = RoundButton(
            bar, t("editor_play"), self.toggle_play, c, kind="primary",
            height=34, radius=10, font=ui_font(9, True), bg=c["bg"],
            icon="play", icon_size=14)
        self.play_btn.pack(side="left")
        tk.Label(bar, textvariable=self._time_var, bg=c["bg"], fg=c["muted"],
                 font=ui_font(9)).pack(side="left", padx=(12, 0))
        if with_size:
            tk.Label(bar, textvariable=self._size_var, bg=c["bg"], fg=c["fg"],
                     font=ui_font(9, True)).pack(side="right")

    def _build_timeline(self, strip, hint_text: str):
        c = self.c
        inner = self._card(230)
        start, end = self.job.trim or (0.0, self.duration)
        start = max(0.0, min(start, self.duration))
        end = max(start + 0.1, min(end, self.duration))
        self.timeline = TrimCanvas(inner, c, strip, self.duration, start, end,
                                   self._times_changed, on_seek=self._on_seek)
        self.timeline.pack()

        row = tk.Frame(inner, bg=c["card"])
        row.pack(fill="x", padx=2, pady=(4, 0))
        for index, (caption, var) in enumerate((
                (t("editor_start"), self._start_var),
                (t("editor_length"), self._length_var),
                (t("editor_end"), self._end_var))):
            cell = tk.Frame(row, bg=c["card"])
            cell.grid(row=0, column=index, sticky="ew")
            row.grid_columnconfigure(index, weight=1)
            tk.Label(cell, text=caption, bg=c["card"],
                     fg=c["muted"], font=ui_font(9),
                     anchor="w").pack(anchor="w")
            tk.Label(cell, textvariable=var, bg=c["card"],
                     fg=c["fg"], font=ui_font(9, True),
                     anchor="w").pack(anchor="w")

        tk.Label(self.body, text=hint_text, bg=c["bg"],
                 fg=c["muted"], font=ui_font(9), anchor="w",
                 wraplength=self.WIDTH - 2 * self.PAD,
                 justify="left").pack(fill="x")
        self._times_changed(start, end)

    def _times_changed(self, start: float, end: float):
        self._start_var.set(format_time(start, True))
        self._end_var.set(format_time(end, True))
        self._length_var.set(format_time(end - start, True))

    def _aspect_changed(self, label: str):
        target = self.monitor if self.monitor is not None else self.crop_canvas
        if target is None:
            return
        target.set_aspect(self._aspects.get(label))
        self.focus()

    def _crop_changed(self, width: int, height: int):
        self._size_var.set(t("editor_size", w=width, h=height))

    # -- предпросмотр кадра ---------------------------------------------------
    def _request_seek(self, at: float):
        if self._seeker is None or self.monitor is None or self._closed:
            return
        self._seek_id += 1
        try:
            self._seeker.request(at, self._seek_id)
        except Exception:
            pass

    def _on_seek(self, at: float):
        self._update_time_label(at)
        if self._playing is None and not self._closed:
            self._request_seek(at)

    def _update_time_label(self, at: float):
        if self._is_image:
            return
        try:
            self._time_var.set(
                f"{format_time(max(0.0, at), True)} / "
                f"{format_time(self.duration, True)}")
        except Exception:
            pass

    # -- воспроизведение выбранного фрагмента ---------------------------------
    def _reset_play_button(self):
        btn = self.play_btn
        if btn is None:
            return
        try:
            btn.set_text(t("editor_play"), "primary", icon="play")
        except Exception:
            pass

    def _stop_stream(self):
        stream, self._stream = self._stream, None
        if stream is not None:
            try:
                stream.stop()
            except Exception:
                pass

    def _stop_sound(self):
        if winsound is None:
            return
        try:
            winsound.PlaySound(None, winsound.SND_PURGE)
        except Exception:
            pass

    def toggle_play(self):
        if self._closed or self.timeline is None:
            return
        if self._playing is not None:
            self._stop_playback()
            return
        start, end = self.timeline.get_range()
        if end - start < 0.08:
            return
        self._stop_stream()
        self._stop_sound()
        self._drain_events()
        self._play_gen += 1
        gen = self._play_gen
        video = self.monitor is not None
        state = {
            "gen": gen, "start": start, "end": end, "index": 0,
            "total": max(1, int(round((end - start) * self.FPS))),
            "pending": deque(), "ended": False, "wall": None, "video": video,
        }
        self._playing = state
        if video:
            self._stream = FrameStream(
                self.job.src, start, end, self.monitor.dw, self.monitor.dh,
                self._events, gen, self.FPS)
            self._stream.start()
        if self.has_audio and winsound is not None:
            threading.Thread(target=self._prepare_sound,
                             args=(gen, start, end), daemon=True).start()
        else:
            state["wall"] = time.perf_counter()
        if self.play_btn is not None:
            self.play_btn.set_text(t("editor_pause"), "ghost",
                                   icon="pause")
        self.timeline.set_playhead(start)
        self._update_time_label(start)

    def _prepare_sound(self, gen: int, start: float, end: float):
        tempdir = self._tempdir
        if winsound is None or tempdir is None:
            self._events.put(("audio_failed", gen))
            return
        out = tempdir / f"sound_{gen}.wav"
        args = [
            FFMPEG, "-hide_banner", "-loglevel", "error", "-nostdin", "-y",
            "-ss", f"{start:.3f}", "-i", str(self.job.src),
            "-t", f"{max(0.05, end - start):.3f}", "-vn",
            "-ac", "1", "-ar", "24000", "-c:a", "pcm_s16le", str(out),
        ]
        ok, _message = _run_ffmpeg(args, timeout=60)
        if ok and out.exists():
            self._events.put(("audio_ready", gen, out))
        else:
            self._events.put(("audio_failed", gen))

    def _start_sound(self, state, path: Path):
        if winsound is not None:
            try:
                winsound.PlaySound(str(path),
                                   winsound.SND_FILENAME | winsound.SND_ASYNC)
            except Exception:
                pass
        if state["wall"] is None:
            state["wall"] = time.perf_counter()

    def _handle_event(self, ev):
        kind = ev[0]
        if kind == "seek_frame":
            _, token, _at, image = ev
            if self._playing is not None or token != self._seek_id:
                return
            if image is not None and self.monitor is not None:
                self.monitor.show_frame(image)
        elif kind == "frame":
            _, gen, image = ev
            state = self._playing
            if state is not None and state["gen"] == gen:
                state["pending"].append(image)
        elif kind == "stream_end":
            _, gen = ev
            state = self._playing
            if state is not None and state["gen"] == gen:
                state["ended"] = True
        elif kind == "audio_ready":
            _, gen, path = ev
            state = self._playing
            if state is not None and state["gen"] == gen:
                self._start_sound(state, path)
        elif kind == "audio_failed":
            _, gen = ev
            state = self._playing
            if (state is not None and state["gen"] == gen
                    and state["wall"] is None):
                state["wall"] = time.perf_counter()

    def _play_position(self, state) -> float:
        if state["video"]:
            return min(state["end"],
                       state["start"] + state["index"] / self.FPS)
        if state["wall"] is None:
            return state["start"]
        return min(state["end"],
                   state["start"] + (time.perf_counter() - state["wall"]))

    def _advance_playback(self):
        state = self._playing
        if state is None or state["wall"] is None:
            return
        elapsed = time.perf_counter() - state["wall"]
        if state["video"]:
            due = min(state["total"], int(elapsed * self.FPS) + 1)
            shown = None
            while state["index"] < due and state["pending"]:
                shown = state["pending"].popleft()
                state["index"] += 1
            if shown is not None:
                if self.monitor is not None:
                    self.monitor.show_frame(shown)
                at = min(state["end"],
                         state["start"] + state["index"] / self.FPS)
                if self.timeline is not None:
                    self.timeline.set_playhead(at)
                self._update_time_label(at)
            if state["index"] >= state["total"]:
                self._finish_playback()
            elif (state["ended"] and not state["pending"]
                  and elapsed >= (state["end"] - state["start"])):
                self._finish_playback()
        else:
            at = min(state["end"], state["start"] + elapsed)
            if self.timeline is not None:
                self.timeline.set_playhead(at)
            self._update_time_label(at)
            if elapsed >= (state["end"] - state["start"]):
                self._finish_playback()

    def _stop_playback(self):
        state = self._playing
        if state is None:
            return
        at = self._play_position(state)
        self._playing = None
        self._stop_stream()
        self._stop_sound()
        self._reset_play_button()
        at = max(0.0, min(at, max(0.0, self.duration - 0.04)))
        if self.timeline is not None:
            self.timeline.set_playhead(at)
        self._update_time_label(at)
        if self.monitor is not None and self.timeline is not None:
            self._request_seek(at)

    def _finish_playback(self):
        state = self._playing
        if state is None:
            return
        self._playing = None
        self._stop_stream()
        self._stop_sound()
        self._reset_play_button()
        at = max(0.0, min(state["end"], max(0.0, self.duration - 0.04)))
        if at < state["start"]:
            at = state["start"]
        if self.timeline is not None:
            self.timeline.set_playhead(at)
        self._update_time_label(at)
        if self.monitor is not None:
            self._request_seek(at)

    # -- клавиатура ----------------------------------------------------------
    def _on_space(self, _event=None):
        if self._is_image or self.timeline is None:
            return None
        self.toggle_play()
        return "break"

    def _step_frame(self, delta: int):
        if self._is_image or self.timeline is None:
            return None
        if self._playing is not None:
            self._stop_playback()
        step = 1.0 / self.FPS
        base = self.timeline.playhead + delta * step
        if self.monitor is not None:
            at = max(0.0, min(max(0.0, self.duration - 0.04), base))
            self.timeline.set_playhead(at)
            self._update_time_label(at)
            self._request_seek(at)
        else:
            at = max(self.timeline.start, min(self.timeline.end, base))
            self.timeline.set_playhead(at)
            self._update_time_label(at)
        return "break"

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
                 fg=self.c["muted"], font=ui_font(9)).pack(side="left")
        options = self._aspect_options(*self.orig_size)
        RoundSelect(row, options, self._aspect_var, self.c,
                    width=170, height=34, bg=self.c["bg"],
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
                 fg=self.c["muted"], font=ui_font(9), anchor="w",
                 wraplength=self.WIDTH - 2 * self.PAD,
                 justify="left").pack(fill="x")
        self._crop_changed(*self.crop_canvas.display_size())

    # -- действия ----------------------------------------------------------
    def reset(self):
        if self._closed:
            return
        if self._playing is not None:
            self._stop_playback()
        if self._is_image:
            if self.crop_canvas is not None:
                self.crop_canvas.reset()
            return
        if self.timeline is None:
            return
        self.timeline.set_range(0.0, self.duration)
        self.timeline.set_playhead(0.0)
        self._update_time_label(0.0)
        if self.monitor is not None:
            self._aspect_var.set(t("aspect_free"))
            self.monitor.aspect = None
            self.monitor.reset()
            self._request_seek(0.0)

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
            self.close()
            return
        if self.timeline is None:
            return
        start, end = self.timeline.get_range()
        if start <= 0.01 and end >= self.duration - 0.01:
            trim = None
        else:
            trim = (start, end)
        crop = None
        if self.monitor is not None:
            crop = self.monitor.get_crop()
        self.app.apply_edit(self.job, trim=trim, crop=crop)
        self.close()
