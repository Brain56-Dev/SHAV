@echo off
chcp 65001 >nul 2>nul
setlocal enabledelayedexpansion
set "ROOT=%~dp0"
set "SHAV=%ROOT%shav.cmd"
set "PY=%ROOT%runtime\python.exe"
set "REPORTS=%LOCALAPPDATA%\shav\reports"
set "EMPTY=0"

if not exist "%SHAV%" (
  echo Не найден shav.cmd рядом с этим файлом.
  pause
  exit /b 2
)
if not exist "%REPORTS%" mkdir "%REPORTS%" >nul 2>&1
if not exist "%PY%" set "PY="

if not "%~1"=="" (
  call :do_scan "%~1" ""
  goto end
)

:menu
cls
echo ============================================
echo   shav 4.5.0 - антивирус (Windows beta)
echo ============================================
echo   1. Сканировать папку (ввести путь)
echo   2. Сканировать Загрузки
echo   3. Сканировать Рабочий стол
echo   4. Проверить один файл
echo   5. Сканировать папку с карантином
echo   6. База сигнатур
echo   7. Плагины
echo   8. Карантин
echo   9. Диагностика и версия
echo   0. Выход
echo.
set "CH="
set /p "CH=Выбор: "
if not defined CH (
  set /a EMPTY+=1
  if !EMPTY! GEQ 3 goto end
  goto menu
)
set "EMPTY=0"
if "%CH%"=="1" goto ask_dir
if "%CH%"=="2" ( call :do_scan "%USERPROFILE%\Downloads" "" & goto menu )
if "%CH%"=="3" ( call :do_scan "%USERPROFILE%\Desktop" "" & goto menu )
if "%CH%"=="4" goto ask_file
if "%CH%"=="5" goto ask_dir_q
if "%CH%"=="6" goto menu_db
if "%CH%"=="7" goto menu_plugins
if "%CH%"=="8" goto menu_quar
if "%CH%"=="9" goto diag
if "%CH%"=="0" goto end
goto menu

:ask_dir
echo.
set "DIR="
set /p "DIR=Путь (Enter - Загрузки): "
if not defined DIR set "DIR=%USERPROFILE%\Downloads"
if not exist "%DIR%" (
  echo Папка не найдена: %DIR%
  pause >nul
  goto menu
)
call :do_scan "%DIR%" ""
goto menu

:ask_dir_q
echo.
echo Находки будут перемещены в карантин. Путь нужно указать явно.
set "DIR="
set /p "DIR=Путь: "
if not defined DIR (
  echo Путь не указан - возврат в меню.
  pause >nul
  goto menu
)
if not exist "%DIR%" (
  echo Папка не найдена: %DIR%
  pause >nul
  goto menu
)
call :do_scan "%DIR%" "--quarantine"
goto menu

:ask_file
echo.
set "FILE="
set /p "FILE=Файл для проверки: "
if not defined FILE goto menu
if not exist "%FILE%" (
  echo Файл не найден: %FILE%
  pause >nul
  goto menu
)
echo.
call "%SHAV%" check "%FILE%"
echo.
pause >nul
goto menu

:menu_db
cls
echo === База сигнатур ===
echo   1. Информация
echo   2. Проверить целостность
echo   3. Перевести в SQLite (текстовая база)
echo   4. Обновить из сети (нужен db_update_url)
echo   0. Назад
echo.
set "D="
set /p "D=Выбор: "
if "%D%"=="1" ( call "%SHAV%" db info & echo. & pause >nul & goto menu_db )
if "%D%"=="2" ( call "%SHAV%" db verify & echo. & pause >nul & goto menu_db )
if "%D%"=="3" ( call "%SHAV%" db migrate & echo. & pause >nul & goto menu_db )
if "%D%"=="4" ( call "%SHAV%" net update & echo. & pause >nul & goto menu_db )
goto menu

