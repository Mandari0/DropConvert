#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Экранные элементы конвертера: зона Drag&Drop, карточка файла, выбор папки."""

from __future__ import annotations

import subprocess
import tkinter as tk
from dataclasses import dataclass, field
from pathlib import Path

from i18n import format_time, human_size_l, t
from ui_kit import (
    Animator, RoundButton, RoundSelect, blend, ellipsize, ellipsize_path,
    rounded_photo, ui_font,
)


@dataclass
class Job:
    id: int
    src: Path
    size: int
    kind: str
    targets: list[str]
    fmt: str
    dst: Path | None = None
    status: str = "queued"          # queued | running | done | error | cancelled
    progress: float = 0.0
    speed: str = ""
    message: str = ""
    out_size: int | None = None
    trim: tuple[float, float] | None = None
    crop: tuple[int, int, int, int] | None = None
    proc: subprocess.Popen | None = field(default=None, repr=False)


# --------------------------------------------------------------------------- #
#  Пустая зона: «перетащите файлы сюда»
# --------------------------------------------------------------------------- #

class DropZone(tk.Canvas):
    def __init__(self, parent, colors, command):
        super().__init__(parent, bg=colors["bg"], highlightthickness=0, bd=0,
                         cursor="hand2")
        self.c = colors
        self.command = command
        self.hover = False
        self.dragging = False
        self.p = 0.0
        self.anim = Animator(self)
        self.bind("<Configure>", lambda _e: self._draw())
        self.bind("<Button-1>", lambda _e: self.command())
        self.bind("<Enter>", lambda _e: self._set_hover(True))
        self.bind("<Leave>", lambda _e: self._set_hover(False))

    def _set_hover(self, state: bool):
        if state == self.hover:
            return
        self.hover = state
        self._animate(1.0 if state else (1.0 if self.dragging else 0.0))

    def set_dragging(self, state: bool):
        self.dragging = bool(state)
        self._animate(1.0 if self.dragging else (1.0 if self.hover else 0.0))

    def _animate(self, target: float):
        start = self.p
        if abs(start - target) < 0.01:
            self.p = target
            self._draw()
            return

        def frame(t):
            self.p = start + (target - start) * t
            self._draw()

        self.anim.run(130, frame,
                      on_done=lambda: setattr(self, "p", target))

    def _draw(self):
        self.delete("all")
        w = max(self.winfo_width(), 40)
        h = max(self.winfo_height(), 40)
        c = self.c
        p = self.p
        fill = blend(c["card"], c["hover"], 0.5 * p)
        border = blend(c["border"], c["fg"], 0.45 * p)
        photo = rounded_photo(w, h, 18, fill, border, 1)
        if photo is not None:
            self.create_image(0, 0, anchor="nw", image=photo)
            self._photo = photo

        cx = w / 2
        top = h / 2 - 78
        icon_cy = top + 34
        stroke = blend(c["muted"], c["fg"], 0.45 * p)

        # круг с направленной вниз стрелкой
        self.create_oval(cx - 30, icon_cy - 30, cx + 30, icon_cy + 30,
                         outline=stroke, width=2)
        self.create_line(cx, icon_cy - 14, cx, icon_cy + 9,
                         fill=stroke, width=2, capstyle="round")
        self.create_line(cx - 8, icon_cy + 1, cx, icon_cy + 10,
                         fill=stroke, width=2, capstyle="round")
        self.create_line(cx + 8, icon_cy + 1, cx, icon_cy + 10,
                         fill=stroke, width=2, capstyle="round")
        self.create_line(cx - 13, icon_cy + 19, cx + 13, icon_cy + 19,
                         fill=stroke, width=2, capstyle="round")

        title = t("drop_release") if self.dragging else t("drop_title")
        self.create_text(cx, top + 88, text=title, fill=c["fg"],
                         font=ui_font(14, True))
        if not self.dragging:
            self.create_text(cx, top + 112, text=t("drop_hint"),
                             fill=c["muted"], font=ui_font(9))


# --------------------------------------------------------------------------- #
#  Кнопка выбора папки
# --------------------------------------------------------------------------- #

