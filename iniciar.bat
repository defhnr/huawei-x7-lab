@echo off
setlocal
cd /d "%~dp0"
set "UV_CACHE_DIR=%CD%\.cache"
if exist ".venv\Scripts\python.exe" goto dependencias
where uv >nul 2>nul
if errorlevel 1 goto sem_uv
uv venv --python 3.12 ".venv" || goto erro

:dependencias
".venv\Scripts\python.exe" -c "import sys; sys.exit(0 if sys.version_info >= (3, 11) else 1)" >nul 2>nul
if errorlevel 1 (
  echo O ambiente .venv precisa de Python 3.11 ou superior.
  echo Preserve a pasta data antes de ajustar seu ambiente Python.
  goto erro
)
".venv\Scripts\python.exe" -c "import asyncssh" >nul 2>nul
if errorlevel 1 (
  where uv >nul 2>nul
  if errorlevel 1 goto sem_uv
  uv pip install --python ".venv\Scripts\python.exe" -r pyproject.toml || goto erro
)
".venv\Scripts\python.exe" -m lab %*
if not errorlevel 1 exit /b 0
goto erro

:sem_uv
echo O comando uv nao foi encontrado.
echo Instale pelo site https://docs.astral.sh/uv/getting-started/installation/
echo Depois, reabra este arquivo. Nenhum dado da aula foi apagado.

:erro
pause
exit /b 1
