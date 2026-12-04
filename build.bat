@echo off
setlocal
cd /d "%~dp0"

echo ==========================================
echo Build YouTube Downloader Pro - gerando .exe
echo ==========================================
echo.

set "PYTHON=python"
if exist ".venv\Scripts\python.exe" set "PYTHON=.venv\Scripts\python.exe"

REM Dependencias
"%PYTHON%" -c "import PyInstaller" 2>nul
if errorlevel 1 (
    echo Instalando PyInstaller...
    "%PYTHON%" -m pip install pyinstaller
)
"%PYTHON%" -c "import yt_dlp" 2>nul
if errorlevel 1 (
    echo Instalando yt-dlp...
    "%PYTHON%" -m pip install yt-dlp
)
"%PYTHON%" -c "import PySide6" 2>nul
if errorlevel 1 (
    echo Instalando PySide6...
    "%PYTHON%" -m pip install PySide6
)

if not exist "YouTube_Downloader_Pro.spec" (
    echo ERRO: YouTube_Downloader_Pro.spec nao encontrado.
    pause
    exit /b 1
)

echo.
echo Limpando builds anteriores...
if exist build rmdir /s /q build
if exist "dist\YouTube_Downloader_Pro.exe" del /q "dist\YouTube_Downloader_Pro.exe"

echo.
echo Gerando executavel...
"%PYTHON%" -m PyInstaller --clean --noconfirm YouTube_Downloader_Pro.spec

if errorlevel 1 (
    echo.
    echo ERRO ao gerar o executavel!
    pause
    exit /b 1
)

echo.
echo ==========================================
echo Build concluido!
echo Executavel em: dist\YouTube_Downloader_Pro.exe
echo ==========================================
pause
