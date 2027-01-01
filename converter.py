#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""DropConvert — быстрый конвертер видео, аудио и изображений.

Запуск:  start.bat   (или python converter.py)
Проверка:  python converter.py --check
CLI:  python converter.py -f mp3 "video.mp4"
"""

from __future__ import annotations

import argparse
import ctypes
import os
import queue
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import tkinter as tk
from tkinter import filedialog, messagebox

try:
    import winsound
except Exception:  # pragma: no cover - не Windows
    winsound = None

# Локальные зависимости (Pillow, ffmpeg, drag & drop) — до их импорта.
if getattr(sys, "frozen", False):
    _BASE_DIR = Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent))
else:
    _BASE_DIR = Path(__file__).resolve().parent
_VENDOR_DIR = _BASE_DIR / "vendor"
if _VENDOR_DIR.is_dir() and str(_VENDOR_DIR) not in sys.path:
    sys.path.insert(0, str(_VENDOR_DIR))

from app_settings import load_settings, save_settings
from ffmpeg_core import (  # noqa: E402
    FFMPEG, KIND, QUALITY_KEYS, SUPPORTED_INPUT, convert_file, default_target,
    ffmpeg_version, human_size, resolve_output, source_kind,
    targets_for_source,
)
from i18n import (  # noqa: E402
    files_count, get_language, human_size_l, localize_error, resolve_language,
    set_language, t,
)
from editor_window import EditorWindow  # noqa: E402
from settings_window import SettingsWindow  # noqa: E402
from ui_kit import (  # noqa: E402
    HAS_PIL, Animator, RoundButton, ScrollArea, apply_titlebar_theme,
    palette, resolve_dark, round_window_corners, ui_font,
)
from widgets import DropZone, FileRow, FolderButton, Job, LogPanel  # noqa: E402

try:
    from tkinterdnd2 import DND_FILES, TkinterDnD
    HAS_DND = True
except Exception:
    DND_FILES = None
    TkinterDnD = None
    HAS_DND = False


class ConverterApp:
    MIN_WIDTH = 780
    MIN_HEIGHT = 560

    def __init__(self, root: tk.Tk):
        self.root = root
        self.settings = load_settings()
        set_language(resolve_language(self.settings.get("language", "system")))
        self.lang = get_language()
        self.dark = resolve_dark(self.settings.get("theme", "system"))
        self.c = palette(self.dark)
        self.jobs: list[Job] = []
        self.rows: dict[int, FileRow] = {}
        self.next_id = 1
        self.events: queue.Queue = queue.Queue()
        self.running = False
        self.cancel_event = threading.Event()
        self.outdir: Path | None = None
        self.started_at = 0.0
        self.batch_total = 0
        self.batch_ids: set[int] = set()
        self.log_entries: list[tuple[str, str, str, dict]] = []
        self.settings_window: SettingsWindow | None = None
        self.editor_window: EditorWindow | None = None
        self.icon_path = _BASE_DIR / "converter.ico"
        self._closing = False

        self.main = tk.Frame(root, bg=self.c["bg"])
        self.main.pack(fill="both", expand=True)

        self._setup_window()
        self._build_ui()
        self._setup_dnd()
        self._apply_chrome()
        self._fade_in()

        self.root.protocol("WM_DELETE_WINDOW", self.on_close)
        self.poll_job = self.root.after(100, self._poll)

    # ------------------------------------------------------------------ окно
    def _setup_window(self):
        c = self.c
        self.root.title(t("app_title"))
        self.root.configure(bg=c["bg"])
        # Окно всегда открывается в самом компактном размере: дальше его
        # можно растянуть под себя обычными средствами Windows.
        width, height = self.MIN_WIDTH, self.MIN_HEIGHT
        screen_w = self.root.winfo_screenwidth()
        screen_h = self.root.winfo_screenheight()
        x = max(0, (screen_w - width) // 2)
        y = max(0, (screen_h - height) // 2 - 24)
        self.root.geometry(f"{width}x{height}+{x}+{y}")
        self.root.minsize(self.MIN_WIDTH, self.MIN_HEIGHT)
        for seq in ("<Control-o>", "<Control-Cyrillic_o>"):
            self.root.bind(seq, lambda _e: self.add_files())
        self.root.bind("<Control-Return>", lambda _e: self.toggle_conversion())
        for seq in ("<Control-comma>", "<Control-Cyrillic_be>"):
            self.root.bind(seq, lambda _e: self.open_settings())

    def _build_ui(self):
        c = self.c
        outer = tk.Frame(self.main, bg=c["bg"], padx=24, pady=18)
        outer.pack(fill="both", expand=True)
        outer.grid_columnconfigure(0, weight=1)
        outer.grid_rowconfigure(1, weight=1)

        # -- шапка: заголовок как в AirMirror и кнопки справа --------------
        header = tk.Frame(outer, bg=c["bg"])
        header.grid(row=0, column=0, sticky="ew", pady=(0, 16))
        header.grid_columnconfigure(0, weight=1)

        titles = tk.Frame(header, bg=c["bg"])
        titles.grid(row=0, column=0, sticky="w")
        tk.Label(titles, text=t("app_title"), bg=c["bg"], fg=c["fg"],
                 font=ui_font(14, True), anchor="w").pack(anchor="w")
        self.subtitle_var = tk.StringVar(value=t("app_subtitle"))
        tk.Label(titles, textvariable=self.subtitle_var, bg=c["bg"],
                 fg=c["muted"], font=ui_font(9), anchor="w").pack(
            anchor="w", pady=(2, 0))

        self.settings_btn = RoundButton(
            header, t("settings"), self.open_settings, c, kind="ghost",
            height=32, font=ui_font(9), bg=c["bg"], icon="gear",
            icon_size=15)
        self.settings_btn.grid(row=0, column=2, sticky="e", pady=(6, 0))

        self.actions = tk.Frame(header, bg=c["bg"])
        self.actions.grid(row=0, column=3, sticky="e", padx=(8, 0), pady=(6, 0))
        self.add_btn = RoundButton(self.actions, t("add"), self.add_files, c,
                                   kind="primary", height=32,
                                   font=ui_font(9, True), icon="plus",
                                   icon_size=15)
        self.add_btn.pack(side="right")
        self.clear_btn = RoundButton(self.actions, t("clear"), self.clear_all, c,
                                     kind="ghost", height=32,
                                     font=ui_font(9), bg=c["bg"],
                                     icon="trash", icon_size=15)
        self.clear_btn.pack(side="right", padx=(0, 8))
        self.actions.grid_remove()

        # -- содержимое: пустая зона / список ------------------------------
        content = tk.Frame(outer, bg=c["bg"])
        content.grid(row=1, column=0, sticky="nsew")
        content.grid_rowconfigure(0, weight=1)
        content.grid_columnconfigure(0, weight=1)

        self.dropzone = DropZone(content, c, self.add_files)
        self.dropzone.grid(row=0, column=0, sticky="nsew")

        self.scroll = ScrollArea(content, c)
        self.scroll.grid(row=0, column=0, sticky="nsew")
        self.scroll.grid_remove()

        # -- журнал --------------------------------------------------------
        self.log_panel = LogPanel(outer, c, self.clear_log)
        self.log_panel.grid(row=2, column=0, sticky="ew", pady=(10, 0))
        self.log_panel.grid_remove()

        # -- нижняя панель -------------------------------------------------
        self.bottom = tk.Frame(outer, bg=c["bg"])
        self.bottom.grid(row=3, column=0, sticky="ew", pady=(12, 0))
        self.bottom.grid_columnconfigure(1, weight=1)

        self.folder_btn = FolderButton(self.bottom, c, self.choose_dir,
                                       self.reset_dir)
        self.folder_btn.grid(row=0, column=0, sticky="w")

        self.status_var = tk.StringVar(value="")
        self.status_lbl = tk.Label(self.bottom, textvariable=self.status_var,
                                   bg=c["bg"], fg=c["muted"],
                                   font=ui_font(9), anchor="w")
        self.status_lbl.grid(row=0, column=1, sticky="w", padx=(16, 10))

        self.convert_btn = RoundButton(
            self.bottom, t("convert"), self.toggle_conversion, c,
            kind="primary", width=190, height=40, font=ui_font(10, True),
            icon="bolt", icon_size=18)
        self.convert_btn.grid(row=0, column=2, sticky="e")

        self.bottom.grid_remove()

    def _apply_chrome(self):
        self.root.title(t("app_title"))
        self.root.configure(bg=self.c["bg"])
        apply_titlebar_theme(self.root, self.dark)
        round_window_corners(self.root)
        if self.icon_path.exists():
            try:
                self.root.iconbitmap(str(self.icon_path))
            except Exception:
                pass

    def _fade_in(self):
        try:
            self.root.attributes("-alpha", 0.0)
            anim = Animator(self.root)

            def frame(progress):
                self.root.attributes("-alpha", progress)

            def done():
                try:
                    self.root.attributes("-alpha", 1.0)
                except Exception:
                    pass

            anim.run(160, frame, on_done=done)
        except Exception:
            pass

    def _setup_dnd(self):
        if not HAS_DND:
            return
        self._register_drop_tree(self.main)

    def _register_drop(self, widget):
        if not HAS_DND:
            return
        try:
            widget.drop_target_register(DND_FILES)
            widget.dnd_bind("<<Drop>>", self._on_drop)
            widget.dnd_bind("<<DropEnter>>", self._on_drag_enter)
            widget.dnd_bind("<<DropLeave>>", self._on_drag_leave)
        except Exception:
            pass

    def _register_drop_tree(self, widget):
        self._register_drop(widget)
        try:
            children = widget.winfo_children()
        except Exception:
            return
        for child in children:
            self._register_drop_tree(child)

    # ------------------------------------------------------------- drag&drop
    def _on_drag_enter(self, _event=None):
        if not self.running and not self.jobs:
            self.dropzone.set_dragging(True)

    def _on_drag_leave(self, _event=None):
        self.dropzone.set_dragging(False)

    def _on_drop(self, event):
        self.dropzone.set_dragging(False)
        try:
            paths = self.root.tk.splitlist(event.data)
        except Exception:
            paths = [event.data]
        self.add_paths(paths)

    # ----------------------------------------------------------- добавление
    def add_files(self):
        if self.running:
            return
        patterns = " ".join(f"*.{ext}" for ext in sorted(SUPPORTED_INPUT))
        paths = filedialog.askopenfilenames(
            title=t("choose_files_title"),
            filetypes=[
                (t("filter_media"), patterns),
                (t("filter_all"), "*.*"),
            ],
        )
        if paths:
            self.add_paths(paths)

    def add_paths(self, paths):
        if self.running:
            return
        known = {str(job.src).lower() for job in self.jobs}
        candidates: list[Path] = []
        for raw in paths:
            path = Path(str(raw))
            if path.is_dir():
                for sub in sorted(path.rglob("*")):
                    if sub.is_file() and \
                            sub.suffix.lower().lstrip(".") in SUPPORTED_INPUT:
                        candidates.append(sub)
            elif path.is_file():
                candidates.append(path)

        added = 0
        new_jobs: list[Job] = []
        for path in candidates:
            if path.suffix.lower().lstrip(".") not in SUPPORTED_INPUT:
                continue
            try:
                path = path.resolve()
            except OSError:
                pass
            key = str(path).lower()
            if key in known:
                continue
            try:
                size = path.stat().st_size
            except OSError:
                continue
            known.add(key)
            job = Job(
                id=self.next_id,
                src=path,
                size=size,
                kind=source_kind(path),
                targets=targets_for_source(path),
                fmt=default_target(path),
            )
            self.next_id += 1
            self.jobs.append(job)
            new_jobs.append(job)
            row = FileRow(self.scroll.inner, self, job, self.c)
            row.pack(fill="x", pady=(0, 8))
            self._register_drop_tree(row)
            self.rows[job.id] = row
            added += 1

        if added:
            self._sync_layout()
            self.status_var.set("")
            self.status_lbl.configure(fg=self.c["muted"])
            self.scroll.inner.update_idletasks()
            self.scroll.canvas.configure(scrollregion=self.scroll.canvas.bbox("all"))
            self.scroll.canvas.yview_moveto(1.0)
            for job in new_jobs:
                self._log("log_added", name=job.src.name)

    def remove_job(self, job: Job):
        if self.running:
            return
        row = self.rows.pop(job.id, None)
        if row is not None:
            row.destroy()
        if job in self.jobs:
            self.jobs.remove(job)
        self._sync_layout()
        self.status_var.set("")
        self.status_lbl.configure(fg=self.c["muted"])

    def clear_all(self):
        if self.running or not self.jobs:
            return
        for row in list(self.rows.values()):
            row.destroy()
        self.rows.clear()
        self.jobs.clear()
        self._sync_layout()
        self.status_var.set("")

    def _sync_layout(self):
        has = bool(self.jobs)
        if has:
            self.dropzone.grid_remove()
            self.scroll.grid()
            self.bottom.grid()
            self.actions.grid()
            total = sum(job.size for job in self.jobs)
            self.subtitle_var.set(
                f"{files_count(len(self.jobs))} · {human_size_l(total)}")
            if self.settings.get("show_log"):
                self.log_panel.grid()
                self.log_panel.scroll_to_end()
            else:
                self.log_panel.grid_remove()
        else:
            self.scroll.grid_remove()
            self.dropzone.grid()
            self.bottom.grid_remove()
            self.actions.grid_remove()
            self.log_panel.grid_remove()
            self.subtitle_var.set(t("app_subtitle"))

    # --------------------------------------------------- настройки и журнал
    def open_settings(self):
        if self.running:
            return
        if self.settings_window is not None:
            win = self.settings_window.win
            if win is not None:
                try:
                    if win.winfo_exists():
                        win.lift()
                        win.focus_force()
                        return
                except Exception:
                    pass
        self.settings_window = SettingsWindow(self)
        self.settings_window.open()

    def apply_settings(self, new_settings: dict):
        old_lang, old_dark = self.lang, self.dark
        self.settings = dict(new_settings)
        save_settings(self.settings)

        new_lang = resolve_language(self.settings.get("language", "system"))
        new_dark = resolve_dark(self.settings.get("theme", "system"))
        if new_lang != old_lang:
            set_language(new_lang)
            self.lang = new_lang
        if new_lang != old_lang or new_dark != old_dark:
            self.dark = new_dark
            self.c = palette(new_dark)
            self._rebuild_ui()
        else:
            self._sync_layout()

    def _rebuild_ui(self):
        if self.editor_window is not None:
            self.editor_window.close()
            self.editor_window = None
        self.rows.clear()
        try:
            self.main.destroy()
        except Exception:
            pass
        self.main = tk.Frame(self.root, bg=self.c["bg"])
        self.main.pack(fill="both", expand=True)
        self._build_ui()
        self._setup_dnd()

        for job in self.jobs:
            row = FileRow(self.scroll.inner, self, job, self.c)
            row.pack(fill="x", pady=(0, 8))
            self._register_drop_tree(row)
            self.rows[job.id] = row
        if self.outdir:
            self.folder_btn.set_path(self.outdir)

        self._sync_layout()
        self._render_log()
        self._apply_chrome()
        self.scroll.inner.update_idletasks()
        self.scroll.canvas.configure(scrollregion=self.scroll.canvas.bbox("all"))
        self.scroll.canvas.yview_moveto(1.0)

    def _log(self, key: str, level: str = "info", **params):
        stamp = time.strftime("%H:%M:%S")
        self.log_entries.append((stamp, level, key, dict(params)))
        if len(self.log_entries) > 500:
            del self.log_entries[:-500]
        if hasattr(self, "log_panel"):
            self.log_panel.append(stamp, level,
                                  self._format_log_text(key, params))

    def _format_log_text(self, key: str, params: dict) -> str:
        values = dict(params)
        if "message" in values:
            values["message"] = localize_error(str(values["message"]))
        if "count" in values:
            values["count"] = files_count(int(values["count"]))
        if "size" in values and not isinstance(values["size"], str):
            values["size"] = human_size_l(values["size"])
        return t(key, **values)

    def _render_log(self):
        rendered = []
        for stamp, level, key, params in self.log_entries:
            rendered.append((stamp, level, self._format_log_text(key, params)))
        self.log_panel.render(rendered)

    def clear_log(self):
        self.log_entries.clear()
        if hasattr(self, "log_panel"):
            self.log_panel.render([])

    def _open_results_folder(self):
        done = [job for job in self.jobs
                if job.status == "done" and job.dst is not None]
        if not done:
            return
        folder = Path(self.outdir) if self.outdir else Path(done[0].dst).parent
        try:
            if os.name == "nt":
                os.startfile(str(folder))
            else:
                subprocess.Popen(["xdg-open", str(folder)])
        except Exception:
            pass

    # ------------------------------------------------------------- настройки
    def change_target(self, job: Job, fmt: str):
        job.fmt = fmt
        if job.status != "queued":
            job.status = "queued"
            job.progress = 0.0
            job.speed = ""
            job.out_size = None
            job.dst = None
            job.message = ""
        row = self.rows.get(job.id)
        if row is not None:
            row.refresh()
        self.status_var.set("")
        self.status_lbl.configure(fg=self.c["muted"])

    # ------------------------------------------------------------- редактор
    def edit_job(self, job: Job):
        if self.running:
            return
        if self.editor_window is not None:
            current = self.editor_window
            if current.job is job and current.win is not None:
                current.focus()
                return
            current.close()
            self.editor_window = None
        self.editor_window = EditorWindow(self, job)
        self.editor_window.open()

    def apply_edit(self, job: Job, trim=None, crop=None):
        if self.running:
            return
        job.trim = trim
        job.crop = crop
        if job.status != "queued":
            job.status = "queued"
            job.progress = 0.0
            job.speed = ""
            job.out_size = None
            job.dst = None
            job.message = ""
        row = self.rows.get(job.id)
        if row is not None:
            row.refresh()
        self.status_var.set("")
        self.status_lbl.configure(fg=self.c["muted"])

    def editor_closed(self, editor):
        if self.editor_window is editor:
            self.editor_window = None

    def choose_dir(self):
        if self.running:
            return
        initial = str(self.outdir) if self.outdir else str(_BASE_DIR)
        chosen = filedialog.askdirectory(title=t("choose_dir_title"),
                                         initialdir=initial)
        if chosen:
            self.outdir = Path(chosen)
            self.folder_btn.set_path(self.outdir)
            for row in self.rows.values():
                row.refresh()

    def reset_dir(self):
        if self.running:
            return
        self.outdir = None
        self.folder_btn.set_path(None)
        for row in self.rows.values():
            row.refresh()

    # ----------------------------------------------------------- конвертация
    def toggle_conversion(self):
        if self.running:
            self.cancel()
        else:
            self.start_conversion()

    def start_conversion(self):
        if self.running:
            return
        if not FFMPEG:
            messagebox.showerror(
                t("ffmpeg_missing_title"),
                t("ffmpeg_missing_text"))
            return
        if not self.jobs:
            return

        pending = [job for job in self.jobs
                   if job.status in ("queued", "error", "cancelled")]
        if not pending:
            self.status_var.set(t("all_ready"))
            self.status_lbl.configure(fg=self.c["muted"])
            return

        reserved: set[str] = set()
        for job in pending:
            job.status = "queued"
            job.progress = 0.0
            job.speed = ""
            job.out_size = None
            job.message = ""
            suffix = ""
            if job.trim and job.crop:
                suffix = t("file_suffix_trimmed_cropped")
            elif job.trim:
                suffix = t("file_suffix_trimmed")
            elif job.crop:
                suffix = t("file_suffix_cropped")
            job.dst = resolve_output(job.src, job.fmt, self.outdir,
                                     overwrite=False, reserved=reserved,
                                     suffix=suffix)

        self.running = True
        self.cancel_event.clear()
        self.started_at = time.time()
        self.batch_total = len(pending)
        self.batch_ids = {job.id for job in pending}
        self.status_var.set(t("progress_counter", done=0,
                              total=self.batch_total))
        self.status_lbl.configure(fg=self.c["muted"])
        self._set_controls(False)
        self.convert_btn.set_text(t("cancel"), "ghost", icon="stop")
        self._log("log_batch_start", count=len(pending))
        for job in pending:
            row = self.rows.get(job.id)
            if row is not None:
                row.refresh()

        threading.Thread(target=self._worker, args=(pending, "high"),
                         daemon=True).start()

    def _worker(self, jobs: list[Job], quality: str):
        def task(job: Job):
            if self.cancel_event.is_set():
                self.events.put(("cancelled", job.id, None))
                return
            self.events.put(("start", job.id, None))
            last_pct = [-1]

            def on_progress(fraction: float, speed: str):
                pct = int(fraction * 100)
                if pct != last_pct[0]:
                    last_pct[0] = pct
                    self.events.put(("progress", job.id, (fraction, speed)))

            def on_proc(proc):
                job.proc = proc

            began = time.time()
            status, dst, message = convert_file(
                job.src, job.dst, job.fmt, quality,
                cancel_event=self.cancel_event,
                progress_cb=on_progress,
                proc_cb=on_proc,
                trim=job.trim,
                crop=job.crop,
            )
            job.proc = None
            if status == "done":
                self.events.put(("done", job.id, (dst, time.time() - began)))
            elif status == "cancelled":
                self.events.put(("cancelled", job.id, None))
            else:
                self.events.put(("error", job.id, message))

        workers = min(2, max(1, len(jobs)))
        with ThreadPoolExecutor(max_workers=workers) as pool:
            list(pool.map(task, jobs))
        self.events.put(("all_done", 0, None))

    def cancel(self):
        if not self.running:
            return
        self.cancel_event.set()
        self.convert_btn.set_text(t("cancel_ellipsis"), "ghost", icon="stop")
        for job in self.jobs:
            proc = job.proc
            if proc is not None:
                try:
                    proc.terminate()
                except Exception:
                    pass

    def _set_controls(self, enabled: bool):
        self.add_btn.set_enabled(enabled)
        self.clear_btn.set_enabled(enabled)
        self.folder_btn.set_enabled(enabled)
        self.settings_btn.set_enabled(enabled)
        for row in self.rows.values():
            row.refresh()

    # ---------------------------------------------------------------- события
    def _poll(self):
        if self._closing:
            return
        try:
            while True:
                event, job_id, payload = self.events.get_nowait()
                self._handle(event, job_id, payload)
        except queue.Empty:
            pass

        if self.running:
            finished = sum(
                1 for job in self.jobs
                if job.id in self.batch_ids
                and job.status in ("done", "error", "cancelled"))
            self.status_var.set(t("progress_counter", done=finished,
                                  total=self.batch_total))

        try:
            self.poll_job = self.root.after(100, self._poll)
        except tk.TclError:
            self.poll_job = None

    def _handle(self, event, job_id, payload):
        job = next((j for j in self.jobs if j.id == job_id), None)
        row = self.rows.get(job_id)
        if event == "start" and job:
            job.status = "running"
            self._log("log_started", name=job.src.name)
            if row:
                row.refresh()
        elif event == "progress" and job:
            job.progress, job.speed = payload
            if row:
                row.refresh()
        elif event == "done" and job:
            job.status = "done"
            job.progress = 1.0
            job.dst, _elapsed = payload
            try:
                job.out_size = Path(job.dst).stat().st_size
            except OSError:
                job.out_size = None
            self._log("log_done", name=job.src.name,
                      out=Path(job.dst).name,
                      size=job.out_size or 0)
            if row:
                row.refresh()
            if (self.settings.get("recycle_source") and job.out_size
                    and self._recycle_source(job)):
                self._log("log_recycled", name=job.src.name)
        elif event == "error" and job:
            job.status = "error"
            job.message = payload or t("unknown_error")
            self._log("log_error", level="error", name=job.src.name,
                      message=job.message)
            if row:
                row.refresh()
        elif event == "cancelled" and job:
            job.status = "cancelled"
            self._log("log_cancelled", name=job.src.name)
            if row:
                row.refresh()
        elif event == "all_done":
            self._finish()

    @staticmethod
    def _recycle_source(job: Job) -> bool:
        """Отправляет исходник в корзину Windows (только после успеха)."""
        if os.name != "nt":
            return False
        try:
            src = Path(job.src)
            dst = Path(job.dst) if job.dst else None
            if dst is None or not dst.exists() or not src.exists():
                return False
            if src.resolve() == dst.resolve():
                return False
        except OSError:
            return False

        class _ShFileOp(ctypes.Structure):
            _fields_ = [
                ("hwnd", ctypes.c_void_p),
                ("wFunc", ctypes.c_uint),
                ("pFrom", ctypes.c_wchar_p),
                ("pTo", ctypes.c_wchar_p),
                ("fFlags", ctypes.c_ushort),
                ("fAnyOperationsAborted", ctypes.c_int),
                ("hNameMappings", ctypes.c_void_p),
                ("lpszProgressTitle", ctypes.c_wchar_p),
            ]

        try:
            op = _ShFileOp()
            op.wFunc = 3                      # FO_DELETE
            op.pFrom = ctypes.c_wchar_p(str(src) + "\0")
            # FOF_ALLOWUNDO | FOF_NOCONFIRMATION | FOF_SILENT | FOF_NOERRORUI
            op.fFlags = 0x0040 | 0x0010 | 0x0004 | 0x0400
            code = ctypes.windll.shell32.SHFileOperationW(ctypes.byref(op))
        except Exception:
            return False
        return code == 0 and not op.fAnyOperationsAborted

    def _play_done_sound(self, ok: bool = True):
        if winsound is None:
            return
        try:
            winsound.MessageBeep(winsound.MB_ICONASTERISK if ok
                                 else winsound.MB_ICONHAND)
        except Exception:
            pass

    def _finish(self):
        self.running = False
        self._set_controls(True)
        self.convert_btn.set_text(t("convert"), "primary", icon="bolt")

        done = sum(1 for job in self.jobs
                   if job.id in self.batch_ids and job.status == "done")
        errors = sum(1 for job in self.jobs
                     if job.id in self.batch_ids and job.status == "error")
        cancelled = sum(1 for job in self.jobs
                        if job.id in self.batch_ids and job.status == "cancelled")

        self._log("log_batch_done", level="error" if errors else "info",
                  done=done, errors=errors, cancelled=cancelled)

        if cancelled and not done and not errors:
            self.status_var.set(t("cancelled_only"))
            self.status_lbl.configure(fg=self.c["muted"])
        else:
            parts = [t("status_done", n=done)]
            if errors:
                parts.append(t("status_errors", n=errors))
            if cancelled:
                parts.append(t("status_cancelled", n=cancelled))
            self.status_var.set(" · ".join(parts))
            self.status_lbl.configure(
                fg=self.c["danger"] if errors else self.c["muted"])

        if errors:
            messagebox.showwarning(
                t("errors_title"),
                t("errors_text", n=errors))

        if (done or errors) and self.settings.get("sound_done"):
            self._play_done_sound(not errors)

        if done and self.settings.get("open_folder"):
            self._open_results_folder()

        if (done and not errors and not cancelled
                and self.settings.get("quit_when_done")):
            try:
                self.root.after(900, self.on_close)
            except Exception:
                pass

    # ---------------------------------------------------------------- прочее
    @staticmethod
    def reveal(path: Path):
        try:
            if os.name == "nt":
                subprocess.Popen(["explorer", "/select,", str(path)])
            else:
                subprocess.Popen(["xdg-open", str(path.parent)])
        except Exception:
            pass

    def show_error(self, job: Job):
        messagebox.showerror(
            t("conversion_error_title"),
            f"{job.src.name}\n\n"
            f"{localize_error(job.message) or t('unknown_error')}")

    def on_close(self):
        if self._closing:
            return
        if self.running and self.settings.get("confirm_close", True):
            if not messagebox.askyesno(
                    t("close_running_title"),
                    t("close_running_text")):
                return
        if self.running:
            self.cancel_event.set()
            for job in self.jobs:
                if job.proc is not None:
                    try:
                        job.proc.terminate()
                    except Exception:
                        pass
        self._closing = True
        if self.poll_job is not None:
            try:
                self.root.after_cancel(self.poll_job)
            except Exception:
                pass
            self.poll_job = None
        if self.editor_window is not None:
            try:
                self.editor_window.close()
            except Exception:
                pass
            self.editor_window = None
        try:
            self.root.destroy()
        except tk.TclError:
            pass


# --------------------------------------------------------------------------- #
#  CLI
# --------------------------------------------------------------------------- #

def run_cli(args) -> int:
    if not FFMPEG:
        print("ffmpeg не найден. Запустите setup.bat.", file=sys.stderr)
        return 1
    args.format = args.format.lower().lstrip(".")
    if args.format not in KIND:
        print(f"Неизвестный формат: {args.format}", file=sys.stderr)
        return 1

    outdir = Path(args.output) if args.output else None
    if outdir:
        outdir.mkdir(parents=True, exist_ok=True)

    reserved: set[str] = set()
    failed = 0

    for name in args.files:
        src = Path(name)
        if not src.is_file():
            print(f"✗ {name}: файл не найден")
            failed += 1
            continue

        dst = resolve_output(src, args.format, outdir, args.overwrite, reserved)
        print(f"→ {src.name}  ⇒  {dst.name}")

        last = [-1]

        def on_progress(fraction, _speed, last=last):
            pct = int(fraction * 100)
            if pct != last[0]:
                last[0] = pct
                print(f"\r   {pct:3d}%", end="", flush=True)

        status, out, message = convert_file(
            src, dst, args.format, args.quality, progress_cb=on_progress)
        print()

        if status == "done" and out:
            print(f"   ✓ готово · {human_size(Path(out).stat().st_size)}")
        else:
            print(f"   ✗ {message}")
            failed += 1

    return 1 if failed else 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        description="DropConvert — быстрый конвертер видео, аудио и изображений.")
    parser.add_argument("files", nargs="*", help="файлы для конвертации")
    parser.add_argument("-f", "--format", help="целевой формат: mp4, mp3, png…")
    parser.add_argument("-q", "--quality", choices=QUALITY_KEYS, default="high",
                        help="качество (в интерфейсе всегда high)")
    parser.add_argument("-o", "--output", help="папка назначения")
    parser.add_argument("--overwrite", action="store_true",
                        help="перезаписывать существующие файлы")
    parser.add_argument("--check", action="store_true",
                        help="проверить окружение и выйти")
    args = parser.parse_args(argv)

    if args.check:
        if FFMPEG:
            print(f"ffmpeg: {FFMPEG}")
            print(f"версия: {ffmpeg_version() or 'неизвестна'}")
            print(f"Pillow: {'да' if HAS_PIL else 'нет'}")
            print(f"drag & drop: {'да' if HAS_DND else 'нет'}")
            return 0
        print("ffmpeg НЕ найден", file=sys.stderr)
        return 1

    if args.files:
        if not args.format:
            parser.error("укажите целевой формат, например: -f mp3")
        return run_cli(args)

    if os.name == "nt":
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(2)
        except Exception:
            pass

    root = TkinterDnD.Tk() if HAS_DND else tk.Tk()
    ConverterApp(root)
    root.mainloop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
