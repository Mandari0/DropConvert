#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Ядро конвертера: поиск ffmpeg, анализ файлов и сама конвертация.

Модуль ничего не знает про GUI, поэтому его можно использовать и из CLI.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import threading
from collections import deque
from pathlib import Path

BASE_DIR = (Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent))
            if getattr(sys, "frozen", False)
            else Path(__file__).resolve().parent)

# ---------------------------------------------------------------------------
#  Форматы
# ---------------------------------------------------------------------------

FORMATS = [
    ("mp4", "video"), ("mkv", "video"), ("avi", "video"), ("mov", "video"),
    ("webm", "video"), ("gif", "video"),
    ("mp3", "audio"), ("ogg", "audio"), ("wav", "audio"), ("flac", "audio"),
    ("m4a", "audio"), ("opus", "audio"), ("aac", "audio"),
    ("png", "image"), ("jpg", "image"), ("webp", "image"),
    ("bmp", "image"), ("tiff", "image"), ("ico", "image"),
]
KIND = {ext: kind for ext, kind in FORMATS}
KIND_LABEL = {"video": "видео", "audio": "аудио", "image": "изображение"}
FMT_LABEL = {ext: f"{ext.upper()} — {KIND_LABEL[kind]}" for ext, kind in FORMATS}

IMAGE_EXTS = {"png", "jpg", "jpeg", "webp", "bmp", "tif", "tiff", "ico", "avif", "heic"}
SUPPORTED_INPUT = {
    "mp4", "mkv", "avi", "mov", "webm", "m4v", "mpg", "mpeg", "ts", "m2ts",
    "wmv", "flv", "3gp", "ogv", "gif",
    "mp3", "wav", "flac", "ogg", "oga", "m4a", "aac", "opus", "wma", "aiff",
    "aif", "m4b",
    "png", "jpg", "jpeg", "webp", "bmp", "tif", "tiff", "ico", "avif", "heic",
}

AUDIO_INPUT = {
    "mp3", "wav", "flac", "ogg", "oga", "m4a", "aac", "opus", "wma", "aiff",
    "aif", "m4b",
}

# Куда можно конвертировать файл каждого типа. Видео можно вытащить в аудио.
TARGETS_BY_KIND = {
    "video": [
        "mp4", "mkv", "mov", "webm", "avi", "gif",
        "mp3", "m4a", "ogg", "wav", "flac", "opus", "aac",
    ],
    "audio": ["mp3", "m4a", "wav", "ogg", "flac", "opus", "aac"],
    "image": ["png", "jpg", "webp", "bmp", "tiff", "ico"],
}

# Формат, который предлагается первым, если исходный уже такой.
PREFERRED_TARGET = {
    "video": ["mp4", "mkv", "webm"],
    "audio": ["mp3", "m4a", "wav"],
    "image": ["png", "jpg", "webp"],
}


def source_kind(path: Path) -> str:
    """Тип исходного файла: video / audio / image."""
    ext = Path(path).suffix.lower().lstrip(".")
    if ext in IMAGE_EXTS:
        return "image"
    if ext in AUDIO_INPUT:
        return "audio"
    return "video"


def targets_for_source(path: Path) -> list[str]:
    """Список форматов, в которые имеет смысл конвертировать этот файл."""
    return list(TARGETS_BY_KIND[source_kind(path)])


def default_target(path: Path) -> str:
    """Разумный формат по умолчанию: mp4 / mp3 / png, если он не совпадает."""
    ext = Path(path).suffix.lower().lstrip(".")
    kind = source_kind(path)
    for target in PREFERRED_TARGET[kind]:
        if target != ext:
            return target
    for target in targets_for_source(path):
        if target != ext:
            return target
    return targets_for_source(path)[0]


QUALITY_LABELS = ["Высокое качество", "Среднее (рекомендуется)", "Малое (компактнее)"]
QUALITY_KEYS = ["high", "medium", "low"]


def human_size(num: float) -> str:
    """Человекочитаемый размер файла."""
    num = float(num)
    for unit in ("Б", "КБ", "МБ", "ГБ", "ТБ"):
        if num < 1024 or unit == "ТБ":
            if unit == "Б":
                return f"{num:.0f} {unit}"
            return f"{num:.1f} {unit}".replace(".", ",")
        num /= 1024
    return f"{num:.1f} ТБ".replace(".", ",")


# ---------------------------------------------------------------------------
#  Поиск ffmpeg
# ---------------------------------------------------------------------------

def _popen_kwargs() -> dict:
    """Скрыть чёрные окна консоли на Windows."""
    if os.name == "nt":
        return {"creationflags": 0x08000000}  # CREATE_NO_WINDOW
    return {}


