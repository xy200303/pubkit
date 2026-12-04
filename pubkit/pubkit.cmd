@echo off
setlocal
set "SCRIPT_DIR=%~dp0"
for %%I in ("%SCRIPT_DIR%..") do set "ROOT_DIR=%%~fI"
if not defined PUBKIT_WORKSPACE set "PUBKIT_WORKSPACE=%ROOT_DIR%"
set "PYTHONIOENCODING=utf-8"

if exist "%SCRIPT_DIR%.venv\Lib\site-packages" (
    set "PYTHONPATH=%SCRIPT_DIR%src;%SCRIPT_DIR%.venv\Lib\site-packages;%PYTHONPATH%"
) else (
    set "PYTHONPATH=%SCRIPT_DIR%src;%PYTHONPATH%"
)

if exist "%SCRIPT_DIR%.venv\Scripts\python.exe" (
    "%SCRIPT_DIR%.venv\Scripts\python.exe" -m pubkit %*
) else (
    python -m pubkit %*
)
exit /b %ERRORLEVEL%
