@echo off
setlocal EnableExtensions EnableDelayedExpansion
chcp 65001 >nul
cd /d "%~dp0"

echo ==================================================
echo   Handwriting Studio v2.4.1 - Windows Release Build
echo ==================================================

set "PYTHON_EXE="
if exist ".venv\Scripts\python.exe" (
    set "PYTHON_EXE=.venv\Scripts\python.exe"
) else (
    set "PYTHON_EXE=python"
)

echo [1/6] Checking Python and PyInstaller...
"%PYTHON_EXE%" -c "import sys; print('Python:', sys.executable, sys.version.split()[0])"
if errorlevel 1 (
    echo [ERROR] Python executable not found: %PYTHON_EXE%
    exit /b 1
)

"%PYTHON_EXE%" -m PyInstaller --version >nul 2>&1
if errorlevel 1 (
    echo [ERROR] PyInstaller is not installed in "%PYTHON_EXE%".
    echo Please install it first by running:
    echo   "%PYTHON_EXE%" -m pip install pyinstaller
    exit /b 1
)

echo [2/6] Checking application icon...
if not exist "assets\app_icon.ico" (
    echo Generating assets\app_icon.ico via assets\make_icon.py...
    "%PYTHON_EXE%" "assets\make_icon.py"
    if errorlevel 1 (
        echo [ERROR] Failed to generate assets\app_icon.ico
        exit /b 1
    )
)

echo [3/6] Cleaning previous build/dist output...
if exist "build\HandwritingStudio" rmdir /s /q "build\HandwritingStudio"
if exist "dist\HandwritingStudio" rmdir /s /q "dist\HandwritingStudio"

echo [4/6] Running PyInstaller (--onedir)...
"%PYTHON_EXE%" -m PyInstaller --clean --noconfirm HandwritingStudio.spec
if errorlevel 1 (
    echo [ERROR] PyInstaller build failed.
    exit /b 1
)

echo [5/6] Preparing clean portable user_data, templates, and guide...
set "DIST_APP=dist\HandwritingStudio"
if not exist "%DIST_APP%\HandwritingStudio.exe" (
    echo [ERROR] Missing expected executable: %DIST_APP%\HandwritingStudio.exe
    exit /b 1
)

if exist "assets\HandwritingStudio.exe.config" (
    copy /Y "assets\HandwritingStudio.exe.config" "%DIST_APP%\HandwritingStudio.exe.config" >nul
)

for %%D in ("user_data" "user_data\glyph_bank" "user_data\config" "user_data\output" "user_data\patches" "templates") do (
    if not exist "%DIST_APP%\%%~D" mkdir "%DIST_APP%\%%~D"
)

for %%F in ("sampling_template.pdf" "patch_template.pdf" "template_layout.json") do (
    if exist "%%~F" copy /Y "%%~F" "%DIST_APP%\templates\" >nul
)
if exist "sampling_template.pdf" copy /Y "sampling_template.pdf" "%DIST_APP%\sampling_template.pdf" >nul

if exist "README.md" (
    copy /Y "README.md" "%DIST_APP%\README.md" >nul
)
if exist "release\README.txt" (
    copy /Y "release\README.txt" "%DIST_APP%\README.txt" >nul
)

echo [6/6] Running privacy audit and creating release ZIP...
"%PYTHON_EXE%" -c "import fnmatch, os, sys; root=r'dist\HandwritingStudio'; bad_exact={'glyph_metrics.json','ink_profile.json','filled_template.pdf','app_state.json'}; bad_globs=['var_*.png','Homework_*.pdf','reference_style.*']; hits=[os.path.join(r,f) for r,_,fs in os.walk(root) for f in fs if f in bad_exact or any(fnmatch.fnmatch(f,p) for p in bad_globs)]; print('\n'.join(hits)) if hits else print('Privacy audit passed: 0 personal handwriting files in dist.'); sys.exit(1 if hits else 0)"
if errorlevel 1 (
    echo [ERROR] Privacy audit failed! Personal handwriting artifacts detected in %DIST_APP%.
    exit /b 1
)

if not exist "release" mkdir "release"
type nul > "%DIST_APP%\portable.flag"
set "ZIP_PATH=release\HandwritingStudio_v2.4.1_Win64_Portable.zip"
if exist "%ZIP_PATH%" del /f /q "%ZIP_PATH%"

powershell -NoProfile -ExecutionPolicy Bypass -Command "Compress-Archive -Path 'dist\HandwritingStudio' -DestinationPath '%ZIP_PATH%' -Force"
if errorlevel 1 (
    echo [ERROR] Failed to create %ZIP_PATH%
    exit /b 1
)

echo.
echo [SUCCESS] Build complete!
"%PYTHON_EXE%" -c "import os; p=r'%ZIP_PATH%'; d=r'%DIST_APP%'; files=[os.path.join(r,f) for r,_,fs in os.walk(d) for f in fs]; tot=sum(os.path.getsize(x) for x in files); print(f'Dist folder: {os.path.abspath(d)} ({len(files)} files, {tot/1048576:.2f} MB)'); print(f'Release ZIP: {os.path.abspath(p)} ({os.path.getsize(p)/1048576:.2f} MB)')"
endlocal