class FolderButton(tk.Canvas):
    WIDTH = 300
    HEIGHT = 36

    def __init__(self, parent, colors, on_choose, on_reset):
        super().__init__(parent, width=self.WIDTH, height=self.HEIGHT,
                         bg=colors["bg"], highlightthickness=0, bd=0,
                         cursor="hand2")
        self.c = colors
        self.on_choose = on_choose
        self.on_reset = on_reset
        self.path: Path | None = None
        self.enabled = True
        self.hover = 0.0
        self.over_reset = False
        self.anim = Animator(self)
        self.bind("<Button-1>", self._click)
        self.bind("<Motion>", self._motion)
        self.bind("<Enter>", lambda _e: self._hover(True))
        self.bind("<Leave>", self._leave)
        self._draw()

    def set_path(self, path: Path | None):
        self.path = Path(path) if path else None
        self._draw()

    def set_enabled(self, enabled: bool):
        self.enabled = bool(enabled)
        self.configure(cursor="hand2" if enabled else "arrow")
        if not enabled:
            self.hover = 0.0
            self.over_reset = False
        self._draw()

    def _hover(self, state: bool):
        if not self.enabled:
            return
        target = 1.0 if state else 0.0
        start = self.hover

        def frame(t):
            self.hover = start + (target - start) * t
            self._draw()

        self.anim.run(110, frame)

    def _leave(self, _event=None):
        self.over_reset = False
        self._hover(False)

    def _motion(self, event):
        over = bool(self.path) and event.x > self.WIDTH - 38
        if over != self.over_reset:
            self.over_reset = over
            self._draw()

    def _click(self, event):
        if not self.enabled:
            return
        if self.path and event.x > self.WIDTH - 38:
            self.on_reset()
        else:
            self.on_choose()

    def _draw(self):
        self.delete("all")
        c = self.c
        w, h = self.WIDTH, self.HEIGHT
        fill = blend(c["card"], c["hover"], self.hover) if self.enabled else c["card"]
        photo = rounded_photo(w, h, 9, fill, c["border"], 1)
        if photo is not None:
            self.create_image(0, 0, anchor="nw", image=photo)
            self._photo = photo
        fg = c["fg"] if self.enabled else c["muted"]
        icon = c["muted"] if self.enabled else blend(c["muted"], c["card"], 0.55)

        # контур папки
        self.create_polygon(
            14, 25, 14, 15, 20, 15, 22, 12, 30, 12, 30, 25,
            outline=icon, fill="", width=1,
        )
        label = str(self.path) if self.path else t("folder_default")
        max_px = w - 40 - (34 if self.path else 12)
        self.create_text(40, h / 2, anchor="w", fill=fg,
                         text=ellipsize_path(label, ui_font(9), max_px),
                         font=ui_font(9))
        if self.path:
            reset_color = c["danger"] if (self.over_reset and self.enabled) else icon
            self.create_text(w - 18, h / 2, text="×", fill=reset_color,
                             font=ui_font(11))


# --------------------------------------------------------------------------- #
#  Карточка одного файла
# --------------------------------------------------------------------------- #

