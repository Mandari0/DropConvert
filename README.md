# DropConvert

**Drop it — get it converted.** A fast batch converter for video, audio and
images on Windows, with a minimal AirMirror-style interface.

*DropConvert is a local, drag-and-drop batch media converter for Windows.
Everything runs on your machine — nothing is uploaded anywhere.*

![DropConvert main window](docs/dropconvert-dark.png)

- Fully local: ffmpeg runs on your computer, files never leave it.
- Drag & drop, batch processing, a separate target format per file.
- Built-in editor: trim and crop video, trim audio, crop photos — with
  instant preview right in the window.
- Light and dark themes, English and Russian UI, optional activity log.
- Never overwrites: duplicate names get a `(1)` suffix.
- Quality is always high — there is no quality switch to worry about.

## Download

Grab the latest installer from
[**Releases**](https://github.com/Mandari0/DropConvert/releases/latest):

- **`DropConvert-Setup-2.0.0.exe`** — per-user install, no admin rights and no
  Python required. Adds a Start Menu shortcut (desktop shortcut optional).
- **`DropConvert-2.0.0-portable.zip`** — unpack anywhere and run
  `DropConvert.exe`.

Both builds bundle ffmpeg, so they work offline.

## Quick start

1. Install DropConvert with the setup above — no Python needed. To run from
   source instead, clone the repository and start **`start.bat`**; the first
   launch downloads ffmpeg, Pillow and tkinterdnd2 into `vendor/`.
2. Drop files onto the big drop area, or click it and pick files.
3. Choose a target format for each file and press **Convert**.

Finished files appear next to the originals (or in the chosen folder).
Double-click a finished row to reveal the file in Explorer; double-click a
failed row to see the details.

The window opens in its most compact size and can be stretched to whatever
fits your screen. Shortcuts: **Ctrl+O** adds files, **Ctrl+Enter** starts or
cancels conversion, **Ctrl+,** opens Settings.

## Built-in editor

The pencil button on any file row opens the editor — one window at a time,
with every edit previewed right inside it.

![Trim and crop a video](docs/dropconvert-editor.png)

- **Video** — the monitor always shows the frame under the playhead. Click or
  drag along the filmstrip to scrub through the clip, drag the start and end
  handles to pick the fragment, and drag the frame on the monitor (its edges,
  corners or the whole box) to crop the picture itself. Aspect ratios: Free,
  Original, 1:1, 4:3, 3:2, 16:9. The cropped size updates while you drag.
  **Play** (or Space) previews the selected fragment at once — frames are
  decoded straight into the monitor, nothing is rendered to disk, and the
  sound of the fragment plays alongside. Arrow keys step one frame back and
  forward, **Reset** returns to the whole clip and the full frame.
- **Audio** — drag the start and end handles over the waveform. Start, length
  and end times update live; **Play** (or Space) plays the selected fragment.
- **Photos** — drag the crop frame or its edges, or pick a ready aspect ratio
  (Original, 1:1, 4:3, 3:2, 16:9). The size of the result updates while you
  drag.

![Crop a photo](docs/dropconvert-crop.png)

**Apply** attaches the edit to the file and queues it for conversion. Edited
files are named with a suffix, for example `clip (trimmed).mp4`,
`clip (cropped).mp4` or `clip (trimmed & cropped).mp4`, so the source file is
never changed. **Reset** returns to the whole file or the full frame. Closing
the editor without applying keeps the previous state.

## Features

- Batch processing: add many files or a whole folder at once.
- A separate target format per file; one destination folder per batch.
- Trim and crop video, trim audio or crop photos in the built-in editor,
  with an instant in-window preview.
- Two files convert in parallel.
- Per-file progress and speed, an overall counter, and cancel.
- Safe names: the source is never overwritten; a name clash produces
  `name (1).mp4`.
- Drag & drop, rounded cards, smooth hover animations and crisp vector
  icons on every button.
- Opens in its most compact size and stretches to any size you like.
- Light or dark theme — follow Windows automatically or pick one.
- English and Russian interface.
- Optional activity log, a chime when the batch is done, auto-close and
  sending sources to the Recycle Bin — all in Settings.

## Settings

The **Settings** button in the top-right corner (or Ctrl+,):

![Settings window](docs/dropconvert-settings.png)

**Appearance**

- **Theme** — System, Light or Dark.
- **Language** — System, English or Russian. Applied when you press **Save**.

**Workflow**

- **Show log** — history of added and converted files below the file list.
- **Open folder when finished** — open Explorer with the batch results.
- **Play a sound when finished** — a short chime once the whole batch is
  done, or a warning tone if something failed.
- **Close the window when finished** — quit the app when the batch finishes
  without errors.
- **Move sources to the Recycle Bin** — after a successful conversion the
  source file goes to the Recycle Bin, so nothing is lost for good.
- **Confirm before closing** — ask before quitting while a conversion is
  running.

Settings are stored in `%APPDATA%\DropConvert\settings.json` and restored on
the next launch. **Reset** restores the defaults.

## Supported formats

| Category | Formats |
|---|---|
| Video | MP4, MKV, MOV, WEBM, AVI, GIF |
| Audio | MP3, M4A, WAV, OGG, FLAC, OPUS, AAC |
| Images | PNG, JPG, WEBP, BMP, TIFF, ICO |

Video can be converted to audio, for example MP4 → MP3. Images only offer
image formats, audio only offers audio formats.

## Command line (optional)

```bat
python converter.py -f mp3 "video.mp4"
python converter.py -f webp -o "D:\Converted" *.png
python converter.py --check
```

Options: `-f/--format` target format, `-o/--output` destination folder,
`--overwrite` replace existing files, `-q/--quality` CLI quality (`high` by
default; the GUI always uses high).

## Requirements

- Windows 10/11.
- Python 3.10+ (only when running from source or building).
- ffmpeg, Pillow and tkinterdnd2 — `start.bat` or `setup.bat` installs them
  into the local `vendor/` folder.

## Building

The release build bundles Python, ffmpeg and all dependencies, so end users
need nothing installed.

```bat
python -m pip install pyinstaller
build.bat
```

`build.bat` produces a windowed `dist\DropConvert\DropConvert.exe` and, when
[Inno Setup 6](https://jrsoftware.org/isinfo.php) is available, the installer
`release\DropConvert-Setup-2.0.0.exe`.

## Project layout

```
converter.py        — application window and CLI
editor_window.py    — trim and crop editor
settings_window.py  — settings dialog
app_settings.py     — settings.json reading and writing
i18n.py             — UI strings (English / Russian)
ui_kit.py           — theme and AirMirror-style widgets
icons.py            — vector icons for buttons
widgets.py          — drop zone, file card, log, folder picker
ffmpeg_core.py      — ffmpeg discovery, probing, command building, conversion
converter.ico       — application icon
start.bat           — one-click launcher
setup.bat           — local dependency installer
DropConvert.spec    — PyInstaller build definition
installer.iss       — Inno Setup installer script
build.bat           — builds the portable app and installer
version_info.txt    — Windows version resource
vendor\             — ffmpeg, Pillow and tkinterdnd2 (created automatically)
```

## Troubleshooting

- Run `setup.bat` to re-download ffmpeg and the dependencies into `vendor/`.
- Check the environment with `python converter.py --check`.
- If a conversion fails, double-click the row to see the ffmpeg message.

## License

[MIT](LICENSE)
