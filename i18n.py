#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Строки интерфейса и переключение языка (русский / английский)."""

from __future__ import annotations

import ctypes
import locale

LANGUAGES = ("ru", "en")
_CURRENT = "ru"


STRINGS = {
    "ru": {
        "app_title": "DropConvert",
        "app_subtitle": "Конвертер видео, аудио и изображений",
        "settings": "Настройки",
        "add": "Добавить",
        "clear": "Очистить",
        "convert": "Конвертировать",
        "cancel": "Отмена",
        "cancel_ellipsis": "Отмена…",
        "all_ready": "Все файлы уже готовы",
        "progress_counter": "{done} из {total}",
        "status_done": "Готово: {n}",
        "status_errors": "ошибок: {n}",
        "status_cancelled": "отменено: {n}",
        "cancelled_only": "Отменено",
        "errors_title": "Есть ошибки",
        "errors_text": "Не удалось конвертировать файлов: {n}.\n"
                       "Двойной клик по строке покажет подробности.",
        "ffmpeg_missing_title": "ffmpeg не найден",
        "ffmpeg_missing_text": "Не удалось найти ffmpeg.\n\n"
                               "Запустите setup.bat или положите ffmpeg.exe в папку bin.",
        "choose_files_title": "Выберите файлы",
        "filter_media": "Видео, аудио и изображения",
        "filter_all": "Все файлы",
        "choose_dir_title": "Куда сохранять файлы",
        "conversion_error_title": "Ошибка конвертации",
        "unknown_error": "Неизвестная ошибка",
        "close_running_title": "Идёт конвертация",
        "close_running_text": "Остановить конвертацию и закрыть программу?",
        "drop_title": "Перетащите файлы сюда",
        "drop_release": "Отпустите файлы",
        "drop_hint": "или нажмите, чтобы выбрать",
        "drop_button": "Выбрать файлы",
        "drop_formats": "Видео, аудио и изображения",
        "folder_default": "Рядом с исходными файлами",
        "kind_video": "видео",
        "kind_audio": "аудио",
        "kind_image": "изображение",
        "row_meta": "{kind} · {size}",
        "row_done": "Готово · {size}",
        "row_converting": "Конвертация · {pct}%",
        "row_converting_speed": "{pct}% · {speed}",
        "row_cancelled": "Отменено",
        "row_error": "Ошибка",
        "row_trim": "{start}–{end}",
        "row_crop": "{w}×{h}",
        "file_suffix_trimmed": " (обрезано)",
        "file_suffix_cropped": " (кадрировано)",
        "file_suffix_trimmed_cropped": " (обрезано и кадрировано)",
        "settings_title": "Настройки",
        "settings_heading": "Настройки DropConvert",
        "settings_subtitle": "Конвертер видео, аудио и изображений",
        "section_appearance": "ОФОРМЛЕНИЕ",
        "language": "Язык",
        "language_hint": "Язык интерфейса",
        "lang_system": "Системный",
        "lang_ru": "Русский",
        "lang_en": "English",
        "theme": "Тема",
        "theme_hint": "Оформление окна",
        "theme_system": "Системная",
        "theme_light": "Светлая",
        "theme_dark": "Тёмная",
        "section_behavior": "РАБОТА",
        "show_log": "Показывать журнал",
        "show_log_hint": "История действий под списком файлов",
        "open_folder": "Открывать папку после конвертации",
        "open_folder_hint": "Показать папку с результатами по завершении партии",
        "sound_done": "Звуковой сигнал по завершении",
        "sound_done_hint": "Короткий сигнал, когда вся партия готова",
        "quit_when_done": "Закрывать окно по завершении",
        "quit_when_done_hint": "Выходить из программы, если партия прошла без ошибок",
        "recycle_source": "Удалять исходники в корзину",
        "recycle_source_hint": "После успешной конвертации отправлять исходный файл в корзину",
        "confirm_close": "Спрашивать перед закрытием",
        "confirm_close_hint": "Предупреждать, если окно закрывают во время конвертации",
        "reset": "Сбросить",
        "save": "Сохранить",
        "log_title": "Журнал",
        "clear_log": "Очистить",
        "log_empty": "Пока пусто",
        "log_added": "Добавлено: {name}",
        "log_started": "Конвертация: {name}",
        "log_done": "Готово: {name} → {out} · {size}",
        "log_error": "Ошибка: {name} — {message}",
        "log_cancelled": "Отменено: {name}",
        "log_recycled": "Исходник перемещён в корзину: {name}",
        "log_batch_start": "Начало: {count}",
        "log_batch_done": "Партия завершена: готово {done} · ошибок {errors} · "
                          "отменено {cancelled}",
        "editor_trim_title": "Обрезка",
        "editor_crop_title": "Кадрирование",
        "editor_trim_subtitle": "{kind} · {duration}",
        "editor_crop_subtitle": "{kind} · {w} × {h} px",
        "editor_trim_hint": "Перетащите маркеры начала и конца — в результат "
                            "попадёт только выбранный фрагмент.",
        "editor_crop_hint": "Перетащите рамку или её края. При необходимости "
                            "выберите пропорции.",
        "editor_start": "Начало",
        "editor_end": "Конец",
        "editor_length": "Длительность",
        "editor_preview": "Просмотр",
        "editor_preparing": "Готовим…",
        "editor_preview_hint": "Просмотр идёт прямо в окне редактора",
        "editor_play": "Смотреть",
        "editor_pause": "Пауза",
        "editor_video_subtitle": "{w} × {h} px · {duration}",
        "editor_video_hint": "Кликните по дорожке, чтобы посмотреть кадр, "
                             "тяните маркеры, чтобы выбрать фрагмент, и рамку "
                             "на кадре, чтобы обрезать края видео. Пробел — "
                             "воспроизведение, стрелки — по кадрам.",
        "editor_audio_hint": "Тяните маркеры, чтобы выбрать фрагмент записи. "
                             "«Смотреть» или пробел — прослушать выбранное.",
        "editor_aspect": "Пропорции",
        "editor_size": "{w} × {h} px",
        "aspect_free": "Свободно",
        "aspect_original": "Как в оригинале",
        "aspect_square": "1:1",
        "aspect_4_3": "4:3",
        "aspect_3_2": "3:2",
        "aspect_16_9": "16:9",
        "editor_error_title": "Не удалось открыть файл",
        "editor_error_text": "Не удалось подготовить предпросмотр.\n\n{message}",
        "editor_preview_error": "Не удалось создать предпросмотр.\n\n{message}",
        "editor_no_duration": "Не удалось определить длительность файла.",
        "editor_apply": "Применить",
    },
    "en": {
        "app_title": "DropConvert",
        "app_subtitle": "Video, audio and image converter",
        "settings": "Settings",
        "add": "Add",
        "clear": "Clear",
        "convert": "Convert",
        "cancel": "Cancel",
        "cancel_ellipsis": "Cancelling…",
        "all_ready": "All files are already converted",
        "progress_counter": "{done} of {total}",
        "status_done": "Done: {n}",
        "status_errors": "errors: {n}",
        "status_cancelled": "cancelled: {n}",
        "cancelled_only": "Cancelled",
        "errors_title": "Some files failed",
        "errors_text": "{n} file(s) could not be converted.\n"
                       "Double-click a row for details.",
        "ffmpeg_missing_title": "ffmpeg not found",
        "ffmpeg_missing_text": "Could not find ffmpeg.\n\n"
                               "Run setup.bat or put ffmpeg.exe into the bin folder.",
        "choose_files_title": "Choose files",
        "filter_media": "Video, audio and images",
        "filter_all": "All files",
        "choose_dir_title": "Choose output folder",
        "conversion_error_title": "Conversion error",
        "unknown_error": "Unknown error",
        "close_running_title": "Conversion in progress",
        "close_running_text": "Stop the conversion and quit?",
        "drop_title": "Drop files here",
        "drop_release": "Release to add",
        "drop_hint": "or click to choose",
        "drop_button": "Choose files",
        "drop_formats": "Video, audio and images",
        "folder_default": "Next to the source files",
        "kind_video": "video",
        "kind_audio": "audio",
        "kind_image": "image",
        "row_meta": "{kind} · {size}",
        "row_done": "Done · {size}",
        "row_converting": "Converting · {pct}%",
        "row_converting_speed": "{pct}% · {speed}",
        "row_cancelled": "Cancelled",
        "row_error": "Error",
        "row_trim": "{start}–{end}",
        "row_crop": "{w}×{h}",
        "file_suffix_trimmed": " (trimmed)",
        "file_suffix_cropped": " (cropped)",
        "file_suffix_trimmed_cropped": " (trimmed & cropped)",
        "settings_title": "Settings",
        "settings_heading": "DropConvert Settings",
        "settings_subtitle": "Video, audio and image converter",
        "section_appearance": "APPEARANCE",
        "language": "Language",
        "language_hint": "Interface language",
        "lang_system": "System",
        "lang_ru": "Русский",
        "lang_en": "English",
        "theme": "Theme",
        "theme_hint": "Window appearance",
        "theme_system": "System",
        "theme_light": "Light",
        "theme_dark": "Dark",
        "section_behavior": "WORKFLOW",
        "show_log": "Show log",
        "show_log_hint": "Activity history below the file list",
        "open_folder": "Open folder when finished",
        "open_folder_hint": "Show the output folder when the batch is finished",
        "sound_done": "Play a sound when finished",
        "sound_done_hint": "A short chime once the whole batch is done",
        "quit_when_done": "Close the window when finished",
        "quit_when_done_hint": "Quit the app when the batch finishes without errors",
        "recycle_source": "Move sources to the Recycle Bin",
        "recycle_source_hint": "Send the source file to the Recycle Bin after a successful conversion",
        "confirm_close": "Confirm before closing",
        "confirm_close_hint": "Warn when the window is closed during a conversion",
        "reset": "Reset",
        "save": "Save",
        "log_title": "Log",
        "clear_log": "Clear",
        "log_empty": "Nothing here yet",
        "log_added": "Added: {name}",
        "log_started": "Converting: {name}",
        "log_done": "Done: {name} → {out} · {size}",
        "log_error": "Error: {name} — {message}",
        "log_cancelled": "Cancelled: {name}",
        "log_recycled": "Source moved to the Recycle Bin: {name}",
        "log_batch_start": "Started: {count}",
        "log_batch_done": "Batch finished: {done} done · {errors} failed · "
                          "{cancelled} cancelled",
        "editor_trim_title": "Trim",
        "editor_crop_title": "Crop",
        "editor_trim_subtitle": "{kind} · {duration}",
        "editor_crop_subtitle": "{kind} · {w} × {h} px",
        "editor_trim_hint": "Drag the start and end handles — only the selected "
                            "part will be converted.",
        "editor_crop_hint": "Drag the frame or its edges. Pick an aspect ratio "
                            "if you need one.",
        "editor_start": "Start",
        "editor_end": "End",
        "editor_length": "Length",
        "editor_preview": "Preview",
        "editor_preparing": "Preparing…",
        "editor_preview_hint": "Preview plays right inside the editor",
        "editor_play": "Play",
        "editor_pause": "Pause",
        "editor_video_subtitle": "{w} × {h} px · {duration}",
        "editor_video_hint": "Click the timeline to preview a frame, drag the "
                             "markers to pick a fragment and drag the frame on "
                             "the monitor to crop the video. Space plays, "
                             "arrow keys step frame by frame.",
        "editor_audio_hint": "Drag the markers to pick a fragment. Press Play "
                             "or Space to listen to the selection.",
        "editor_aspect": "Aspect ratio",
        "editor_size": "{w} × {h} px",
        "aspect_free": "Free",
        "aspect_original": "Original",
        "aspect_square": "1:1",
        "aspect_4_3": "4:3",
        "aspect_3_2": "3:2",
        "aspect_16_9": "16:9",
        "editor_error_title": "Could not open the file",
        "editor_error_text": "Could not prepare the preview.\n\n{message}",
        "editor_preview_error": "Could not build the preview.\n\n{message}",
        "editor_no_duration": "Could not determine the file duration.",
        "editor_apply": "Apply",
    },
}


