@echo off
setlocal
set "SCRIPT_DIR=%~dp0"
for %%I in ("%SCRIPT_DIR%..") do set "ROOT_DIR=%%~fI"
set "PYTHONPATH=%ROOT_DIR%;%PYTHONPATH%"
set "PYTHONIOENCODING=utf-8"
python -m pubkit %*
exit /b %ERRORLEVEL%