def find_ffmpeg() -> str | None:
    """Ищет ffmpeg: локальная копия в vendor -> bin -> PATH."""
    vendor = BASE_DIR / "vendor"
    if vendor.is_dir() and str(vendor) not in sys.path:
        sys.path.insert(0, str(vendor))
    try:
        import imageio_ffmpeg  # поставляется вместе с приложением
        exe = imageio_ffmpeg.get_ffmpeg_exe()
        if exe and Path(exe).exists():
            return exe
    except Exception:
        pass

    for candidate in (
        BASE_DIR / "bin" / "ffmpeg.exe",
        BASE_DIR / "ffmpeg.exe",
        BASE_DIR / "bin" / "ffmpeg",
    ):
        if candidate.exists():
            return str(candidate)

    bin_dir = BASE_DIR / "bin"
    if bin_dir.is_dir():
        for candidate in sorted(bin_dir.glob("ffmpeg*.exe")):
            return str(candidate)

    return shutil.which("ffmpeg")


FFMPEG = find_ffmpeg()


def ffmpeg_version() -> str:
    if not FFMPEG:
        return ""
    try:
        proc = subprocess.run(
            [FFMPEG, "-hide_banner", "-version"],
            capture_output=True, text=True, encoding="utf-8", errors="replace",
            timeout=15, **_popen_kwargs(),
        )
        first = (proc.stdout or "").splitlines()[0] if proc.stdout else ""
        match = re.search(r"ffmpeg version (\S+)", first)
        return match.group(1) if match else first.strip()
    except Exception:
        return ""


# ---------------------------------------------------------------------------
#  Анализ исходного файла
# ---------------------------------------------------------------------------

_probe_cache: dict[tuple, tuple] = {}
_probe_lock = threading.Lock()


def probe_media(path: Path) -> tuple[float | None, bool, bool]:
    """Возвращает (длительность в секундах, есть видео, есть аудио)."""
    path = Path(path)
    try:
        stat = path.stat()
    except OSError:
        return None, False, False

    key = (str(path.resolve()).lower(), stat.st_mtime_ns, stat.st_size)
    with _probe_lock:
        if key in _probe_cache:
            return _probe_cache[key]

    try:
        proc = subprocess.run(
            [FFMPEG, "-hide_banner", "-i", str(path)],
            capture_output=True, text=True, encoding="utf-8", errors="replace",
            timeout=120, **_popen_kwargs(),
        )
        text = (proc.stderr or "") + (proc.stdout or "")
    except Exception:
        text = ""

    duration = None
    match = re.search(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)", text)
    if match:
        hours, minutes, seconds = match.groups()
        duration = int(hours) * 3600 + int(minutes) * 60 + float(seconds)
        if duration <= 0:
            duration = None

    has_video = bool(re.search(r"Stream #\d+:\d+.*?:\s*Video:", text))
    has_audio = bool(re.search(r"Stream #\d+:\d+.*?:\s*Audio:", text))
    result = (duration, has_video, has_audio)
    with _probe_lock:
        _probe_cache[key] = result
    return result


# ---------------------------------------------------------------------------
#  Сборка команды ffmpeg
# ---------------------------------------------------------------------------

