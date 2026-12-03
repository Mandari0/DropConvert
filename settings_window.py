#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Модальное окно настроек в стиле AirMirror."""

from __future__ import annotations

import tkinter as tk

from app_settings import DEFAULTS
from i18n import t
from ui_kit import (
    Animator, PillToggle, RoundButton, RoundSelect, apply_titlebar_theme,
    round_window_corners, rounded_photo, ui_font,
)


class SettingsWindow:
    WIDTH = 520
    PAD = 22
    CARD_W = WIDTH - 2 * PAD
    INNER_W = CARD_W - 24
    CONTENT_W = INNER_W - 32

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
            font=ui_font(8), anchor="w", justify="left",
            wraplength=wrap or self.CONTENT_W,
        )

    def _section(self, parent, text, top=0):
        tk.Label(
            parent, text=text, bg=self.c["bg"], fg=self.c["muted"],
            font=ui_font(8, True), anchor="w",
        ).pack(anchor="w", pady=(top, 5))

    def _card(self, parent):
        holder = tk.Canvas(parent, bg=self.c["bg"], highlightthickness=0, bd=0,
                           width=self.CARD_W, height=10)
        holder.pack(fill="x", pady=(0, 12))
        frame = tk.Frame(holder, bg=self.c["card"], padx=16, pady=6)
        holder.create_window(12, 8, anchor="nw", window=frame,
                             width=self.INNER_W)
        self._cards.append((holder, frame))
        return holder, frame

    def _layout_cards(self):
        for holder, frame in self._cards:
            frame.update_idletasks()
            height = frame.winfo_reqheight() + 16
            holder.configure(height=height)
            holder.delete("bg")
            photo = rounded_photo(self.CARD_W, height, 14, self.c["card"])
            if photo is not None:
                holder.create_image(0, 0, anchor="nw", image=photo, tags="bg")
                holder._bg_photo = photo
                holder.tag_lower("bg")

    def _row(self, parent):
        row = tk.Frame(parent, bg=self.c["card"])
        row.pack(fill="x", pady=5)
        text = tk.Frame(row, bg=self.c["card"])
        text.pack(side="left", fill="x", expand=True)
        return row, text

    def _select_row(self, parent, title, hint, values, variable):
        row, text = self._row(parent)
        self._label(text, title, 10, True).pack(anchor="w")
        self._caption(text, hint, wrap=self.CONTENT_W - 190).pack(anchor="w")
        select = RoundSelect(row, values, variable, self.c,
                             width=150, height=30, bg=self.c["card"])
        select.pack(side="right", padx=(10, 0))
        return select

    def _toggle_row(self, parent, key, title, hint):
        row, text = self._row(parent)
        self._label(text, title, 10, True).pack(anchor="w")
        self._caption(text, hint, wrap=self.CONTENT_W - 70).pack(anchor="w")

        def changed(value, k=key):
            self.state[k] = bool(value)

        toggle = PillToggle(row, self.c, self.state.get(key, False),
                            command=changed)
        toggle.pack(side="right", padx=(10, 0))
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
        self.state = {
            "show_log": bool(cfg.get("show_log", DEFAULTS["show_log"])),
            "open_folder": bool(cfg.get("open_folder",
                                        DEFAULTS["open_folder"])),
        }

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
        win = tk.Toplevel(self.app.root)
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

        outer = tk.Frame(win, bg=c["bg"], padx=self.PAD, pady=16)
        outer.pack(fill="both", expand=True)

        self.body = tk.Frame(outer, bg=c["bg"], width=self.CARD_W)
        self.body.pack(fill="x")
        self._cards = []
        self._init_vars()
        self._build_interface()
        self._build_log()
        self._build_behavior()
        self._layout_cards()

        footer = tk.Frame(outer, bg=c["bg"])
        footer.pack(fill="x", pady=(2, 0))
        RoundButton(footer, t("reset"), self.reset, c, kind="ghost",
                    height=34, radius=10, bg=c["bg"]).pack(side="left")
        RoundButton(footer, t("save"), self.save, c, kind="primary",
                    height=34, radius=10, bg=c["bg"]).pack(side="right")
        RoundButton(footer, t("cancel"), self.close, c, kind="ghost",
                    height=34, radius=10, bg=c["bg"]).pack(
                        side="right", padx=(0, 8))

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

    def _build_interface(self):
        self._section(self.body, t("section_interface"))
        _holder, card = self._card(self.body)
        self.lang_select = self._select_row(
            card, t("language"), t("language_hint"),
            [label for _code, label in self._lang_options], self.var_lang)
        self.theme_select = self._select_row(
            card, t("theme"), t("theme_hint"),
            [label for _code, label in self._theme_options], self.var_theme)

    def _build_log(self):
        self._section(self.body, t("section_log"), top=4)
        _holder, card = self._card(self.body)
        self.log_toggle = self._toggle_row(
            card, "show_log", t("show_log"), t("show_log_hint"))

    def _build_behavior(self):
        self._section(self.body, t("section_behavior"), top=4)
        _holder, card = self._card(self.body)
        self.folder_toggle = self._toggle_row(
            card, "open_folder", t("open_folder"),
            t("open_folder_hint"))

    # -- actions -----------------------------------------------------------
    def reset(self):
        self.var_lang.set(self._label_for(self._lang_options,
                                          DEFAULTS["language"]))
        self.var_theme.set(self._label_for(self._theme_options,
                                           DEFAULTS["theme"]))
        self.state["show_log"] = bool(DEFAULTS["show_log"])
        self.state["open_folder"] = bool(DEFAULTS["open_folder"])
        self.log_toggle.set(DEFAULTS["show_log"])
        self.folder_toggle.set(DEFAULTS["open_folder"])

    def save(self):
        language = self._code_for(self._lang_options, self.var_lang.get(),
                                  DEFAULTS["language"])
        theme = self._code_for(self._theme_options, self.var_theme.get(),
                               DEFAULTS["theme"])
        self.app.apply_settings({
            "language": language,
            "theme": theme,
            "show_log": bool(self.state.get("show_log", False)),
            "open_folder": bool(self.state.get("open_folder", False)),
        })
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
