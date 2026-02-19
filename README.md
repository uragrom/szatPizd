# Video Toolkit (Python + Tkinter + FFmpeg)

Десктоп-приложение для Windows для работы с видео:

- сжатие (кодек H.264/H.265, CRF/битрейт, пресеты качества)
- изменение разрешения и FPS
- настройка аудио (AAC/copy/none, битрейт)
- `faststart` для MP4
- разрезание видео на части **после сжатия** или **без повторного сжатия** (по времени и по размеру)

## Быстрый старт (запуск из исходников)

1) Установите Python 3.10+.

2) Положите FFmpeg в папку:

- `vendor/ffmpeg/ffmpeg.exe`
- `vendor/ffmpeg/ffprobe.exe`

Где взять: скачайте официальный Windows build FFmpeg (например, с gyan.dev или BtbN), и возьмите оттуда `bin/ffmpeg.exe` и `bin/ffprobe.exe`.

3) Запуск (из корня репозитория):

```powershell
python app.py
```

## Сборка в .exe (PyInstaller)

1) Установите зависимости:

```powershell
python -m pip install -r requirements.txt
```

2) Убедитесь, что файлы существуют:

- `vendor/ffmpeg/ffmpeg.exe`
- `vendor/ffmpeg/ffprobe.exe`

3) Сборка (onedir, без консоли):

```powershell
powershell -ExecutionPolicy Bypass -File .\\build.ps1
```

4) Готовое приложение будет в:

- `dist\\VideoCompressor\\VideoCompressor.exe`

FFmpeg бинарники будут скопированы **рядом с exe**, поэтому приложение сможет найти их автоматически.

## Структура проекта

- `app.py` — точка входа, запуск GUI.
- `ui/` — интерфейс на Tkinter (`main_window.py`).
- `core/` — логика:
  - `ffmpeg_runner.py` — запуск FFmpeg/FFprobe с прогрессом и отменой;
  - `encode.py` — генерация аргументов FFmpeg для сжатия;
  - `splitter.py` — разрезание видео по времени/размеру без перекодирования;
  - `presets.py` — пресеты качества, разрешений и аудио;
  - `jobs.py` — модель задания.
- `vendor/ffmpeg/` — место для `ffmpeg.exe` и `ffprobe.exe` (не обязаны храниться в Git).
- `build.ps1` — сборка в `.exe` через PyInstaller.
- `requirements.txt` — зависимости.
- `LICENSE` — лицензия (MIT).

## Статус

Проект готов к использованию и публикации на GitHub.  
Pull Request’ы с улучшениями UI/UX, новыми режимами (обрезка по времени, извлечение аудио и т.п.) приветствуются.