def build_command(src: Path, dst: Path, fmt: str, quality: str,
                  has_video: bool, has_audio: bool,
                  trim: tuple[float, float] | None = None,
                  crop: tuple[int, int, int, int] | None = None) -> list[str]:
    """Собирает аргументы ffmpeg под выбранный формат и качество."""
    src, dst = Path(src), Path(dst)
    kind = KIND[fmt]
    q = QUALITY_KEYS.index(quality) if quality in QUALITY_KEYS else 1
    source_is_image = src.suffix.lower().lstrip(".") in IMAGE_EXTS

    # Картинку в видео превращаем в 10-секундный ролик.
    input_opts: list[str] = []
    limit_opts: list[str] = []
    if kind == "video" and source_is_image:
        input_opts = ["-loop", "1", "-t", "10"]
    elif trim and not source_is_image:
        start, end = trim
        start = max(0.0, float(start))
        end = max(start + 0.05, float(end))
        input_opts = ["-ss", f"{start:.3f}"]
        limit_opts = ["-t", f"{end - start:.3f}"]

    cmd = [
        FFMPEG, "-hide_banner", "-nostdin", "-y",
        "-progress", "pipe:1", "-nostats",
        *input_opts, "-i", str(src), *limit_opts,
    ]

    crop_filter = ""
    if crop:
        x, y, w, h = (max(0, int(v)) for v in crop)
        if w > 1 and h > 1:
            crop_filter = f"crop={w}:{h}:{x}:{y}"

    crf = ("18", "23", "28")[q]
    preset = ("slow", "medium", "veryfast")[q]
    aac_br = ("256k", "192k", "128k")[q]

    if kind == "video":
        if fmt == "gif":
            widths = ("720", "480", "320")
            fps = ("15", "12", "10")
            pre = f"{crop_filter}," if crop_filter else ""
            filt = (
                f"[0:v] {pre}fps={fps[q]},scale={widths[q]}:-2:flags=lanczos,"
                "split [a][b];[a] palettegen [p];[b][p] paletteuse"
            )
            return cmd + ["-filter_complex", filt, "-an", str(dst)]

        extra = ["-map", "0:v:0"]
        extra += ["-map", "0:a:0?"] if has_audio else ["-an"]

        video_filters = []
        if crop_filter:
            video_filters.append(crop_filter)
        # Некоторые кодеки требуют чётных размеров кадра.
        if fmt in ("mp4", "mkv", "mov", "avi"):
            video_filters.append("scale=trunc(iw/2)*2:trunc(ih/2)*2")
        if video_filters:
            extra += ["-vf", ",".join(video_filters)]

        if fmt in ("mp4", "mov"):
            extra += [
                "-c:v", "libx264", "-preset", preset, "-crf", crf,
                "-pix_fmt", "yuv420p", "-movflags", "+faststart",
            ]
            if has_audio:
                extra += ["-c:a", "aac", "-b:a", aac_br]
        elif fmt == "mkv":
            extra += ["-c:v", "libx264", "-preset", preset, "-crf", crf]
            if has_audio:
                extra += ["-c:a", "aac", "-b:a", aac_br]
        elif fmt == "avi":
            extra += ["-c:v", "mpeg4", "-vtag", "XVID", "-q:v", ("3", "5", "8")[q]]
            if has_audio:
                extra += ["-c:a", "libmp3lame", "-b:a", "192k"]
        elif fmt == "webm":
            extra += [
                "-c:v", "libvpx-vp9", "-crf", ("28", "34", "40")[q],
                "-b:v", "0", "-row-mt", "1", "-cpu-used", "4",
            ]
            if has_audio:
                extra += ["-c:a", "libopus", "-b:a", "128k"]
        return cmd + extra + [str(dst)]

    if kind == "audio":
        extra = ["-vn", "-map", "0:a:0?"]
        if fmt == "mp3":
            extra += ["-c:a", "libmp3lame", "-b:a", ("320k", "192k", "128k")[q]]
        elif fmt == "ogg":
            extra += ["-c:a", "libvorbis", "-q:a", ("8", "5", "3")[q]]
        elif fmt == "wav":
            extra += ["-c:a", "pcm_s16le"]
        elif fmt == "flac":
            extra += ["-c:a", "flac", "-compression_level", "8"]
        elif fmt == "m4a":
            extra += ["-c:a", "aac", "-b:a", aac_br]
        elif fmt == "opus":
            extra += ["-c:a", "libopus", "-b:a", ("160k", "96k", "64k")[q]]
        elif fmt == "aac":
            extra += ["-c:a", "aac", "-b:a", aac_br]
        return cmd + extra + [str(dst)]

    # Изображения
    extra = ["-map", "0:v:0", "-frames:v", "1", "-update", "1", "-an"]
    image_filters = []
    if crop_filter:
        image_filters.append(crop_filter)
    if fmt == "jpg":
        extra += ["-q:v", ("2", "4", "7")[q]]
    elif fmt == "webp":
        extra += ["-c:v", "libwebp", "-quality", ("95", "85", "70")[q]]
    elif fmt == "png":
        extra += ["-c:v", "png"]
    elif fmt == "bmp":
        extra += ["-c:v", "bmp"]
    elif fmt == "tiff":
        extra += ["-c:v", "tiff"]
    elif fmt == "ico":
        image_filters += [
            "scale=256:256:force_original_aspect_ratio=decrease",
            "pad=256:256:(ow-iw)/2:(oh-ih)/2:color=white@0,format=rgba",
        ]
        extra += ["-c:v", "png"]
    if image_filters:
        extra += ["-vf", ",".join(image_filters)]
    return cmd + extra + [str(dst)]


# ---------------------------------------------------------------------------
#  Конвертация одного файла
# ---------------------------------------------------------------------------