class FileRow(tk.Canvas):
    HEIGHT = 76
    SELECT_W = 112
    EDIT_W = 30
    PAD = 14

    def __init__(self, parent, app, job: Job, colors):
        super().__init__(parent, height=self.HEIGHT, bg=colors["bg"],
                         highlightthickness=0, bd=0)
        self.app = app
        self.job = job
        self.c = colors
        self.w = 0
        self.hover_remove = False
        self.remove_p = 0.0
        self.remove_anim = Animator(self)

        self._target_var = tk.StringVar(value=job.fmt.upper())
        self.select = RoundSelect(
            self, [t.upper() for t in job.targets], self._target_var, colors,
            width=self.SELECT_W, height=32, bg=colors["card"],
            command=self._target_changed,
        )
        self.edit_btn = RoundButton(
            self, "", self._edit_clicked, colors, kind="ghost",
            width=self.EDIT_W, height=28, radius=9,
            bg=colors["card"], icon="pencil",
        )

        self._bg = self.create_image(0, 0, anchor="nw")
        self._badge = self.create_image(self.PAD, 17, anchor="nw")
        self._badge_text = self.create_text(0, 0, text=job.src.suffix.lstrip(".").upper(),
                                            fill=colors["muted"],
                                            font=ui_font(8, True))
        self._name = self.create_text(70, 24, anchor="w",
                                      text=job.src.name, fill=colors["fg"],
                                      font=ui_font(10, True))
        self._meta = self.create_text(70, 45, anchor="w", text="",
                                      fill=colors["muted"], font=ui_font(8))
        self._progress = self.create_line(70, 62, 200, 62, width=3,
                                          capstyle="round",
                                          fill=blend(colors["muted"], colors["fg"], 0.45),
                                          state="hidden")
        self._remove = self.create_text(0, 38, text="×", fill=colors["muted"],
                                        font=ui_font(14))
        self._select_win = self.create_window(0, 22, anchor="nw",
                                              window=self.select)
        self._edit_win = self.create_window(0, 24, anchor="nw",
                                            window=self.edit_btn)

        self.tag_bind("remove", "<Button-1>", self._remove_clicked)
        self.tag_bind("remove", "<Enter>", self._remove_hover_on)
        self.tag_bind("remove", "<Leave>", self._remove_hover_off)
        self.bind("<Configure>", self._on_configure)
        self.bind("<Double-1>", self._double_click)

        self._layout()
        self.refresh()

    # -- геометрия ---------------------------------------------------------
    def _on_configure(self, event):
        if event.width and event.width != self.w:
            self.w = event.width
            self._layout()

    def _layout(self):
        w = self.w or 700
        c = self.c
        self.delete("bg")
        photo = rounded_photo(w, self.HEIGHT, 12, c["card"])
        if photo is not None:
            self.create_image(0, 0, anchor="nw", image=photo, tags="bg")
            self._bg_photo = photo
            self.tag_lower("bg")

        badge_fill = blend(c["card"], c["hover"], 0.85)
        badge = rounded_photo(42, 42, 11, badge_fill)
        if badge is not None:
            self.itemconfigure(self._badge, image=badge)
            self._badge_photo = badge
        self.coords(self._badge, self.PAD, 17)
        self.coords(self._badge_text, self.PAD + 21, 38)

        x_select = w - self.PAD - 26 - 8 - self.SELECT_W
        x_edit = x_select - 8 - self.EDIT_W
        x_remove = w - self.PAD - 13
        self.coords(self._select_win, x_select, 22)
        self.coords(self._edit_win, x_edit, 24)
        self.coords(self._remove, x_remove, 38)
        self.itemconfigure(self._remove, tags=("remove",))

        max_name = x_edit - 70 - 12
        self.itemconfigure(self._name, text=ellipsize(self.job.src.name,
                                                      ui_font(10, True), max_name))
        self.coords(self._progress, 70, 62, max(71, x_edit - 12), 62)
        self._progress_x1 = max(71, x_edit - 12)
        self.tag_raise("remove")

    # -- данные ------------------------------------------------------------
    def _target_changed(self, label: str):
        self.app.change_target(self.job, label.lower())

    def _edit_clicked(self):
        self.app.edit_job(self.job)

    def _remove_clicked(self, _event=None):
        self.app.remove_job(self.job)
        return "break"

    def _remove_hover_on(self, _event=None):
        self.hover_remove = True
        self.configure(cursor="hand2")
        self._animate_remove(1.0)

    def _remove_hover_off(self, _event=None):
        self.hover_remove = False
        self.configure(cursor="")
        self._animate_remove(0.0)

    def _animate_remove(self, target: float):
        start = self.remove_p
        if abs(start - target) < 0.01:
            self.remove_p = target
            self._remove_style()
            return

        def frame(t):
            self.remove_p = start + (target - start) * t
            self._remove_style()

        self.remove_anim.run(130, frame,
                             on_done=lambda: setattr(self, "remove_p", target))

    def _remove_style(self):
        if self.app.running:
            fill = blend(self.c["muted"], self.c["card"], 0.55)
        else:
            fill = blend(self.c["muted"], self.c["danger"], self.remove_p)
        self.itemconfigure(self._remove, fill=fill)

    def _double_click(self, _event=None):
        job = self.job
        if job.status == "done" and job.dst:
            self.app.reveal(Path(job.dst))
        elif job.status == "error":
            self.app.show_error(job)

    def refresh(self):
        job = self.job
        c = self.c
        running = getattr(self.app, "running", False)

        # статус/подпись
        if job.status == "queued":
            meta = t("row_meta", kind=t(f"kind_{job.kind}"),
                     size=human_size_l(job.size))
            color = c["muted"]
        elif job.status == "running":
            pct = int(job.progress * 100)
            meta = (t("row_converting_speed", pct=pct, speed=job.speed)
                    if job.speed else t("row_converting", pct=pct))
            color = c["fg"]
        elif job.status == "done":
            size = human_size_l(job.out_size) if job.out_size else human_size_l(0)
            meta = t("row_done", size=size)
            color = c["muted"]
        elif job.status == "cancelled":
            meta = t("row_cancelled")
            color = c["muted"]
        else:
            meta = t("row_error")
            color = c["danger"]
        if job.trim:
            span = t("row_trim", start=format_time(job.trim[0]),
                     end=format_time(job.trim[1]))
            meta = f"{meta} · {span}"
        elif job.crop:
            meta = f"{meta} · {t('row_crop', w=job.crop[2], h=job.crop[3])}"
        max_meta = (self._progress_x1 if hasattr(self, "_progress_x1") else 400) - 70
        self.itemconfigure(self._meta, text=ellipsize(meta, ui_font(8), max_meta),
                           fill=color)

        # прогресс
        if job.status == "running":
            x1 = getattr(self, "_progress_x1", 400)
            x0 = 70
            end = x0 + max(2, (x1 - x0) * job.progress)
            self.coords(self._progress, x0, 62, end, 62)
            self.itemconfigure(self._progress, state="normal")
        else:
            self.itemconfigure(self._progress, state="hidden")

        # селект и крестик
        label = job.fmt.upper()
        if self._target_var.get() != label:
            self._target_var.set(label)
        self.select.set_enabled(not running)
        self.edit_btn.set_enabled(not running)
        self._remove_style()
        self.itemconfigure(self._name, fill=c["fg"])


