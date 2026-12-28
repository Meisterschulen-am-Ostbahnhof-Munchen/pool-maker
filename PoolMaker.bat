@echo off
setlocal
rem Richtet beim ersten Start die Python-Umgebung ein, danach startet nur noch das Programm.
rem First run: sets up the Python environment. After that it only starts the program.
set "VENV=%~dp0.venv"
if not exist "%VENV%\Scripts\pythonw.exe" goto setup
fc /b "%~dp0requirements.txt" "%VENV%\installed.txt" >nul 2>nul && goto start

:setup
echo Pool Maker wird eingerichtet, das dauert einen Moment ...
echo Setting up Pool Maker, this takes a moment ...
echo.
if exist "%VENV%\Scripts\python.exe" goto packages
set "PY="
set "CHECK=import sys; sys.exit(sys.version_info < (3, 11))"
py -3 -c "%CHECK%" >nul 2>nul && set "PY=py -3"
if not defined PY python -c "%CHECK%" >nul 2>nul && set "PY=python"
if not defined PY goto nopython
%PY% -m venv "%VENV%" || goto failed

:packages
"%VENV%\Scripts\python.exe" -m pip install --disable-pip-version-check -r "%~dp0requirements.txt" || goto failed
copy /y "%~dp0requirements.txt" "%VENV%\installed.txt" >nul

:start
set "PYTHONPATH=%~dp0"
start "" "%VENV%\Scripts\pythonw.exe" -m poolmaker.gui %*
exit /b 0

:nopython
echo Es fehlt Python 3.11 oder neuer: https://www.python.org/downloads/
echo Python 3.11 or newer is required: https://www.python.org/downloads/
pause
exit /b 1

:failed
echo.
echo Einrichten fehlgeschlagen, siehe oben. Internet pruefen, den Ordner .venv loeschen und neu starten.
echo Setup failed, see above. Check the internet connection, delete the .venv folder and start again.
pause
exit /b 1
