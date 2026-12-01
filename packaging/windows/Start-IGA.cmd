@echo off
setlocal
cd /d "%~dp0"
if exist ".venv\Scripts\iga-browser.exe" goto launch
py -3.12 -m venv ".venv" || goto failed
for %%F in (acemedia_iga_browser-*.whl) do (
  ".venv\Scripts\python.exe" -m pip install "%%F" || goto failed
)
if not exist ".venv\Scripts\iga-browser.exe" goto failed
:launch
start "" ".venv\Scripts\iga-browser.exe"
exit /b 0

:failed
echo IGA setup failed. Check that Python 3.12 x64 is installed and try again.
pause
exit /b 1
