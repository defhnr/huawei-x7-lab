@echo off
setlocal
cd /d "%~dp0"
set "UV_CACHE_DIR=%CD%\.cache"
if not exist .venv\Scripts\python.exe (
  uv venv --python 3.14 || goto erro
)
.venv\Scripts\python -c "import asyncssh" 2>nul
if errorlevel 1 (
  uv pip install -r pyproject.toml || goto erro
)
.venv\Scripts\python -m lab
if not errorlevel 1 exit /b 0
:erro
pause
exit /b 1