# --------------------------------------------------------------------------- #
#  Журнал
# --------------------------------------------------------------------------- #

class LogPanel(tk.Canvas):
    """Компактная карточка с историей действий."""

    HEIGHT = 150
    PAD = 16

    def __init__(self, parent, colors, on_clear):
        super().__init__(parent, height=self.HEIGHT, bg=colors["bg"],
                         highlightthickness=0, bd=0)
        self.c = colors
        self.on_clear = on_clear
        self.w = 0
        self._count = 0

        self._bg = self.create_image(0, 0, anchor="nw")
        self.text = tk.Text(
            self, bg=colors["card"], fg=colors["fg"], bd=0,
            highlightthickness=0, wrap="word", font=ui_font(8),
            padx=0, pady=0, cursor="arrow", spacing1=1, spacing3=1,
            takefocus=0,
        )
        self.text.tag_configure("time", foreground=colors["muted"])
        self.text.tag_configure("info", foreground=colors["fg"])
        self.text.tag_configure("error", foreground=colors["danger"])
        self.text.tag_configure("empty", foreground=colors["muted"])
        self.text.bind("<MouseWheel>", self._wheel)
        self._text_win = self.create_window(
            self.PAD, 34, anchor="nw", window=self.text)

        self._title = self.create_text(
            self.PAD, 17, anchor="w", text=t("log_title"),
            fill=colors["muted"], font=ui_font(8, True))
        self._clear = self.create_text(
            0, 17, anchor="e", text=t("clear_log"), fill=colors["muted"],
            font=ui_font(8), tags=("clear",))
        self.tag_bind("clear", "<Button-1>", self._clear_clicked)
        self.tag_bind("clear", "<Enter>",
                      lambda _e: self.itemconfigure(self._clear, fill=colors["fg"]))
        self.tag_bind("clear", "<Leave>",
                      lambda _e: self.itemconfigure(self._clear, fill=colors["muted"]))
        self.bind("<Configure>", self._on_configure)
        self.render([])

    def _clear_clicked(self, _event=None):
        self.on_clear()
        return "break"

    def _wheel(self, event):
        first, last = self.text.yview()
        if first <= 0.0 and last >= 1.0:
            return "break"
        self.text.yview_scroll(-1 if event.delta > 0 else 1, "units")
        return "break"

    def _on_configure(self, event):
        w = max(event.width, 40)
        if w == self.w:
            return
        self.w = w
        photo = rounded_photo(w, self.HEIGHT, 12, self.c["card"])
        if photo is not None:
            self.itemconfigure(self._bg, image=photo)
            self._bg_photo = photo
            self.tag_lower(self._bg)
        self.coords(self._clear, w - self.PAD, 17)
        self.itemconfigure(self._text_win, width=w - 2 * self.PAD,
                           height=self.HEIGHT - 44)

    def render(self, entries):
        self._count = 0
        self.text.configure(state="normal")
        self.text.delete("1.0", "end")
        if not entries:
            self.text.insert("end", t("log_empty"), "empty")
        else:
            for ts, level, message in entries:
                self.text.insert("end", f"{ts}  ", "time")
                self.text.insert("end", message + "\n",
                                 "error" if level == "error" else "info")
                self._count += 1
        self.text.configure(state="disabled")
        self.text.see("end")

    def append(self, ts, level, message):
        if self._count == 0:
            self.text.configure(state="normal")
            self.text.delete("1.0", "end")
        self.text.configure(state="normal")
        self.text.insert("end", f"{ts}  ", "time")
        self.text.insert("end", message + "\n",
                         "error" if level == "error" else "info")
        self.text.configure(state="disabled")
        self.text.see("end")
        self._count += 1

    def scroll_to_end(self):
        self.text.see("end")