def set_language(language: str):
    global _CURRENT
    _CURRENT = language if language in LANGUAGES else "ru"


def get_language() -> str:
    return _CURRENT


def t(key: str, **kwargs) -> str:
    table = STRINGS.get(_CURRENT, STRINGS["ru"])
    text = table.get(key)
    if text is None:
        text = STRINGS["ru"].get(key, key)
    if kwargs:
        try:
            return text.format(**kwargs)
        except Exception:
            return text
    return text


def human_size_l(num) -> str:
    """Размер файла с единицами текущего языка."""
    from ffmpeg_core import human_size
    text = human_size(num)
    if _CURRENT == "en":
        for ru, en in (("ТБ", "TB"), ("ГБ", "GB"), ("МБ", "MB"), ("КБ", "KB")):
            text = text.replace(ru, en)
        text = text.replace(" Б", " B").replace(",", ".")
    return text


def format_time(seconds, tenths: bool = False) -> str:
    """mm:ss или mm:ss.d — компактная длительность для интерфейса."""
    try:
        value = max(0.0, float(seconds))
    except (TypeError, ValueError):
        value = 0.0
    if tenths:
        ticks = int(round(value * 10))
        minutes, rest = divmod(ticks, 600)
        secs, fraction = divmod(rest, 10)
        return f"{minutes}:{secs:02d}.{fraction}"
    minutes, secs = divmod(int(value), 60)
    return f"{minutes}:{secs:02d}"


