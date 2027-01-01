@echo off
setlocal
rem Native desktop launcher for Code Purifier x MDCx (requires PyQt5).
rem It tries common Python installations and picks the first one with PyQt5.
if defined PYTHON (
  %PYTHON% "%~dp0run.py" gui %*
  exit /b %errorlevel%
)
for %%P in ("py -3.12" "py -3.13" "py -3.11" "python" "py -3") do (
  %%~P -c "import PyQt5" >nul 2>nul
  if not errorlevel 1 (
    %%~P "%~dp0run.py" gui %*
    exit /b %errorlevel%
  )
)
echo.
echo No Python interpreter with PyQt5 was found.
echo Install the desktop dependency for the Python you want to use, for example:
echo     py -3.12 -m pip install PyQt5
echo Or keep using the web UI: run.cmd
echo.
exit /b 1
