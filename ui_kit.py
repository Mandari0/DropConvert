#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Небольшой UI-набор в стиле AirMirror.

Скруглённые карточки и кнопки рисуются на Canvas (Pillow, суперсэмплинг),
тема — светлая/тёмная от Windows, как в AirMirror.
"""

from __future__ import annotations

import ctypes
import os
import tkinter as tk
import tkinter.font as tkfont

try:
    from PIL import Image, ImageDraw, ImageTk
    HAS_PIL = True
except Exception:  # pragma: no cover - Pillow лежит в vendor
    HAS_PIL = False


# --------------------------------------------------------------------------- #
#  Тема
# --------------------------------------------------------------------------- #

def system_is_dark() -> bool:
    override = (os.environ.get("DROPCONVERT_THEME")
                or os.environ.get("CONVERTER_THEME") or "").strip().lower()
    if override == "light":
        return False
    if override == "dark":
        return True
    try:
        import winreg
        key = winreg.OpenKey(
            winreg.HKEY_CURRENT_USER,
            r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize",
        )
        value, _ = winreg.QueryValueEx(key, "AppsUseLightTheme")
        return value == 0
    except Exception:
        return True


def resolve_dark(theme: str) -> bool:
    """Тема из настроек: system / light / dark."""
    if theme == "dark":
        return True
    if theme == "light":
        return False
    return system_is_dark()


def palette(dark: bool) -> dict:
    if dark:
        return {
            "bg": "#1c1c1e", "card": "#2c2c2e", "fg": "#f2f2f7",
            "muted": "#98989f", "accent": "#5a5a5e", "border": "#3a3a3c",
            "hover": "#3a3a3c", "danger": "#ff6b6b",
        }
    return {
        "bg": "#f2f2f7", "card": "#ffffff", "fg": "#1c1c1e",
        "muted": "#6e6e73", "accent": "#5a5a5e", "border": "#d8d8dd",
        "hover": "#ececf0", "danger": "#d64545",
    }


def blend(c1: str, c2: str, t: float) -> str:
    t = max(0.0, min(1.0, t))
    a = [int(c1[i:i + 2], 16) for i in (1, 3, 5)]
    b = [int(c2[i:i + 2], 16) for i in (1, 3, 5)]
    return "#%02x%02x%02x" % tuple(int(a[i] + (b[i] - a[i]) * t) for i in range(3))


def ease_out(t: float) -> float:
    t = max(0.0, min(1.0, t))
    return 1 - (1 - t) ** 3


def apply_titlebar_theme(win: tk.Misc, dark: bool):
    """Тёмная/светлая полоса заголовка окна."""
    try:
        win.update_idletasks()
        hwnd = ctypes.windll.user32.GetParent(win.winfo_id()) or win.winfo_id()
        value = ctypes.c_int(1 if dark else 0)
        for attribute in (20, 19):
            if ctypes.windll.dwmapi.DwmSetWindowAttribute(
                    hwnd, attribute, ctypes.byref(value),
                    ctypes.sizeof(value)) == 0:
                break
    except Exception:
        pass


def round_window_corners(win: tk.Misc):
    """Скруглённые углы окна в Windows 11 (на 10 — тихо ничего)."""
    try:
        win.update_idletasks()
        hwnd = ctypes.windll.user32.GetParent(win.winfo_id()) or win.winfo_id()
        pref = ctypes.c_int(2)
        ctypes.windll.dwmapi.DwmSetWindowAttribute(
            hwnd, 33, ctypes.byref(pref), ctypes.sizeof(pref))
    except Exception:
        pass


# --------------------------------------------------------------------------- #
#  Утилиты
# --------------------------------------------------------------------------- #

_FONT_CACHE: dict[tuple, tkfont.Font] = {}


def ui_font(size: int, bold: bool = False, family: str = "Segoe UI") -> tuple:
    return (family, size, "bold" if bold else "normal")


def _measure(text: str, font: tuple) -> int:
    key = (font[0], font[1], font[2] if len(font) > 2 else "normal")
    obj = _FONT_CACHE.get(key)
    if obj is None:
        obj = tkfont.Font(family=key[0], size=key[1], weight=key[2])
        _FONT_CACHE[key] = obj
    return obj.measure(text)


def ellipsize(text: str, font: tuple, max_px: int) -> str:
    if max_px <= 8:
        return ""
    if _measure(text, font) <= max_px:
        return text
    cut = text
    while cut and _measure(cut + "…", font) > max_px:
        cut = cut[:-1]
    return cut + "…"


def ellipsize_path(path: str, font: tuple, max_px: int) -> str:
    """Обрезает путь с начала, оставляя имя папки видимым."""
    path = str(path)
    if _measure(path, font) <= max_px:
        return path
    parts = [p for p in path.replace("/", "\\").split("\\") if p]
    if not parts:
        return ellipsize(path, font, max_px)
    tail = parts[-1]
    for part in reversed(parts[:-1]):
        candidate = f"…\\{part}\\{tail}"
        if _measure(candidate, font) > max_px:
            break
        tail = f"{part}\\{tail}"
    return ellipsize(f"…\\{tail}", font, max_px)


class Animator:
    """Плавная анимация на after(); on_frame получает 0..1."""

    def __init__(self, widget: tk.Misc):
        self.widget = widget
        self.job = None

    def cancel(self):
        if self.job is not None:
            try:
                self.widget.after_cancel(self.job)
            except Exception:
                pass
            self.job = None

    def run(self, duration_ms: int, on_frame, on_done=None, step_ms: int = 16):
        self.cancel()
        frames = max(1, int(duration_ms / step_ms))
        state = {"i": 0}

        def tick():
            self.job = None
            try:
                if not self.widget.winfo_exists():
                    return
            except Exception:
                return
            state["i"] += 1
            on_frame(ease_out(state["i"] / frames))
            if state["i"] < frames:
                self.job = self.widget.after(step_ms, tick)
            elif on_done is not None:
                on_done()

        self.job = self.widget.after(step_ms, tick)


# --------------------------------------------------------------------------- #
#  Скруглённые картинки
# --------------------------------------------------------------------------- #

_ROUND_CACHE: dict[tuple, "ImageTk.PhotoImage"] = {}


def rounded_photo(w: int, h: int, radius: int, fill: str,
                  outline: str | None = None, border: int = 1,
                  key: str | None = None):
    """Сглаженный скруглённый прямоугольник (адаптивный суперсэмплинг)."""
    if not HAS_PIL:
        return None
    w, h, radius = max(1, int(w)), max(1, int(h)), max(0, int(radius))
    cache_key = (w, h, radius, fill, outline, border, key)
    photo = _ROUND_CACHE.get(cache_key)
    if photo is not None:
        return photo
    if len(_ROUND_CACHE) > 300:
        _ROUND_CACHE.clear()

    s = 4 if w * h <= 180_000 else 2
    img = Image.new("RGBA", (w * s, h * s), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    box = [0, 0, w * s - 1, h * s - 1]
    if outline and border > 0:
        draw.rounded_rectangle(box, radius=radius * s, fill=outline)
        b = border * s
        draw.rounded_rectangle(
            [b, b, w * s - 1 - b, h * s - 1 - b],
            radius=max(1, radius - border) * s, fill=fill,
        )
    else:
        draw.rounded_rectangle(box, radius=radius * s, fill=fill)

    img = img.resize((w, h), Image.LANCZOS)
    if key is not None:
        edge = (outline or fill).lstrip("#")
        edge = tuple(int(edge[i:i + 2], 16) for i in (0, 2, 4))
        spot = tuple(int(key.lstrip("#")[i:i + 2], 16) for i in (0, 2, 4))
        mask = img.getchannel("A").point(lambda a: 255 if a >= 128 else 0)
        flat = Image.alpha_composite(Image.new("RGBA", (w, h), edge + (255,)), img)
        img = Image.composite(
            flat, Image.new("RGBA", (w, h), spot + (255,)), mask
        ).convert("RGB")

    photo = ImageTk.PhotoImage(img)
    _ROUND_CACHE[cache_key] = photo
    return photo


# --------------------------------------------------------------------------- #
#  Переключатель
# --------------------------------------------------------------------------- #

class PillToggle(tk.Canvas):
    """iOS-style переключатель с плавно скользящим кружком."""

    def __init__(self, parent, colors, value=False, command=None,
                 width=46, height=26, bg=None):
        super().__init__(
            parent, width=width, height=height, bg=bg or colors["card"],
            highlightthickness=0, bd=0, cursor="hand2",
        )
        self.c = colors
        self.w, self.h = width, height
        self.value = bool(value)
        self.command = command
        self.p = 1.0 if self.value else 0.0
        self.anim = Animator(self)
        self.bind("<Button-1>", self._click)
        self._draw()

    def _draw(self):
        self.delete("all")
        p = self.p
        track = blend(self.c["border"], self.c["accent"], p)
        r = self.h / 2
        self.create_oval(0, 0, self.h, self.h, fill=track, outline="")
        self.create_oval(self.w - self.h, 0, self.w, self.h,
                         fill=track, outline="")
        self.create_rectangle(r, 0, self.w - r, self.h,
                              fill=track, outline="")
        knob = self.h - 6
        x = 3 + (self.w - knob - 6) * p
        shadow = blend(track, "#000000", 0.22)
        self.create_oval(x, 4, x + knob, 4 + knob, fill=shadow, outline="")
        self.create_oval(x, 3, x + knob, 3 + knob,
                         fill="#ffffff", outline="")

    def _animate(self):
        target = 1.0 if self.value else 0.0
        start = self.p

        def frame(t):
            self.p = start + (target - start) * t
            self._draw()

        self.anim.run(130, frame, on_done=lambda: setattr(self, "p", target))

    def _click(self, _event=None):
        self.value = not self.value
        self._animate()
        if self.command:
            self.command(self.value)

    def set(self, value):
        self.value = bool(value)
        self._animate()


# --------------------------------------------------------------------------- #
#  Кнопки
# --------------------------------------------------------------------------- #

class RoundButton(tk.Canvas):
    """Скруглённая кнопка: primary (акцент) или ghost (контур)."""

    def __init__(self, parent, text, command, colors, kind="primary",
                 width=None, height=34, font=None, radius=10, bg=None,
                 icon=None):
        self.c = colors
        self.kind = kind
        self.text = text
        self.icon = icon
        self.command = command
        self.font = font or ui_font(10, True)
        self.radius = radius
        self.w = width or (_measure(text, self.font) + 34)
        self.h = height
        self.enabled = True
        self.hover = 0.0
        self.pressed = False
        self.auto_width = width is None
        super().__init__(
            parent, width=self.w, height=self.h, bg=bg or colors["bg"],
            highlightthickness=0, bd=0, cursor="hand2",
        )
        self.anim = Animator(self)
        self.bind("<ButtonPress-1>", self._press)
        self.bind("<ButtonRelease-1>", self._release)
        self.bind("<Enter>", lambda _e: self._hover(True))
        self.bind("<Leave>", lambda _e: self._hover(False))
        self._draw()

    def _draw(self):
        self.delete("all")
        c = self.c
        h = self.hover
        if self.kind == "primary":
            fill = blend(c["accent"], "#ffffff", 0.12 * h)
            fg, outline = "#ffffff", ""
            if not self.enabled:
                fill, fg = blend(c["accent"], c["bg"], 0.55), c["muted"]
        else:
            fill = blend(c["card"], c["hover"], h)
            fg = c["fg"]
            outline = blend(c["border"], c["fg"], 0.25 * h)
            if not self.enabled:
                fg = c["muted"]
                outline = c["border"]
        if self.pressed and self.enabled:
            fill = blend(fill, "#000000", 0.10)
        photo = rounded_photo(self.w, self.h, self.radius, fill,
                              outline or None, 1 if outline else 0,
                              key=None)
        if photo is not None:
            self.create_image(0, 0, anchor="nw", image=photo)
            self._photo = photo
        else:
            self.configure(bg=fill)
        dy = 1 if (self.pressed and self.enabled) else 0
        if self.icon == "pencil":
            self._draw_pencil(self.w / 2, self.h / 2 + dy, fg, fill)
        else:
            self.create_text(self.w / 2, self.h / 2 + dy, text=self.text,
                             fill=fg, font=self.font)

    def _draw_pencil(self, cx, cy, fg, fill):
        h = min(self.w, self.h) * 0.26
        tip = (cx - h * 1.1, cy + h * 1.1)
        nb1 = (cx + h * 0.03, cy + h * 0.78)
        nb2 = (cx - h * 0.78, cy + h * 0.03)
        b1 = (cx + h * 0.74, cy - h * 0.16)
        b2 = (cx + h * 0.16, cy - h * 0.74)
        self.create_polygon(*tip, *nb1, *nb2, fill=fg, outline="")
        self.create_polygon(*nb1, *b1, *b2, *nb2, fill=fg, outline="")
        self.create_line(*nb1, *nb2, fill=fill, width=1)

    def set_text(self, text, kind=None):
        self.text = text
        if kind is not None:
            self.kind = kind
        if self.auto_width:
            self.w = _measure(text, self.font) + 34
            self.configure(width=self.w)
        self._draw()

    def set_enabled(self, enabled: bool):
        self.enabled = bool(enabled)
        self.configure(cursor="hand2" if enabled else "arrow")
        if not enabled:
            self.pressed = False
            self.hover = 0.0
        self._draw()

    def _hover(self, state):
        if not self.enabled:
            return
        target = 1.0 if state else 0.0
        start = self.hover

        def frame(t):
            self.hover = start + (target - start) * t
            self._draw()

        self.anim.run(110, frame)

    def _press(self, _event=None):
        if not self.enabled:
            return
        self.pressed = True
        self._draw()

    def _release(self, _event=None):
        if not self.enabled or not self.pressed:
            return
        self.pressed = False
        self._draw()
        if self.command:
            self.command()


# --------------------------------------------------------------------------- #
#  Выпадающий список
# --------------------------------------------------------------------------- #

class RoundSelect(tk.Canvas):
    """Компактный select со своим всплывающим списком."""

    ITEM_H = 28
    PAD = 6
    _active = None

    def __init__(self, parent, values, variable, colors, width=120, height=32,
                 command=None, bg=None, prefix=""):
        super().__init__(
            parent, width=width, height=height, bg=bg or colors["card"],
            highlightthickness=0, bd=0, cursor="hand2",
        )
        self.c = colors
        self.values = list(values)
        self.variable = variable
        self.w, self.h = width, height
        self.command = command
        self.prefix = prefix
        self.enabled = True
        self.hover = 0.0
        self.popup = None
        self.popup_anim = None
        self._popup_canvas = None
        self._hover_index = None
        self._fade_index = None
        self._hover_p = 0.0
        self._hover_anim = None
        self._suppress_toggle = False
        self.anim = Animator(self)
        self.bind("<Button-1>", self._toggle)
        self.bind("<Enter>", lambda _e: self._hover(True))
        self.bind("<Leave>", lambda _e: self._hover(False))
        self.variable.trace_add("write", lambda *_a: self._draw())
        self._bind_root = None
        self._bind_root_id = None
        try:
            self._bind_root = self.winfo_toplevel()
            self._bind_root_id = self._bind_root.bind(
                "<Button-1>", self._root_click, add="+")
        except Exception:
            self._bind_root = None
        self.bind("<Destroy>", self._on_destroy, add="+")
        self._draw()

    def _on_destroy(self, event):
        if event.widget is not self:
            return
        self._close_popup()
        if self._bind_root is not None and self._bind_root_id is not None:
            try:
                self._bind_root.unbind("<Button-1>", self._bind_root_id)
            except Exception:
                pass
            self._bind_root_id = None

    def _draw(self):
        self.delete("all")
        c = self.c
        fill = blend(c["card"], c["hover"], self.hover) if self.enabled else c["card"]
        border = (blend(c["border"], c["fg"], 0.25 * self.hover)
                  if self.enabled else c["border"])
        photo = rounded_photo(self.w, self.h, 9, fill, border, 1)
        if photo is not None:
            self.create_image(0, 0, anchor="nw", image=photo)
            self._photo = photo
        fg = c["fg"] if self.enabled else c["muted"]
        x = 12
        if self.prefix:
            self.create_text(x, self.h / 2, text=self.prefix, anchor="w",
                             fill=c["muted"], font=ui_font(9))
            x += _measure(self.prefix, ui_font(9))
        text = self.variable.get()
        max_px = self.w - x - 26
        self.create_text(x, self.h / 2, anchor="w",
                         text=ellipsize(text, ui_font(9), max_px),
                         fill=fg, font=ui_font(9))
        self.create_text(self.w - 15, self.h / 2 + 1, text="▾", anchor="center",
                         fill=(blend(c["muted"], c["fg"], self.hover)
                               if self.enabled
                               else blend(c["muted"], c["card"], 0.5)),
                         font=ui_font(9))

    def set_enabled(self, enabled: bool):
        self.enabled = bool(enabled)
        self.configure(cursor="hand2" if enabled else "arrow")
        self._draw()

    def _hover(self, state):
        if not self.enabled:
            return
        target = 1.0 if state else 0.0
        start = self.hover

        def frame(t):
            self.hover = start + (target - start) * t
            self._draw()

        self.anim.run(110, frame)

    def _toggle(self, _event=None):
        if not self.enabled:
            return
        if self.popup is not None:
            self._close_popup()
            return
        if self._suppress_toggle:
            self._suppress_toggle = False
            return
        self._open_popup()

    def _root_click(self, event):
        if self.popup is None:
            return
        try:
            if str(event.widget).startswith(str(self)):
                return
        except Exception:
            pass
        self._close_popup()

    def _open_popup(self):
        if RoundSelect._active is not None and RoundSelect._active is not self:
            RoundSelect._active._close_popup()
        if self.popup is not None:
            self._close_popup()

        c = self.c
        w = self.w
        h = self.PAD * 2 + self.ITEM_H * len(self.values)
        x = self.winfo_rootx()
        y = self.winfo_rooty() + self.h + 4
        sw, sh = self.winfo_screenwidth(), self.winfo_screenheight()
        if x + w > sw - 8:
            x = max(8, sw - w - 8)
        if y + h > sh - 8:
            y = max(8, self.winfo_rooty() - h - 4)

        key = "#010203"
        top = tk.Toplevel(self.winfo_toplevel())
        self.popup = top
        top.withdraw()
        top.overrideredirect(True)
        try:
            top.attributes("-topmost", True)
        except Exception:
            pass
        top.configure(bg=key)
        transparent = False
        try:
            top.attributes("-transparentcolor", key)
            transparent = True
        except Exception:
            pass

        cv = tk.Canvas(top, width=w, height=h, bg=key if transparent else c["card"],
                       highlightthickness=0, bd=0)
        cv.pack()
        self._popup_canvas = cv
        self._hover_p = 0.0
        self._fade_index = None
        self._hover_anim = Animator(cv)
        card = rounded_photo(w, h, 10, c["card"], c["border"], 1,
                             key=key if transparent else None)
        if card is not None:
            cv.create_image(0, 0, anchor="nw", image=card)
            self._card_photo = card
        self._draw_items()

        cv.bind("<Motion>", self._pop_motion)
        cv.bind("<Leave>", lambda _e: self._set_hover_index(None))
        cv.bind("<Button-1>", self._pop_click)
        top.bind("<Escape>", lambda _e: self._close_popup())
        top.bind("<FocusOut>", self._popup_focus_out)

        top.geometry(f"{w}x{h}+{x}+{y}")
        top.deiconify()
        RoundSelect._active = self
        try:
            top.lift()
            top.focus_force()
        except Exception:
            pass

        try:
            top.attributes("-alpha", 0.0)
        except Exception:
            return

        def frame(t):
            try:
                top.attributes("-alpha", t)
                top.geometry(f"{w}x{h}+{x}+{y + int(5 * (1 - t))}")
            except Exception:
                pass

        def done():
            try:
                top.attributes("-alpha", 1.0)
                top.geometry(f"{w}x{h}+{x}+{y}")
            except Exception:
                pass

        self.popup_anim = Animator(top)
        self.popup_anim.run(100, frame, on_done=done)

    def _popup_focus_out(self, _event=None):
        if self.popup is None:
            return
        try:
            px, py = self.winfo_pointerxy()
            widget = self.winfo_containing(px, py)
            on_self = widget is not None and str(widget).startswith(str(self))
        except Exception:
            on_self = False
        if on_self:
            self._suppress_toggle = True
            self.after(250, lambda: setattr(self, "_suppress_toggle", False))
        self._close_popup()

    def _draw_items(self):
        cv = self._popup_canvas
        if cv is None:
            return
        cv.delete("item")
        c = self.c
        current = self.variable.get()
        p = self._hover_p
        for i, value in enumerate(self.values):
            y = self.PAD + i * self.ITEM_H
            hovered = i == self._fade_index and p > 0.0
            if hovered:
                fill = blend(c["card"], c["hover"], p)
                ph = rounded_photo(self.w - 12, self.ITEM_H - 2, 7, fill)
                if ph is not None:
                    cv.create_image(6, y + 1, anchor="nw", image=ph, tags="item")
                    self._hover_photo = ph
            selected = value == current
            if selected:
                text_fill = c["fg"]
            elif hovered:
                text_fill = blend(c["muted"], c["fg"], p)
            else:
                text_fill = c["muted"]
            cv.create_text(
                16, y + self.ITEM_H / 2, text=value, anchor="w", tags="item",
                fill=text_fill,
                font=ui_font(9, bold=selected),
            )

    def _set_hover_index(self, index):
        if index == self._hover_index:
            return
        old = self._hover_index
        self._hover_index = index
        if self._hover_anim is None:
            self._fade_index = index
            self._hover_p = 1.0 if index is not None else 0.0
            self._draw_items()
            return
        if index is not None:
            self._fade_index = index
            self._hover_p = 0.0
            self._animate_hover(1.0)
        else:
            self._fade_index = old
            self._animate_hover(
                0.0, on_done=lambda: self._clear_fade(old))

    def _animate_hover(self, target, on_done=None):
        start = self._hover_p

        def frame(t):
            self._hover_p = start + (target - start) * t
            self._draw_items()

        def done():
            self._hover_p = target
            if on_done is not None:
                on_done()

        self._hover_anim.run(100, frame, on_done=done)

    def _clear_fade(self, old):
        if self._fade_index == old:
            self._fade_index = None
            self._draw_items()

    def _pop_motion(self, event):
        index = (event.y - self.PAD) // self.ITEM_H
        if not (0 <= index < len(self.values)):
            index = None
        self._set_hover_index(index)

    def _pop_click(self, event):
        index = (event.y - self.PAD) // self.ITEM_H
        if 0 <= index < len(self.values):
            value = self.values[index]
            self._close_popup()
            if value != self.variable.get():
                self.variable.set(value)
                if self.command:
                    self.command(value)
        else:
            self._close_popup()

    def _close_popup(self):
        top, self.popup = self.popup, None
        if RoundSelect._active is self:
            RoundSelect._active = None
        if top is None:
            return
        if self.popup_anim is not None:
            self.popup_anim.cancel()
            self.popup_anim = None
        if self._hover_anim is not None:
            self._hover_anim.cancel()
            self._hover_anim = None
        self._hover_index = None
        self._fade_index = None
        self._hover_p = 0.0
        try:
            top.destroy()
        except Exception:
            pass


# --------------------------------------------------------------------------- #
#  Скролл
# --------------------------------------------------------------------------- #

class SlimScrollbar(tk.Canvas):
    """Тонкая скруглённая полоса прокрутки без нативных стрелок."""

    def __init__(self, parent, colors, command=None, width=6):
        super().__init__(parent, width=width, bg=colors["bg"],
                         highlightthickness=0, bd=0)
        self.c = colors
        self.command = command
        self.first = 0.0
        self.last = 1.0
        self._press_y = None
        self._start_first = 0.0
        self.bind("<Configure>", lambda _e: self._draw())
        self.bind("<Button-1>", self._press)
        self.bind("<B1-Motion>", self._drag)
        self.bind("<ButtonRelease-1>", lambda _e: setattr(self, "_press_y", None))

    def set(self, first, last):
        self.first, self.last = float(first), float(last)
        self._draw()

    def _thumb_span(self):
        height = self.winfo_height()
        if height <= 10 or (self.first <= 0.001 and self.last >= 0.999):
            return None
        top = int(self.first * height)
        bottom = int(self.last * height)
        bottom = max(bottom, top + 28)
        if bottom > height:
            top = max(0, height - 28)
            bottom = height
        return top, bottom

    def _draw(self):
        self.delete("all")
        span = self._thumb_span()
        if span is None:
            return
        top, bottom = span
        width = max(4, self.winfo_width())
        photo = rounded_photo(width, bottom - top, width // 2,
                              blend(self.c["border"], self.c["muted"], 0.35))
        if photo is not None:
            self.create_image(0, top, anchor="nw", image=photo)
            self._photo = photo

    def _press(self, event):
        span = self._thumb_span()
        if span is not None and span[0] <= event.y <= span[1]:
            self._press_y = event.y
            self._start_first = self.first
        else:
            self._scroll_to(event.y / max(1, self.winfo_height()))

    def _drag(self, event):
        if self._press_y is None or self.command is None:
            return
        delta = (event.y - self._press_y) / max(1, self.winfo_height())
        self.command("moveto", max(0.0, min(1.0, self._start_first + delta)))

    def _scroll_to(self, fraction):
        if self.command is None:
            return
        span = self.last - self.first
        self.command("moveto", max(0.0, min(1.0, fraction - span / 2)))


class ScrollArea(tk.Frame):
    """Canvas + внутренний фрейм (карточки) + тонкий скроллбар."""

    def __init__(self, parent, colors, gap=6):
        super().__init__(parent, bg=colors["bg"])
        self.c = colors
        self.canvas = tk.Canvas(self, bg=colors["bg"], highlightthickness=0, bd=0)
        self.canvas.pack(side="left", fill="both", expand=True)
        self.inner = tk.Frame(self.canvas, bg=colors["bg"])
        self._window = self.canvas.create_window(0, 0, anchor="nw",
                                                 window=self.inner)
        self.bar = SlimScrollbar(self, colors, command=self.canvas.yview)
        self.bar.pack(side="right", fill="y", padx=(gap, 0))
        self.canvas.configure(yscrollcommand=self.bar.set)
        self.inner.bind("<Configure>", self._inner_configure)
        self.canvas.bind("<Configure>", self._canvas_configure)
        self.canvas.bind_all("<MouseWheel>", self._wheel, add="+")
        self.bind("<Destroy>", self._on_destroy, add="+")

    def _on_destroy(self, event):
        if event.widget is not self:
            return
        try:
            self.canvas.unbind_all("<MouseWheel>")
        except Exception:
            pass

    def _wheel(self, event):
        try:
            if not self.winfo_exists():
                return
            px, py = self.winfo_pointerxy()
            if not self.inside(px, py):
                return
            first, last = self.canvas.yview()
            if first <= 0.0 and last >= 1.0:
                return
            step = -3 if event.delta > 0 else 3
            self.canvas.yview_scroll(step, "units")
        except Exception:
            pass

    def _inner_configure(self, _event=None):
        self.canvas.configure(scrollregion=self.canvas.bbox("all"))

    def _canvas_configure(self, event):
        self.canvas.itemconfigure(self._window, width=event.width)

    def clear(self):
        for child in list(self.inner.winfo_children()):
            child.destroy()
        self.canvas.yview_moveto(0)

    def inside(self, x_root: int, y_root: int) -> bool:
        x, y = self.canvas.winfo_rootx(), self.canvas.winfo_rooty()
        return x <= x_root <= x + self.canvas.winfo_width() and \
            y <= y_root <= y + self.canvas.winfo_height()

