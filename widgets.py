#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Экранные элементы конвертера в стиле AirMirror.

Зона Drag&Drop, карточка файла, выбор папки и журнал рисуются по тем же
правилам, что и контролы AirMirror: карточки #23262d с тонкой рамкой,
радиус 14, синие акценты #2563eb.
"""

from __future__ import annotations

import subprocess
import tkinter as tk
from dataclasses import dataclass, field
from pathlib import Path

from i18n import format_time, human_size_l, t
from icons import icon_photo
from ui_kit import (
    Animator, SelectPopup, _measure, blend, ellipsize, ellipsize_path,
    round_poly, rounded_photo, ui_font,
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
        self._crisp = False
        self._crisp_job = None
        self.bind("<Configure>", self._on_configure)
        self.bind("<Button-1>", lambda _e: self.command())
        self.bind("<Enter>", lambda _e: self._set_hover(True))
        self.bind("<Leave>", lambda _e: self._set_hover(False))

    # Фон зоны меняется при каждом шаге ресайза: пока окно тянут, рисуем
    # лёгкий полигон, а чёткий Pillow-спрайт делаем после короткой паузы.
    def _on_configure(self, _event=None):
        self._crisp = False
        self._draw()
        self._arm_crisp()

    def _arm_crisp(self, delay=110):
        if self._crisp_job is not None:
            try:
                self.after_cancel(self._crisp_job)
            except Exception:
                pass
        try:
            self._crisp_job = self.after(delay, self._make_crisp)
        except Exception:
            self._crisp_job = None

    def _make_crisp(self):
        self._crisp_job = None
        try:
            if not self.winfo_exists():
                return
        except Exception:
            return
        self._crisp = True
        self._draw()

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
            self._draw(crisp=False)

        def done():
            self.p = target
            self._crisp = True
            self._draw()

        self.anim.run(130, frame, on_done=done)

    def _draw(self, crisp=None):
        if crisp is None:
            crisp = self._crisp
        self.delete("all")
        w = max(self.winfo_width(), 40)
        h = max(self.winfo_height(), 40)
        c = self.c
        p = self.p
        fill = blend(c["card"], c["accent_soft"], 0.45 * p)
        border = blend(c["card_border"], c["accent"], p)
        photo = rounded_photo(w, h, 14, fill, border, 1) if crisp else None
        if photo is not None:
            self.create_image(0, 0, anchor="nw", image=photo)
            self._photo = photo
        else:
            round_poly(self, 0.5, 0.5, w - 0.5, h - 0.5, 14,
                       fill=fill, outline=border, width=1)

        cx = w / 2
        cy = h / 2
        icon_cy = cy - 50
        arrow = blend(c["accent"], c["focus"], p)

        # круглая плашка с синей стрелкой вниз, как акцентные элементы AirMirror
        disc = rounded_photo(66, 66, 33,
                             blend(c["accent_soft"], c["accent"], 0.14 + 0.16 * p))
        if disc is not None:
            self.create_image(cx - 33, icon_cy - 33, anchor="nw", image=disc)
            self._disc_photo = disc
        else:
            self.create_oval(cx - 33, icon_cy - 33, cx + 33, icon_cy + 33,
                             fill=c["accent_soft"], outline="")
        arrow_icon = icon_photo("download", 30, arrow)
        if arrow_icon is not None:
            self.create_image(cx, icon_cy, anchor="center", image=arrow_icon)
            self._arrow_photo = arrow_icon
        else:
            self.create_line(cx, icon_cy - 13, cx, icon_cy + 9,
                             fill=arrow, width=2, capstyle="round")
            self.create_line(cx - 8, icon_cy + 1, cx, icon_cy + 10,
                             fill=arrow, width=2, capstyle="round")
            self.create_line(cx + 8, icon_cy + 1, cx, icon_cy + 10,
                             fill=arrow, width=2, capstyle="round")
            self.create_line(cx - 12, icon_cy + 19, cx + 12, icon_cy + 19,
                             fill=arrow, width=2, capstyle="round")

        title = t("drop_release") if self.dragging else t("drop_title")
        self.create_text(cx, cy + 6, text=title, fill=c["fg"],
                         font=ui_font(14, True))
        self.create_text(cx, cy + 28, text=t("drop_formats"),
                         fill=c["muted"], font=ui_font(9))

        # синяя кнопка как primary в AirMirror
        bw, bh = 180, 38
        bx, by = cx - bw / 2, cy + 46
        button = rounded_photo(bw, bh, 10,
                               blend(c["accent"], c["accent_hover"], p))
        if button is not None:
            self.create_image(bx, by, anchor="nw", image=button)
            self._button_photo = button
        else:
            self.create_rectangle(bx, by, bx + bw, by + bh,
                                  fill=c["accent"], outline="")
        label = t("drop_button")
        font = ui_font(10, True)
        plus = icon_photo("plus", 16, c["on_accent"])
        if plus is not None:
            gap = 7
            x0 = cx - (16 + gap + _measure(label, font)) / 2.0
            self.create_image(x0, by + bh / 2, anchor="w", image=plus)
            self._button_icon = plus
            self.create_text(x0 + 16 + gap, by + bh / 2, anchor="w",
                             text=label, fill=c["on_accent"], font=font)
        else:
            self.create_text(cx, by + bh / 2, text=label,
                             fill=c["on_accent"], font=font)


# --------------------------------------------------------------------------- #
#  Кнопка выбора папки
# --------------------------------------------------------------------------- #

class FolderButton(tk.Canvas):
    WIDTH = 300
    HEIGHT = 40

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
        if self.enabled:
            fill = blend(c["field"], c["field_hover"], self.hover)
            border = blend(c["border_strong"], c["focus"], 0.70 * self.hover)
        else:
            fill, border = c["field"], c["border"]
        photo = rounded_photo(w, h, 10, fill, border, 1)
        if photo is not None:
            self.create_image(0, 0, anchor="nw", image=photo)
            self._photo = photo
        fg = c["fg"] if self.enabled else c["muted"]
        icon = c["muted"] if self.enabled else blend(c["muted"], c["field"], 0.55)
        if self.enabled and self.hover > 0.01:
            icon = blend(c["muted"], c["accent"], 0.55 * self.hover)

        folder_icon = icon_photo("folder", 18, icon)
        if folder_icon is not None:
            self.create_image(22, h / 2, anchor="center", image=folder_icon)
            self._folder_photo = folder_icon
        else:
            self.create_polygon(
                14, 27, 14, 17, 20, 17, 22, 14, 30, 14, 30, 27,
                outline=icon, fill="", width=1,
            )
        label = str(self.path) if self.path else t("folder_default")
        max_px = w - 42 - (34 if self.path else 12)
        self.create_text(42, h / 2, anchor="w", fill=fg,
                         text=ellipsize_path(label, ui_font(9), max_px),
                         font=ui_font(9))
        if self.path:
            reset_color = c["danger"] if (self.over_reset and self.enabled) else icon
            reset_icon = icon_photo("x", 14, reset_color)
            if reset_icon is not None:
                self.create_image(w - 21, h / 2, anchor="center",
                                  image=reset_icon)
                self._reset_photo = reset_icon
            else:
                self.create_text(w - 18, h / 2, text="×", fill=reset_color,
                                 font=ui_font(11))


# --------------------------------------------------------------------------- #
#  Карточка одного файла
# --------------------------------------------------------------------------- #

class FileRow(tk.Canvas):
    HEIGHT = 76
    SELECT_W = 112
    SEL_H = 32
    SEL_Y = 22
    EDIT_W = 30
    EDIT_H = 28
    EDIT_Y = 24
    PAD = 14
    RADIUS = 14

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
        self.sel_anim = Animator(self)
        self.edit_anim = Animator(self)
        self._progress_x1 = 400

        # Поле выбора формата и кнопка-карандаш нарисованы прямо на канве
        # строки: встроенные дочерние окна (create_window) в каждой строке
        # заметно замедляли перетаскивание рамки окна.
        self._sel_label = job.fmt.upper()
        self._sel_enabled = True
        self._sel_hover = 0.0
        self._sel_over = False
        self._edit_enabled = True
        self._edit_hover = 0.0
        self._edit_over = False
        self._suppress_toggle = False
        self._popup = None
        self._sel_x = 0
        self._edit_x = 0
        self._remove_x = 0
        self._cursor = ""
        self._bg_photo = None
        self._sel_photo = None
        self._edit_photo = None

        self._crisp_job = None
        self._badge = self.create_image(self.PAD, 17, anchor="nw")
        self._badge_text = self.create_text(0, 0, text=job.src.suffix.lstrip(".").upper(),
                                            fill=blend(colors["accent"], colors["fg"], 0.30),
                                            font=ui_font(8, True))
        self._name = self.create_text(70, 24, anchor="w",
                                      text=job.src.name, fill=colors["fg"],
                                      font=ui_font(10, True))
        self._meta = self.create_text(70, 46, anchor="w", text="",
                                      fill=colors["muted"], font=ui_font(9))
        self._progress_track = self.create_line(
            70, 64, 300, 64, width=4, capstyle="round",
            fill=blend(colors["card"], colors["border_strong"], 0.55),
            state="hidden",
        )
        self._progress = self.create_line(70, 64, 200, 64, width=4,
                                          capstyle="round",
                                          fill=colors["accent"],
                                          state="hidden")
        self._remove = self.create_image(0, 38)

        # поле формата: подложка, подпись, шеврон
        self._sel_bg = self.create_image(0, self.SEL_Y, anchor="nw",
                                         tags=("selfield",))
        self._sel_text = self.create_text(0, 0, anchor="w",
                                          text=self._sel_label,
                                          fill=colors["fg"], font=ui_font(9),
                                          tags=("selfield",))
        self._sel_chev = self.create_image(0, 0, tags=("selfield",))
        # кнопка-карандаш: подложка и иконка
        self._edit_bg = self.create_image(0, self.EDIT_Y, anchor="nw",
                                          tags=("editbtn",))
        self._edit_icon = self.create_image(0, 0, tags=("editbtn",))

        self.tag_bind("remove", "<Button-1>", self._remove_clicked)
        self.tag_bind("remove", "<Enter>", self._remove_hover_on)
        self.tag_bind("remove", "<Leave>", self._remove_hover_off)
        self.bind("<Configure>", self._on_configure)
        self.bind("<Double-1>", self._double_click)
        self.bind("<Motion>", self._on_motion)
        self.bind("<Leave>", self._on_leave)
        self.bind("<Button-1>", self._on_click)
        self.bind("<Destroy>", self._on_destroy, add="+")

        self._layout()
        self._draw_select()
        self._draw_edit()
        self.refresh()

    # -- геометрия ---------------------------------------------------------
    def _on_configure(self, event):
        if event.width and event.width != self.w:
            self.w = event.width
            self._layout(crisp=False)
            if self._crisp_job is not None:
                try:
                    self.after_cancel(self._crisp_job)
                except Exception:
                    pass
            try:
                self._crisp_job = self.after(110, self._crisp_bg)
            except Exception:
                self._crisp_job = None

    def _crisp_bg(self):
        self._crisp_job = None
        try:
            if self.winfo_exists():
                self._layout(crisp=True)
        except Exception:
            pass

    def _layout(self, crisp=True):
        w = self.w or 700
        c = self.c
        self.delete("bg")
        photo = (rounded_photo(w, self.HEIGHT, self.RADIUS, c["card"],
                               c["card_border"], 1) if crisp else None)
        if photo is not None:
            self.create_image(0, 0, anchor="nw", image=photo, tags="bg")
            self._bg_photo = photo
        else:
            round_poly(self, 0.5, 0.5, w - 0.5, self.HEIGHT - 0.5,
                       self.RADIUS, fill=c["card"], outline=c["card_border"],
                       width=1, tags="bg")
        self.tag_lower("bg")

        badge = rounded_photo(42, 42, 12, c["accent_soft"])
        if badge is not None:
            self.itemconfigure(self._badge, image=badge)
            self._badge_photo = badge
        self.coords(self._badge, self.PAD, 17)
        self.coords(self._badge_text, self.PAD + 21, 38)

        x_select = w - self.PAD - 26 - 8 - self.SELECT_W
        x_edit = x_select - 8 - self.EDIT_W
        x_remove = w - self.PAD - 13
        self._sel_x = x_select
        self._edit_x = x_edit
        self._remove_x = x_remove
        self.coords(self._sel_bg, x_select, self.SEL_Y)
        self.coords(self._sel_text, x_select + 14, self.SEL_Y + self.SEL_H / 2)
        self.coords(self._sel_chev, x_select + self.SELECT_W - 17,
                    self.SEL_Y + self.SEL_H / 2)
        self.coords(self._edit_bg, x_edit, self.EDIT_Y)
        self.coords(self._edit_icon, x_edit + self.EDIT_W / 2,
                    self.EDIT_Y + self.EDIT_H / 2)
        self.coords(self._remove, x_remove, 38)
        self.itemconfigure(self._remove, tags=("remove",))

        if crisp:
            max_name = x_edit - 70 - 12
            self.itemconfigure(self._name, text=ellipsize(self.job.src.name,
                                                          ui_font(10, True), max_name))
        self._progress_x1 = max(71, x_edit - 12)
        self.coords(self._progress_track, 70, 64, self._progress_x1, 64)
        self.tag_raise("remove")

    # -- поле формата (на канве строки) --------------------------------------
    def _draw_select(self):
        c = self.c
        h = self._sel_hover
        if self._sel_enabled:
            fill = blend(c["field"], c["field_hover"], h)
            border = blend(c["border_strong"], c["focus"], 0.70 * h)
        else:
            fill, border = c["field"], c["border"]
        photo = rounded_photo(self.SELECT_W, self.SEL_H, 10, fill, border, 1)
        if photo is not None:
            self.itemconfigure(self._sel_bg, image=photo)
            self._sel_photo = photo
        fg = c["fg"] if self._sel_enabled else c["muted"]
        chev = (blend(c["muted"], c["fg"], 0.45 * h) if self._sel_enabled
                else blend(c["muted"], c["field"], 0.5))
        self.itemconfigure(
            self._sel_text, fill=fg,
            text=ellipsize(self._sel_label, ui_font(9),
                           self.SELECT_W - 14 - 26),
        )
        chev_icon = icon_photo("chevron_down", 14, chev)
        if chev_icon is not None:
            self.itemconfigure(self._sel_chev, image=chev_icon)
            self._sel_chev_photo = chev_icon

    def _animate_sel_hover(self, target):
        start = self._sel_hover
        if abs(start - target) < 0.01:
            self._sel_hover = target
            self._draw_select()
            return

        def frame(t):
            self._sel_hover = start + (target - start) * t
            self._draw_select()

        self.sel_anim.run(110, frame,
                          on_done=lambda: setattr(self, "_sel_hover", target))

    def _in_select(self, x, y):
        return (self._sel_x <= x <= self._sel_x + self.SELECT_W
                and self.SEL_Y <= y <= self.SEL_Y + self.SEL_H)

    def _pointer_on_field(self, x_root, y_root):
        try:
            rx, ry = self.winfo_rootx(), self.winfo_rooty()
        except Exception:
            return False
        x = rx + self._sel_x
        y = ry + self.SEL_Y
        return (x <= x_root <= x + self.SELECT_W
                and y <= y_root <= y + self.SEL_H)

    def _toggle_select(self):
        if not self._sel_enabled:
            return
        if self._popup is not None:
            self._close_select_popup()
            return
        if self._suppress_toggle:
            self._suppress_toggle = False
            return
        self._open_select_popup()

    def _open_select_popup(self):
        try:
            rx, ry = self.winfo_rootx(), self.winfo_rooty()
        except Exception:
            return
        popup = SelectPopup(
            self, [v.upper() for v in self.job.targets], self._sel_label,
            self.c, self.SELECT_W, rx + self._sel_x,
            ry + self.SEL_Y + self.SEL_H + 4, self._picked_target,
            anchor_hit=self._pointer_on_field, suppress_owner=self,
            y_field=ry + self.SEL_Y, on_close=self._popup_closed,
        )
        self._popup = popup if popup.top is not None else None

    def _popup_closed(self):
        self._popup = None

    def _close_select_popup(self):
        popup, self._popup = self._popup, None
        if popup is not None:
            popup.close()

    def _picked_target(self, label: str):
        if label != self._sel_label:
            self._sel_label = label
            self._draw_select()
            self.app.change_target(self.job, label.lower())

    # -- кнопка-карандаш (на канве строки) -----------------------------------
    def _draw_edit(self):
        c = self.c
        h = self._edit_hover
        if self._edit_enabled:
            fill = blend(c["card"], c["hover"], h)
            fg = c["fg"]
            outline = blend(c["border_strong"], c["muted"], 0.35 * h)
        else:
            fill = c["card"]
            fg = c["muted"]
            outline = c["border"]
        photo = rounded_photo(self.EDIT_W, self.EDIT_H, 8, fill, outline, 1)
        if photo is not None:
            self.itemconfigure(self._edit_bg, image=photo)
            self._edit_photo = photo
        sprite = icon_photo("pencil", 16, fg)
        if sprite is not None:
            self.itemconfigure(self._edit_icon, image=sprite)
            self._edit_icon_photo = sprite

    def _animate_edit_hover(self, target):
        start = self._edit_hover
        if abs(start - target) < 0.01:
            self._edit_hover = target
            self._draw_edit()
            return

        def frame(t):
            self._edit_hover = start + (target - start) * t
            self._draw_edit()

        self.edit_anim.run(110, frame,
                           on_done=lambda: setattr(self, "_edit_hover", target))

    def _in_edit(self, x, y):
        return (self._edit_x <= x <= self._edit_x + self.EDIT_W
                and self.EDIT_Y <= y <= self.EDIT_Y + self.EDIT_H)

    def _in_remove(self, x, y):
        return abs(x - self._remove_x) <= 12 and 22 <= y <= 54

    def _on_motion(self, event):
        over_sel = self._in_select(event.x, event.y)
        over_edit = self._in_edit(event.x, event.y)
        over_remove = self._in_remove(event.x, event.y)
        if over_sel != self._sel_over:
            self._sel_over = over_sel
            if over_sel and not self._sel_enabled:
                pass
            else:
                self._animate_sel_hover(1.0 if over_sel else 0.0)
        if over_edit != self._edit_over:
            self._edit_over = over_edit
            if not (over_edit and not self._edit_enabled):
                self._animate_edit_hover(1.0 if over_edit else 0.0)
        hand = ((over_sel and self._sel_enabled)
                or (over_edit and self._edit_enabled)
                or over_remove)
        cursor = "hand2" if hand else ""
        if cursor != self._cursor:
            self._cursor = cursor
            try:
                self.configure(cursor=cursor)
            except Exception:
                pass

    def _on_leave(self, _event=None):
        if self._sel_over:
            self._sel_over = False
            self._animate_sel_hover(0.0)
        if self._edit_over:
            self._edit_over = False
            self._animate_edit_hover(0.0)
        if self._cursor:
            self._cursor = ""
            try:
                self.configure(cursor="")
            except Exception:
                pass

    def _on_click(self, event):
        if self._in_select(event.x, event.y):
            self._toggle_select()
            return "break"
        if self._in_edit(event.x, event.y):
            self._edit_clicked()
            return "break"

    def _on_destroy(self, event):
        if event.widget is not self:
            return
        try:
            self._close_select_popup()
        except Exception:
            pass

    # -- данные ------------------------------------------------------------
    def _target_changed(self, label: str):
        self.app.change_target(self.job, label.lower())

    def _edit_clicked(self):
        if not self._edit_enabled:
            return
        self.app.edit_job(self.job)

    def _remove_clicked(self, _event=None):
        self.app.remove_job(self.job)
        return "break"

    def _remove_hover_on(self, _event=None):
        self.hover_remove = True
        self.configure(cursor="hand2")
        self._cursor = "hand2"
        self._animate_remove(1.0)

    def _remove_hover_off(self, _event=None):
        self.hover_remove = False
        self.configure(cursor="")
        self._cursor = ""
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
        sprite = icon_photo("x", 15, fill)
        if sprite is not None:
            self.itemconfigure(self._remove, image=sprite)
            self._remove_photo = sprite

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
            color = c["accent"]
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
        if job.crop:
            meta = f"{meta} · {t('row_crop', w=job.crop[2], h=job.crop[3])}"
        max_meta = self._progress_x1 - 70
        self.itemconfigure(self._meta, text=ellipsize(meta, ui_font(9), max_meta),
                           fill=color)

        # прогресс: синяя полоса на приглушённой дорожке
        if job.status == "running":
            x1 = self._progress_x1
            x0 = 70
            end = x0 + max(2, (x1 - x0) * job.progress)
            self.coords(self._progress, x0, 64, end, 64)
            self.coords(self._progress_track, x0, 64, x1, 64)
            self.itemconfigure(self._progress, state="normal")
            self.itemconfigure(self._progress_track, state="normal")
        else:
            self.itemconfigure(self._progress, state="hidden")
            self.itemconfigure(self._progress_track, state="hidden")
            self.coords(self._progress, 70, 64, 72, 64)

        # поле формата, карандаш и крестик
        label = job.fmt.upper()
        enabled = not running
        redraw_sel = False
        if self._sel_label != label:
            self._sel_label = label
            redraw_sel = True
        if self._sel_enabled != enabled:
            self._sel_enabled = enabled
            redraw_sel = True
            if not enabled:
                self._sel_hover = 0.0
                self._sel_over = False
                self._close_select_popup()
        if redraw_sel:
            self._draw_select()
        if self._edit_enabled != enabled:
            self._edit_enabled = enabled
            if not enabled:
                self._edit_hover = 0.0
                self._edit_over = False
            self._draw_edit()
        self._remove_style()
        self.itemconfigure(self._name, fill=c["fg"])


# --------------------------------------------------------------------------- #
#  Журнал
# --------------------------------------------------------------------------- #

class LogPanel(tk.Canvas):
    """Компактная карточка с историей действий."""

    HEIGHT = 150
    PAD = 16
    RADIUS = 14

    def __init__(self, parent, colors, on_clear):
        super().__init__(parent, height=self.HEIGHT, bg=colors["bg"],
                         highlightthickness=0, bd=0)
        self.c = colors
        self.on_clear = on_clear
        self.w = 0
        self._text_w = 0
        self._count = 0

        self._crisp_job = None
        self.text = tk.Text(
            self, bg=colors["card"], fg=colors["fg"], bd=0,
            highlightthickness=0, wrap="word", font=ui_font(9),
            padx=0, pady=0, cursor="arrow", spacing1=1, spacing3=1,
            takefocus=0,
        )
        self.text.tag_configure("time", foreground=colors["muted"])
        self.text.tag_configure("info", foreground=colors["fg"])
        self.text.tag_configure("error", foreground=colors["danger"])
        self.text.tag_configure("empty", foreground=colors["muted"])
        self.text.bind("<MouseWheel>", self._wheel)
        self._text_win = self.create_window(
            self.PAD, 36, anchor="nw", window=self.text)

        self._title = self.create_text(
            self.PAD, 18, anchor="w", text=t("log_title").upper(),
            fill=colors.get("section", colors["muted"]), font=ui_font(8, True))
        self._clear = self.create_text(
            0, 18, anchor="e", text=t("clear_log"), fill=colors["accent"],
            font=ui_font(9), tags=("clear",))
        self._clear_text_w = _measure(t("clear_log"), ui_font(9))
        self._clear_icon = self.create_image(0, 18, anchor="e",
                                             tags=("clear",))
        self.tag_bind("clear", "<Button-1>", self._clear_clicked)
        self.tag_bind("clear", "<Enter>", lambda _e: self._clear_style(True))
        self.tag_bind("clear", "<Leave>", lambda _e: self._clear_style(False))
        self._clear_style(False)
        self.bind("<Configure>", self._on_configure)
        self.render([])

    def _clear_style(self, hover: bool):
        color = (blend(self.c["accent"], self.c["fg"], 0.35) if hover
                 else self.c["accent"])
        self.itemconfigure(self._clear, fill=color)
        sprite = icon_photo("trash", 13, color)
        if sprite is not None:
            self.itemconfigure(self._clear_icon, image=sprite)
            self._clear_photo = sprite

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
        self._apply_bg(crisp=False)
        self.coords(self._clear, w - self.PAD, 18)
        self.coords(self._clear_icon, w - self.PAD - self._clear_text_w - 6, 18)
        # Ширину текстового поля меняем только на первом показе и после
        # остановки ресайза: переверстка текста на каждом шаге тормозит.
        if self._text_w == 0:
            self._sync_text_size()
        if self._crisp_job is not None:
            try:
                self.after_cancel(self._crisp_job)
            except Exception:
                pass
        try:
            self._crisp_job = self.after(110, self._crisp_bg)
        except Exception:
            self._crisp_job = None

    def _crisp_bg(self):
        self._crisp_job = None
        try:
            if not self.winfo_exists():
                return
        except Exception:
            return
        self._apply_bg(crisp=True)
        try:
            self._sync_text_size()
        except Exception:
            pass

    def _sync_text_size(self):
        if self.w <= 0:
            return
        self._text_w = self.w
        self.itemconfigure(self._text_win, width=max(20, self.w - 2 * self.PAD),
                           height=self.HEIGHT - 48)

    def _apply_bg(self, crisp=True):
        if self.w <= 0:
            return
        c = self.c
        self.delete("bgshape")
        photo = (rounded_photo(self.w, self.HEIGHT, self.RADIUS, c["card"],
                               c["card_border"], 1) if crisp else None)
        if photo is not None:
            self.create_image(0, 0, anchor="nw", image=photo, tags="bgshape")
            self._bg_photo = photo
        else:
            round_poly(self, 0.5, 0.5, self.w - 0.5, self.HEIGHT - 0.5,
                       self.RADIUS, fill=c["card"], outline=c["card_border"],
                       width=1, tags="bgshape")
        self.tag_lower("bgshape")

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

