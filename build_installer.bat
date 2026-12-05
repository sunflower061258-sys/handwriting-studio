@echo off
setlocal EnableExtensions EnableDelayedExpansion
chcp 65001 >nul
cd /d "%~dp0"

set "ISCC_EXE="
if exist "%LOCALAPPDATA%\Programs\Inno Setup 6\ISCC.exe" (
    set "ISCC_EXE=%LOCALAPPDATA%\Programs\Inno Setup 6\ISCC.exe"
) else if exist "%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe" (
    set "ISCC_EXE=%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe"
) else if exist "%ProgramFiles%\Inno Setup 6\ISCC.exe" (
    set "ISCC_EXE=%ProgramFiles%\Inno Setup 6\ISCC.exe"
) else (
    for /f "delims=" %%I in ('where ISCC.exe 2^>nul') do (
        if not defined ISCC_EXE set "ISCC_EXE=%%I"
    )
)

if not defined ISCC_EXE (
    echo [ERROR] ISCC.exe not found. Please install Inno Setup 6.
    exit /b 1
)

echo [1/2] Building portable ZIP (logs -^> build.log)...
call build_release.bat > build.log 2>&1
if errorlevel 1 (
    echo [ERROR] Portable build failed. See build.log for details.
    exit /b 1
)

echo [2/2] Building Windows installer via Inno Setup 6 (logs -^> build.log)...
"%ISCC_EXE%" installer.iss >> build.log 2>&1
if errorlevel 1 (
    echo [ERROR] Inno Setup build failed. See build.log for details.
    exit /b 1
)

set "ZIP_PATH=release\HandwritingStudio_v2.4.1_Win64_Portable.zip"
set "EXE_PATH=release\HandwritingStudio_v2.4.1_Win64_Setup.exe"
if not exist "%ZIP_PATH%" (
    echo [ERROR] Missing expected output: %ZIP_PATH%
    exit /b 1
)
if not exist "%EXE_PATH%" (
    echo [ERROR] Missing expected output: %EXE_PATH%
    exit /b 1
)

set "PYTHON_EXE=python"
if exist ".venv\Scripts\python.exe" set "PYTHON_EXE=.venv\Scripts\python.exe"
"%PYTHON_EXE%" -c "import os; z=r'%ZIP_PATH%'; e=r'%EXE_PATH%'; print(f'Portable ZIP: {z} ({os.path.getsize(z)/1048576:.2f} MB)'); print(f'Setup EXE:    {e} ({os.path.getsize(e)/1048576:.2f} MB)')"
endlocal
