@echo off
REM ==============================================================================
REM OpenGrader Windows Launcher
REM ==============================================================================
cd /d "%~dp0"

where uv >nul 2>&1
if %ERRORLEVEL%==0 (
  uv run grade.py %*
  goto :done
)

where py >nul 2>&1
if %ERRORLEVEL%==0 (
  py -3 grade.py %*
  goto :done
)

where python >nul 2>&1
if %ERRORLEVEL%==0 (
  python grade.py %*
  goto :done
)

echo.
echo [ERROR] Python 3.9+ or uv not found on PATH.
echo Please download and install Python from: https://www.python.org/downloads/
echo (Make sure to check "Add Python to PATH" during installation)
echo Or install uv from: https://github.com/astral-sh/uv
pause
exit /b 1

:done
if errorlevel 1 (
  echo.
  pause
)
