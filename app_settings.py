#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Хранение пользовательских настроек."""

from __future__ import annotations

import json
import os
from pathlib import Path

APP_DIR = "DropConvert"
LEGACY_DIR = "FileConverter"

DEFAULTS = {
    "language": "system",   # system | ru | en
    "theme": "system",      # system | light | dark
    "show_log": False,
    "open_folder": False,
    "sound_done": False,
    "quit_when_done": False,
    "recycle_source": False,
    "confirm_close": True,
}

_ALLOWED = {
    "language": {"system", "ru", "en"},
    "theme": {"system", "light", "dark"},
    "show_log": {True, False},
    "open_folder": {True, False},
    "sound_done": {True, False},
    "quit_when_done": {True, False},
    "recycle_source": {True, False},
    "confirm_close": {True, False},
}


def _base_dir() -> Path | None:
    base = os.environ.get("APPDATA")
    if base:
        return Path(base)
    return None


def settings_path() -> Path:
    override = (os.environ.get("DROPCONVERT_CONFIG")
                or os.environ.get("CONVERTER_CONFIG"))
    if override:
        return Path(override)
    base = _base_dir()
    if base:
        return base / APP_DIR / "settings.json"
    return Path.home() / ".dropconvert" / "settings.json"


def _legacy_path() -> Path | None:
    base = _base_dir()
    if base:
        return base / LEGACY_DIR / "settings.json"
    return Path.home() / ".file_converter" / "settings.json"


def load_settings() -> dict:
    path = settings_path()
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        raw = {}
        legacy = _legacy_path()
        if legacy is not None and legacy != path:
            try:
                raw = json.loads(legacy.read_text(encoding="utf-8"))
            except Exception:
                raw = {}
    if not isinstance(raw, dict):
        raw = {}

    result = dict(DEFAULTS)
    for key, allowed in _ALLOWED.items():
        value = raw.get(key, result[key])
        if isinstance(DEFAULTS[key], bool):
            value = bool(value)
        if value in allowed:
            result[key] = value
    return result


def save_settings(settings: dict):
    path = settings_path()
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            json.dumps(settings, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
    except Exception:
        pass
