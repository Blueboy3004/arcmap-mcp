@echo off
setlocal
cd /d "%~dp0"
echo ==================================================
echo   ArcMap MCP - instalasi
echo ==================================================

set "PY="
where py >nul 2>nul && set "PY=py -3"
if not defined PY where python >nul 2>nul && set "PY=python"
if not defined PY goto :nopython

if not exist ".venv\Scripts\python.exe" (
  echo [1/4] Membuat virtual env .venv ...
  %PY% -m venv .venv || goto :err
) else (
  echo [1/4] .venv sudah ada
)

echo [2/4] Memasang paket Python ...
".venv\Scripts\python.exe" -m pip install --upgrade pip >nul
".venv\Scripts\python.exe" -m pip install -r requirements.txt || goto :err

echo [3/4] Membangun add-in ArcMap ...
".venv\Scripts\python.exe" addin\makeaddin.py || goto :err

echo [4/4] Membuka MCP Studio ...
start "" ".venv\Scripts\pythonw.exe" studio\mcp_studio.py

echo.
echo Selesai! Langkah berikut:
echo   1. Di MCP Studio klik "Sinkronkan yang dicentang".
echo   2. Tutup ArcMap, dobel klik addin\AI_Agent_MCP.esriaddin, pilih Install.
echo   3. Buka ArcMap, lalu muat ulang Claude / Codex / Antigravity.
echo.
pause
exit /b 0

:nopython
echo Python 3 tidak ditemukan. Pasang Python 3.10+ 64-bit dari python.org
echo dan centang "Add python.exe to PATH", lalu jalankan install.bat lagi.
pause
exit /b 1

:err
echo.
echo Instalasi gagal. Lihat pesan di atas.
pause
exit /b 1
