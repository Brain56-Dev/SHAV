@echo off
rem shav.cmd - shav launcher for Windows (beta 4.5.0)
setlocal
chcp 65001 >nul 2>nul
set "HERE=%~dp0"
if exist "%HERE%runtime\python.exe" goto embedded
where python >nul 2>nul
if not errorlevel 1 goto syspython
where py >nul 2>nul
if not errorlevel 1 goto pylauncher
echo shav: Python not found. Unpack the archive with runtime\ or install Python 3.8+.
exit /b 2
:embedded
"%HERE%runtime\python.exe" "%HERE%shav.py" %*
exit /b %errorlevel%
:syspython
python "%HERE%shav.py" %*
exit /b %errorlevel%
:pylauncher
py -3 "%HERE%shav.py" %*
exit /b %errorlevel%
