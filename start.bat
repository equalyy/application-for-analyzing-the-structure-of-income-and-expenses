@echo off
setlocal
pushd "%~dp0" || (
    echo Could not open the Saldo folder.
    pause
    exit /b 1
)

for %%F in ("requirements.txt" "run.py" "saldo\__init__.py" "saldo\schema.sql" "examples\demo.csv") do (
    if not exist "%%~F" (
        echo Missing project file: %%~F
        goto incomplete
    )
)

set "SALDO_VENV=.venv\Scripts\python.exe"
set "SALDO_INSTALLED_PYTHON=%LOCALAPPDATA%\Programs\Python\Python313\python.exe"

call :check "%SALDO_VENV%"
if not errorlevel 1 goto dependencies
for %%V in (3.13 3.12 3.14 3) do (
    call :check py -%%V
    if not errorlevel 1 (
        py -%%V -m venv .venv || goto failed
        goto dependencies
    )
)
for %%P in (python.exe python3.exe "%SALDO_INSTALLED_PYTHON%") do (
    call :check %%P
    if not errorlevel 1 (
        %%P -m venv .venv || goto failed
        goto dependencies
    )
)

call :install_python
if errorlevel 1 goto failed
call :check "%SALDO_INSTALLED_PYTHON%"
if errorlevel 1 goto failed
"%SALDO_INSTALLED_PYTHON%" -m venv .venv || goto failed

:dependencies
"%SALDO_VENV%" -m pip --version >nul 2>nul
if errorlevel 1 "%SALDO_VENV%" -m ensurepip || goto failed
"%SALDO_VENV%" -m pip --disable-pip-version-check install --requirement requirements.txt || goto failed
"%SALDO_VENV%" -m pip --disable-pip-version-check check || goto failed
"%SALDO_VENV%" run.py --open
if errorlevel 1 goto failed
popd
exit /b 0

:check
%* -c "import sqlite3, sys, venv; sys.exit(sys.version_info < (3, 12))" >nul 2>nul
exit /b %errorlevel%

:install_python
rem Installer URLs and checksums from microsoft/winget-pkgs, Python.Python.3.13 version 3.13.17.
echo Installing Python 3.13.17 for the current Windows user...
set "SALDO_ARCH=%PROCESSOR_ARCHITECTURE%"
if defined PROCESSOR_ARCHITEW6432 set "SALDO_ARCH=%PROCESSOR_ARCHITEW6432%"
set "SALDO_SUFFIX="
set "SALDO_SHA=91CD5B0293162E11C5599F80DC5BD14658CF086C8234A3117B58CFCB93C4EFF3"
if /i "%SALDO_ARCH%"=="AMD64" (
    set "SALDO_SUFFIX=-amd64"
    set "SALDO_SHA=5DA012101BA2E17113A9A1CD901E9CE1441086F2B7ECB5DE06EC94163899A190"
)
if /i "%SALDO_ARCH%"=="ARM64" (
    set "SALDO_SUFFIX=-arm64"
    set "SALDO_SHA=3089A1977C32B26F5078E5A7D0285B7A861B8C96250C5DAC3B6AF59FBE9E9A75"
)
set "SALDO_INSTALLER=%TEMP%\saldo-python-%RANDOM%-%RANDOM%.exe"
curl.exe --fail --silent --show-error --location --proto "=https" --proto-redir "=https" --max-time 180 --output "%SALDO_INSTALLER%" "https://www.python.org/ftp/python/3.13.17/python-3.13.17%SALDO_SUFFIX%.exe"
if errorlevel 1 goto installer_failed
powershell.exe -NoProfile -NonInteractive -Command "$ErrorActionPreference = 'Stop'; if ((Get-FileHash -LiteralPath $env:SALDO_INSTALLER -Algorithm SHA256).Hash -ne $env:SALDO_SHA) { Write-Error 'Python installer: SHA256 mismatch' }"
if errorlevel 1 goto installer_failed
start "" /wait "%SALDO_INSTALLER%" /quiet InstallAllUsers=0 Include_pip=1 Include_launcher=0 Include_test=0 PrependPath=0 TargetDir="%LOCALAPPDATA%\Programs\Python\Python313"
set "SALDO_INSTALL_RESULT=%errorlevel%"
del /q "%SALDO_INSTALLER%" >nul 2>nul
exit /b %SALDO_INSTALL_RESULT%

:installer_failed
if exist "%SALDO_INSTALLER%" del /q "%SALDO_INSTALLER%" >nul 2>nul
exit /b 1

:incomplete
echo.
echo Extract the entire Saldo ZIP archive using Extract All.
echo Open the extracted Saldo folder and run start.bat there.
pause
popd
exit /b 1

:failed
echo.
echo Saldo could not start. See the error above. First setup requires internet access.
pause
popd
exit /b 1
