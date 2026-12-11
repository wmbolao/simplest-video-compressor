# Build a single-file executable with PyInstaller.
# Output: dist\VisualLosslessCompress.exe
$ErrorActionPreference = "Stop"

python -m PyInstaller --noconfirm --onefile --windowed `
  --name "视觉无损压缩" --icon logo.ico `
  --distpath dist --workpath build --specpath . app.py

Write-Host ""
Write-Host "Done: dist\视觉无损压缩.exe" -ForegroundColor Green
Write-Host "Remember to put ffmpeg.exe / ffprobe.exe into the 'bin' folder next to the exe."