def files_count(count: int) -> str:
    if _CURRENT == "en":
        return f"{count} file" if count == 1 else f"{count} files"
    if count % 10 == 1 and count % 100 != 11:
        word = "файл"
    elif 2 <= count % 10 <= 4 and not 12 <= count % 100 <= 14:
        word = "файла"
    else:
        word = "файлов"
    return f"{count} {word}"


def system_language() -> str:
    """Язык системы: русский, иначе английский."""
    try:
        langid = ctypes.windll.kernel32.GetUserDefaultUILanguage()
        if (langid & 0x3FF) == 0x19:  # LANG_RUSSIAN
            return "ru"
        return "en"
    except Exception:
        try:
            code = locale.getlocale()[0] or ""
        except Exception:
            code = ""
        return "ru" if code.lower().startswith("ru") else "en"


def resolve_language(setting: str) -> str:
    if setting in LANGUAGES:
        return setting
    return system_language()


_ERROR_MAP = (
    ("в файле нет видеодорожки", "no video stream in this file"),
    ("в файле нет аудиодорожки", "no audio stream in this file"),
    ("не удалось прочитать файл:", "could not read file:"),
    ("не удалось создать папку:", "could not create folder:"),
    ("не удалось запустить ffmpeg:", "could not start ffmpeg:"),
    ("ffmpeg завершился без ошибки, но файл не создан",
     "ffmpeg finished without errors but produced no file"),
    ("ffmpeg завершился с ошибкой", "ffmpeg failed"),
    ("неизвестный формат:", "unknown format:"),
    ("отменено", "cancelled"),
)


def localize_error(message: str) -> str:
    """Переводит типовые сообщения ядра на английский."""
    if _CURRENT != "en" or not message:
        return message
    for russian, english in _ERROR_MAP:
        if message.startswith(russian):
            return english + message[len(russian):]
    return message
