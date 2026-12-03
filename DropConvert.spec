# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec for DropConvert (Windows, onedir build)."""

from pathlib import Path

ROOT = Path(SPECPATH)
VENDOR = ROOT / "vendor"

ffmpeg = next((VENDOR / "imageio_ffmpeg" / "binaries").glob("ffmpeg-win-*.exe"))

datas = [(str(ROOT / "converter.ico"), ".")]
binaries = [(str(ffmpeg), "bin")]
hiddenimports = []
hookspath = [str(VENDOR / "tkinterdnd2" / "__pyinstaller")]

a = Analysis(
    [str(ROOT / "converter.py")],
    pathex=[str(ROOT), str(VENDOR)],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=hookspath,
    hooksconfig={},
    runtime_hooks=[],
    excludes=["imageio_ffmpeg"],
    noarchive=False,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="DropConvert",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=str(ROOT / "converter.ico"),
    version=str(ROOT / "version_info.txt"),
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=True,
    upx_exclude=[],
    name="DropConvert",
)
