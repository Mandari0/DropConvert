#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Модальное окно настроек в стиле AirMirror.

Крупный заголовок с иконкой, две группы («Оформление» и «Работа»), карточки
с рамкой и радиусом 14, ряды с тонкими разделителями, пилюльные
переключатели, выпадающие списки и кнопки «Сбросить» / «Отмена» / «Сохранить».
"""

from __future__ import annotations

import ctypes
import tkinter as tk

from app_settings import DEFAULTS
from i18n import t
from icons import icon_photo
from ui_kit import (
    Animator, PillToggle, RoundButton, RoundSelect, SectionLabel,
    apply_titlebar_theme, round_window_corners, rounded_photo, ui_font,
)


def _work_area_height(win) -> int:
    """Высота рабочей области экрана без панели задач."""
    try:
        class _Rect(ctypes.Structure):
            _fields_ = [("left", ctypes.c_long), ("top", ctypes.c_long),
                        ("right", ctypes.c_long), ("bottom", ctypes.c_long)]

        rect = _Rect()
        if ctypes.windll.user32.SystemParametersInfoW(
                0x0030, 0, ctypes.byref(rect), 0):
            return max(200, rect.bottom - rect.top)
    except Exception:
        pass
    try:
        return win.winfo_screenheight()
    except Exception:
        return 1080


class SettingsWindow:
    WIDTH = 560
    PAD = 24
    CARD_W = WIDTH - 2 * PAD
    CARD_PAD_X = 24
    CARD_PAD_Y = 10
    CARD_RADIUS = 14
    CONTENT_W = CARD_W - 2 * CARD_PAD_X

    # порядок переключателей во второй карточке
    TOGGLES = (
        ("show_log", "show_log", "show_log_hint"),
        ("open_folder", "open_folder", "open_folder_hint"),
        ("sound_done", "sound_done", "sound_done_hint"),
        ("quit_when_done", "quit_when_done", "quit_when_done_hint"),
        ("recycle_source", "recycle_source", "recycle_source_hint"),
        ("confirm_close", "confirm_close", "confirm_close_hint"),
    )

    def __init__(self, app):
        self.app = app
        self.c = app.c
        self.win = None
        self.body = None
        self._cards = []
        self._anim = None
        self._lang_options = []
        self._theme_options = []
        self.state = {}
        self.toggles = {}
        self._compact = False

    # -- helpers -----------------------------------------------------------
    def _label(self, parent, text, size=10, bold=False, color=None, bg=None,
               wrap=0):
        return tk.Label(
            parent, text=text, bg=bg or self.c["card"],
            fg=color or self.c["fg"],
            font=ui_font(size, bold), anchor="w", justify="left",
            wraplength=wrap,
        )

    def _caption(self, parent, text, wrap=None):
        return tk.Label(
            parent, text=text, bg=self.c["card"], fg=self.c["muted"],
            font=ui_font(9), anchor="w", justify="left",
            wraplength=wrap or self.CONTENT_W,
        )

    def _section(self, parent, text, top=0):
        row = SectionLabel(parent, self.c, text)
        row.pack(anchor="w", pady=(top, 6 if self._compact else 8))
        return row

    def _card(self, parent):
        holder = tk.Canvas(parent, bg=self.c["bg"], highlightthickness=0, bd=0,
                           width=self.CARD_W, height=10)
        holder.pack(fill="x")
        frame = tk.Frame(holder, bg=self.c["card"])
        holder.create_window(self.CARD_PAD_X, self.CARD_PAD_Y, anchor="nw",
                             window=frame, width=self.CONTENT_W)
        self._cards.append((holder, frame))
        return holder, frame

    def _layout_cards(self):
        for holder, frame in self._cards:
            frame.update_idletasks()
            height = frame.winfo_reqheight() + self.CARD_PAD_Y * 2
            holder.configure(height=height)
            holder.delete("bg")
            photo = rounded_photo(
                self.CARD_W, height, self.CARD_RADIUS, self.c["card"],
                self.c["card_border"], 1,
            )
            if photo is not None:
                holder.create_image(0, 0, anchor="nw", image=photo, tags="bg")
                holder._bg_photo = photo
                holder.tag_lower("bg")

    def _row(self, parent, top=None, bottom=None):
        pad = 5 if self._compact else 7
        row = tk.Frame(parent, bg=self.c["card"])
        row.pack(fill="x", pady=(pad if top is None else top,
                                 pad if bottom is None else bottom))
        text = tk.Frame(row, bg=self.c["card"])
        text.pack(side="left", fill="x", expand=True)
        return row, text

    def _divider(self, parent):
        line = tk.Frame(parent, bg=self.c["divider"], height=1)
        line.pack(fill="x")
        return line

    def _select_row(self, parent, title, hint, values, variable, first=True):
        if not first:
            self._divider(parent)
        row, text = self._row(parent)
        self._label(text, title, 10, True).pack(anchor="w")
        self._caption(text, hint, wrap=self.CONTENT_W - 226).pack(
            anchor="w", pady=(1, 0))
        select = RoundSelect(row, values, variable, self.c,
                             width=200, height=34, bg=self.c["card"])
        select.pack(side="right", padx=(12, 0))
        return select

    def _toggle_row(self, parent, key, title, hint, first=False):
        if not first:
            self._divider(parent)
        row, text = self._row(parent)
        self._label(text, title, 10, True).pack(anchor="w")
        self._caption(text, hint, wrap=self.CONTENT_W - 76).pack(
            anchor="w", pady=(1, 0))

        def changed(value, k=key):
            self.state[k] = bool(value)

        toggle = PillToggle(row, self.c, self.state.get(key, False),
                            command=changed)
        toggle.pack(side="right", padx=(12, 0))
        self.toggles[key] = toggle
        return toggle

    # -- window ------------------------------------------------------------
    def _init_vars(self):
        cfg = self.app.settings
        self._lang_options = [
            ("system", t("lang_system")),
            ("ru", t("lang_ru")),
            ("en", t("lang_en")),
        ]
        self._theme_options = [
            ("system", t("theme_system")),
            ("light", t("theme_light")),
            ("dark", t("theme_dark")),
        ]
        lang = str(cfg.get("language", DEFAULTS["language"]))
        theme = str(cfg.get("theme", DEFAULTS["theme"]))
        self.var_lang = tk.StringVar(
            value=self._label_for(self._lang_options, lang))
        self.var_theme = tk.StringVar(
            value=self._label_for(self._theme_options, theme))
        self.state = {}
        for key, _title, _hint in self.TOGGLES:
            self.state[key] = bool(cfg.get(key, DEFAULTS[key]))
        self.toggles = {}

    @staticmethod
    def _label_for(options, code):
        for value, label in options:
            if value == code:
                return label
        return options[0][1]

    @staticmethod
    def _code_for(options, label, default):
        for value, text in options:
            if text == label:
                return value
        return default

    def open(self):
        if self.win is not None:
            try:
                if self.win.winfo_exists():
                    self.win.deiconify()
                    self.win.lift()
                    self.win.focus_force()
                    return
            except Exception:
                pass
            self.win = None

        c = self.c
        self._init_vars()
        win = tk.Toplevel(self.app.root)
        self._compact = _work_area_height(self.app.root) < 880
        self.win = win
        win.withdraw()
        win.title(t("settings_title"))
        win.configure(bg=c["bg"])
        win.resizable(False, False)
        win.transient(self.app.root)
        win.protocol("WM_DELETE_WINDOW", self.close)
        if self.app.icon_path.exists():
            try:
                win.iconbitmap(str(self.app.icon_path))
            except Exception:
                pass

        outer = tk.Frame(win, bg=c["bg"], padx=self.PAD,
                         pady=14 if self._compact else 18)
        outer.pack(fill="both", expand=True)

        # -- шапка: иконка, заголовок и подзаголовок ------------------------
        head = tk.Frame(outer, bg=c["bg"])
        head.pack(fill="x", pady=(0, 10 if self._compact else 14))
        bsize = 40 if self._compact else 44
        badge = tk.Canvas(head, width=bsize, height=bsize, bg=c["bg"],
                          highlightthickness=0, bd=0)
        badge.pack(side="left", padx=(0, 12))
        bphoto = rounded_photo(bsize, bsize, 12, c["accent_soft"])
        if bphoto is not None:
            badge.create_image(0, 0, anchor="nw", image=bphoto)
            badge._bg_photo = bphoto
        gear = icon_photo("gear", 22, c["accent"])
        if gear is not None:
            badge.create_image(bsize / 2, bsize / 2, anchor="center",
                               image=gear)
            badge._icon_photo = gear
        titles = tk.Frame(head, bg=c["bg"])
        titles.pack(side="left", fill="x", expand=True)
        self._label(titles, t("settings_heading"), 14, True,
                    bg=c["bg"]).pack(anchor="w")
        self._label(titles, t("settings_subtitle"), 9, color=c["muted"],
                    bg=c["bg"]).pack(anchor="w", pady=(3, 0))

        # -- карточки -------------------------------------------------------
        self.body = tk.Frame(outer, bg=c["bg"], width=self.CARD_W)
        self.body.pack(fill="x")
        self._cards = []
        self._build_appearance()
        self._build_behavior()
        self._layout_cards()

        # -- кнопки ---------------------------------------------------------
        footer = tk.Frame(outer, bg=c["bg"])
        footer.pack(fill="x", pady=(10 if self._compact else 14, 0))
        RoundButton(footer, t("reset"), self.reset, c, kind="ghost",
                    height=38, radius=10, bg=c["bg"], icon="rotate",
                    icon_size=15).pack(side="left")
        RoundButton(footer, t("save"), self.save, c, kind="primary",
                    height=38, radius=10, bg=c["bg"], icon="check",
                    icon_size=16).pack(side="right")
        RoundButton(footer, t("cancel"), self.close, c, kind="ghost",
                    height=38, radius=10, bg=c["bg"], icon="x",
                    icon_size=15).pack(side="right", padx=(0, 10))

        win.bind("<Escape>", lambda _e: self.close())
        win.bind("<Return>", lambda _e: self.save())

        win.update_idletasks()
        height = outer.winfo_reqheight()
        root = self.app.root
        rw, rh = root.winfo_width(), root.winfo_height()
        rx, ry = root.winfo_rootx(), root.winfo_rooty()
        x = rx + (rw - self.WIDTH) // 2
        y = ry + (rh - height) // 2
        sw, sh = win.winfo_screenwidth(), win.winfo_screenheight()
        x = max(8, min(x, sw - self.WIDTH - 8))
        y = max(8, min(y, sh - height - 8))
        win.geometry(f"{self.WIDTH}x{height}+{x}+{y}")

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

        self._anim = Animator(win)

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

        self._anim.run(150, frame, on_done=done)

    def _build_appearance(self):
        self._section(self.body, t("section_appearance"))
        _holder, card = self._card(self.body)
        self.theme_select = self._select_row(
            card, t("theme"), t("theme_hint"),
            [label for _code, label in self._theme_options], self.var_theme)
        self.lang_select = self._select_row(
            card, t("language"), t("language_hint"),
            [label for _code, label in self._lang_options], self.var_lang,
            first=False)

    def _build_behavior(self):
        self._section(self.body, t("section_behavior"),
                      top=4 if self._compact else 8)
        _holder, card = self._card(self.body)
        for index, (key, title_key, hint_key) in enumerate(self.TOGGLES):
            self._toggle_row(card, key, t(title_key), t(hint_key),
                             first=index == 0)
        self.log_toggle = self.toggles["show_log"]
        self.folder_toggle = self.toggles["open_folder"]

    # -- actions -----------------------------------------------------------
    def reset(self):
        self.var_lang.set(self._label_for(self._lang_options,
                                          DEFAULTS["language"]))
        self.var_theme.set(self._label_for(self._theme_options,
                                           DEFAULTS["theme"]))
        for key, _title, _hint in self.TOGGLES:
            value = bool(DEFAULTS[key])
            self.state[key] = value
            toggle = self.toggles.get(key)
            if toggle is not None:
                toggle.set(value)

    def save(self):
        language = self._code_for(self._lang_options, self.var_lang.get(),
                                  DEFAULTS["language"])
        theme = self._code_for(self._theme_options, self.var_theme.get(),
                               DEFAULTS["theme"])
        payload = {"language": language, "theme": theme}
        for key, _title, _hint in self.TOGGLES:
            payload[key] = bool(self.state.get(key, DEFAULTS[key]))
        self.app.apply_settings(payload)
        self.close()

    def close(self):
        win, self.win = self.win, None
        if self._anim is not None:
            self._anim.cancel()
            self._anim = None
        if win is None:
            return
        try:
            win.grab_release()
        except Exception:
            pass
        try:
            win.destroy()
        except Exception:
            pass