def _extract_error(tail: deque) -> str:
    interesting = [
        line for line in tail
        if re.search(r"error|invalid|could not|no such|unable|failed|does not|not supported",
                     line, re.IGNORECASE)
    ]
    source = interesting or [line for line in tail if not line.startswith(("frame=", "size="))]
    text = " | ".join(source[-3:]).strip()
    return text[:500] or "ffmpeg завершился с ошибкой"


def convert_file(src: Path, dst: Path, fmt: str, quality: str,
                 cancel_event: threading.Event | None = None,
                 progress_cb=None, proc_cb=None,
                 trim: tuple[float, float] | None = None,
                 crop: tuple[int, int, int, int] | None = None,
                 ) -> tuple[str, Path | None, str]:
    """Конвертирует один файл.

    Возвращает (статус, путь результата, сообщение), где статус —
    "done", "error" или "cancelled".
    """
    src, dst = Path(src), Path(dst)

    try:
        duration, has_video, has_audio = probe_media(src)
    except Exception as exc:  # pragma: no cover - защитная ветка
        return "error", None, f"не удалось прочитать файл: {exc}"

    kind = KIND.get(fmt)
    if kind is None:
        return "error", None, f"неизвестный формат: {fmt}"
    if kind in ("video", "image") and not has_video:
        return "error", None, "в файле нет видеодорожки"
    if kind == "audio" and not has_audio:
        return "error", None, "в файле нет аудиодорожки"
    if kind == "video" and src.suffix.lower().lstrip(".") in IMAGE_EXTS:
        duration = 10.0
    if trim and kind in ("video", "audio"):
        duration = max(0.05, float(trim[1]) - float(trim[0]))

    cmd = build_command(src, dst, fmt, quality, has_video, has_audio,
                        trim=trim, crop=crop)
    try:
        dst.parent.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        return "error", None, f"не удалось создать папку: {exc}"

    try:
        proc = subprocess.Popen(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            bufsize=1,
            **_popen_kwargs(),
        )
    except OSError as exc:
        return "error", None, f"не удалось запустить ffmpeg: {exc}"

    if proc_cb:
        proc_cb(proc)

    tail: deque[str] = deque(maxlen=60)
    speed = ""
    cancelled = False
    rc = -1
    try:
        assert proc.stdout is not None
        for raw in proc.stdout:
            line = raw.strip()
            if not line:
                continue
            tail.append(line)

            if cancel_event is not None and cancel_event.is_set():
                cancelled = True
                break

            if line.startswith("out_time_us="):
                try:
                    microseconds = int(line.split("=", 1)[1])
                except ValueError:
                    microseconds = -1
                if microseconds >= 0 and duration and progress_cb:
                    fraction = min(microseconds / 1_000_000 / duration, 0.999)
                    progress_cb(max(0.0, fraction), speed)
            elif line.startswith("speed="):
                speed = line.split("=", 1)[1].strip()
            elif line.startswith("progress=end") and progress_cb:
                progress_cb(1.0, speed)
    finally:
        if cancelled:
            try:
                proc.terminate()
            except Exception:
                pass
        try:
            rc = proc.wait(timeout=15)
        except subprocess.TimeoutExpired:
            proc.kill()
            rc = proc.wait()
        if proc.stdout:
            proc.stdout.close()

    if cancelled or (cancel_event is not None and cancel_event.is_set()):
        return "cancelled", None, "отменено"
    if rc != 0:
        return "error", None, _extract_error(tail)
    if not dst.exists():
        return "error", None, "ffmpeg завершился без ошибки, но файл не создан"
    return "done", dst, ""


# ---------------------------------------------------------------------------
#  Имя выходного файла
# ---------------------------------------------------------------------------

def resolve_output(src: Path, fmt: str, outdir: Path | None,
                   overwrite: bool, reserved: set[str] | None = None,
                   suffix: str = "") -> Path:
    """Подбирает свободное имя, не затирая исходник и чужие файлы."""
    src = Path(src)
    folder = Path(outdir) if outdir else src.parent
    reserved = reserved if reserved is not None else set()

    stem = f"{src.stem}{suffix}"
    candidate = folder / f"{stem}.{fmt}"
    try:
        same_as_source = candidate.resolve() == src.resolve()
    except OSError:
        same_as_source = str(candidate).lower() == str(src).lower()
    if same_as_source:
        stem = f"{stem}_converted"
        candidate = folder / f"{stem}.{fmt}"

    index = 1
    while (not overwrite and candidate.exists()) or str(candidate).lower() in reserved:
        candidate = folder / f"{stem} ({index}).{fmt}"
        index += 1
    reserved.add(str(candidate).lower())
    return candidate
