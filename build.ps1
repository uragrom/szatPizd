$ErrorActionPreference = "Stop"

$root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $root

if (!(Test-Path ".\\vendor\\ffmpeg\\ffmpeg.exe")) {
  throw "Не найден .\\vendor\\ffmpeg\\ffmpeg.exe (положите FFmpeg как описано в README)."
}
if (!(Test-Path ".\\vendor\\ffmpeg\\ffprobe.exe")) {
  throw "Не найден .\\vendor\\ffmpeg\\ffprobe.exe (положите FFprobe как описано в README)."
}

python -m PyInstaller `
  --noconfirm `
  --clean `
  --name "VideoCompressor" `
  --windowed `
  --onedir `
  --add-binary "vendor\\ffmpeg\\ffmpeg.exe;." `
  --add-binary "vendor\\ffmpeg\\ffprobe.exe;." `
  app.py

Write-Host "Готово: dist\\VideoCompressor\\VideoCompressor.exe"

