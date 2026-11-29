@echo off
rem Open the election map site (single self-contained file, no server needed). ASCII only on purpose:
rem cmd reads .bat files in the system ANSI code page, so Chinese text inside breaks.
if not exist "%~dp0site\index.html" (
  echo site\index.html not found. Run: python src\build_site.py
  pause
  exit /b 1
)
start "" "%~dp0site\index.html"
