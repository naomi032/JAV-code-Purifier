@echo off
setlocal
rem Zero-install launcher for JAV Code Purifier on Windows.
if defined PYTHON (
  %PYTHON% "%~dp0run.py" %*
  exit /b %errorlevel%
)
where python >nul 2>nul
if %errorlevel%==0 (
  python "%~dp0run.py" %*
) else (
  py -3 "%~dp0run.py" %*
)