:menu_plugins
cls
echo === Плагины ===
echo   1. Все плагины
echo   2. Только журналы (тег log)
echo   3. Только уведомления (тег notify)
echo   4. Диагностика плагинов
echo   5. Создать заготовку плагина
echo   0. Назад
echo.
set "P="
set /p "P=Выбор: "
if "%P%"=="1" ( call "%SHAV%" plugin list & echo. & pause >nul & goto menu_plugins )
if "%P%"=="2" ( call "%SHAV%" plugin list --tags log & echo. & pause >nul & goto menu_plugins )
if "%P%"=="3" ( call "%SHAV%" plugin list --tags notify & echo. & pause >nul & goto menu_plugins )
if "%P%"=="4" ( call "%SHAV%" plugin doctor & echo. & pause >nul & goto menu_plugins )
if "%P%"=="5" goto new_plugin
goto menu

:new_plugin
echo.
set "PID="
set /p "PID=Идентификатор плагина (латиница, например my_hook): "
if not defined PID goto menu_plugins
call "%SHAV%" plugin new "%PID%"
echo.
pause >nul
goto menu_plugins

:menu_quar
cls
echo === Карантин ===
echo   1. Список объектов
echo   2. Вернуть все файлы на место
echo   3. Открыть папку карантина
echo   0. Назад
echo.
set "Q="
set /p "Q=Выбор: "
if "%Q%"=="1" ( call "%SHAV%" quarantine list & echo. & pause >nul & goto menu_quar )
if "%Q%"=="2" goto quar_restore
if "%Q%"=="3" goto open_quar
goto menu

:quar_restore
cls
echo Возвращаю файлы из карантина на исходные места...
call "%SHAV%" quarantine restore all
echo.
pause >nul
goto menu_quar

:open_quar
if not exist "%LOCALAPPDATA%\shav\state\quarantine" (
  echo Папка карантина ещё не создана.
  pause >nul
  goto menu_quar
)
start "" "%LOCALAPPDATA%\shav\state\quarantine"
goto menu_quar

:diag
cls
call "%SHAV%" version
echo.
call "%SHAV%" doctor
echo.
echo Каталоги плагинов:
call "%SHAV%" plugin path
echo.
pause >nul
goto menu

:do_scan
set "TARGET=%~1"
set "QFLAG=%~2"
set "STAMP=%DATE:~-4%%DATE:~3,2%%DATE:~0,2%-%TIME:~0,2%%TIME:~3,2%%TIME:~6,2%"
set "STAMP=%STAMP: =0%"
set "JSON=%REPORTS%\scan-%STAMP%.json"
echo.
echo Сканирую: %TARGET%
if defined QFLAG echo Режим: карантин включён.
call "%SHAV%" scan "%TARGET%" --json %QFLAG% > "%JSON%" 2> "%REPORTS%\last.err"
set "RC=%ERRORLEVEL%"
if exist "%REPORTS%\last.err" for %%A in ("%REPORTS%\last.err") do if %%~zA==0 del "%REPORTS%\last.err"
if not exist "%JSON%" (
  echo Не удалось выполнить скан.
  if exist "%REPORTS%\last.err" type "%REPORTS%\last.err"
  echo.
  pause >nul
  exit /b 1
)
if not defined PY goto scan_nosum
"%PY%" -c "import json,sys;d=json.load(open(sys.argv[1],encoding='utf-8'));print('Проверено файлов:',d.get('scanned',0),'  находок:',d.get('threats',0),'  карантин:',d.get('quarantined',0));f=d.get('findings') or [];[print('  ['+str(x.get('severity'))+'] '+str(x.get('name'))+' - '+str(x.get('path'))) for x in f[:15]];print('  ... ещё',len(f)-15,'в отчёте') if len(f)>15 else None" "%JSON%"
:scan_nosum
echo Отчёт: %JSON%
if "%RC%"=="0" echo Результат: находок нет.
if "%RC%"=="1" echo Результат: есть находки, смотрите список выше и отчёт.
if "%RC%"=="3" echo Результат: сработал порог --fail-on.
echo.
echo Нажмите любую клавишу, чтобы вернуться в меню.
pause >nul
exit /b 0

:end
endlocal
exit /b 0
