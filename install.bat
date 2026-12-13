@echo off
chcp 65001 >nul
setlocal EnableExtensions
title Загрузчик: Опционный терминал Bybit

set "REPO=https://github.com/mihaildobr2011-a11y/bybit-options-terminal"
set "APP=%LOCALAPPDATA%\BybitOptionsTerminal"
set "PYVER=3.12.8"
set "PYEXE=%LOCALAPPDATA%\Programs\Python\Python312\python.exe"

echo ============================================================
echo   Опционный терминал Bybit — установка и запуск
echo   Папка программы: %APP%
echo ============================================================
echo.

if not exist "%APP%" mkdir "%APP%"
cd /d "%APP%"

rem ---------- 1. Python ----------
set "PYL="
py -3.12 -c "import sys" >nul 2>&1 && set "PYL=py -3.12"
if not defined PYL py -3.11 -c "import sys" >nul 2>&1 && set "PYL=py -3.11"
if not defined PYL py -3.13 -c "import sys" >nul 2>&1 && set "PYL=py -3.13"
if not defined PYL py -3.10 -c "import sys" >nul 2>&1 && set "PYL=py -3.10"
if defined PYL goto :havepy
if exist "%PYEXE%" goto :havepy
echo [1/4] Python не найден — устанавливаю Python %PYVER% (только для этого пользователя)...
powershell -NoProfile -ExecutionPolicy Bypass -Command "$ProgressPreference='SilentlyContinue'; Invoke-WebRequest -UseBasicParsing 'https://www.python.org/ftp/python/%PYVER%/python-%PYVER%-amd64.exe' -OutFile '%TEMP%\python-setup.exe'"
if not exist "%TEMP%\python-setup.exe" goto :fail
"%TEMP%\python-setup.exe" /quiet InstallAllUsers=0 PrependPath=1 Include_launcher=1 Include_test=0
del "%TEMP%\python-setup.exe" >nul 2>&1
if not exist "%PYEXE%" goto :fail
:havepy
echo [1/4] Python готов.

rem ---------- 2. Скачиваем программу ----------
echo [2/4] Скачиваю программу с GitHub...
powershell -NoProfile -ExecutionPolicy Bypass -Command "$ProgressPreference='SilentlyContinue'; $a='%APP%'; Invoke-WebRequest -UseBasicParsing '%REPO%/archive/refs/heads/main.zip' -OutFile \"$a\src.zip\"; if (Test-Path \"$a\unz\") { Remove-Item -Recurse -Force \"$a\unz\" }; Expand-Archive -Force \"$a\src.zip\" \"$a\unz\"; if (Test-Path \"$a\src\") { Remove-Item -Recurse -Force \"$a\src\" }; Move-Item \"$a\unz\bybit-options-terminal-main\" \"$a\src\"; Remove-Item -Recurse -Force \"$a\unz\",\"$a\src.zip\""
if not exist "%APP%\src\app\main.py" goto :fail

rem ---------- 3. Библиотеки ----------
set "VPY=%APP%\venv\Scripts\python.exe"
if exist "%VPY%" goto :venvok
echo [3/4] Создаю окружение и ставлю библиотеки (первый раз 2-5 минут)...
if defined PYL (%PYL% -m venv "%APP%\venv") else ("%PYEXE%" -m venv "%APP%\venv")
if not exist "%VPY%" goto :fail
:venvok
echo [3/4] Проверяю библиотеки...
"%VPY%" -m pip install --upgrade pip -q
"%VPY%" -m pip install -r "%APP%\src\requirements.txt" -q || goto :fail

rem ---------- файл запуска и ярлык на рабочем столе ----------
> "%APP%\run.bat" echo @echo off
>> "%APP%\run.bat" echo chcp 65001 ^>nul
>> "%APP%\run.bat" echo title Опционный терминал Bybit — не закрывайте это окно, пока пользуетесь
>> "%APP%\run.bat" echo cd /d "%APP%\src"
>> "%APP%\run.bat" echo start "" /b powershell -NoProfile -WindowStyle Hidden -Command "Start-Sleep 8; Start-Process 'http://localhost:8502'"
>> "%APP%\run.bat" echo "%VPY%" -m streamlit run app\main.py --server.headless true --browser.gatherUsageStats false --server.port 8502
powershell -NoProfile -ExecutionPolicy Bypass -Command "$s=(New-Object -ComObject WScript.Shell).CreateShortcut([Environment]::GetFolderPath('Desktop')+'\Опционный терминал.lnk'); $s.TargetPath='%APP%\run.bat'; $s.WorkingDirectory='%APP%'; $s.Save()" >nul 2>&1

rem ---------- 4. Запуск ----------
echo [4/4] Запускаю! Через несколько секунд откроется браузер со страницей программы.
echo        Чтобы закрыть программу — закройте это окно.
echo        В следующий раз запускайте ярлык «Опционный терминал» на рабочем столе.
echo        Чтобы обновить программу — снова запустите этот загрузчик.
echo.
call "%APP%\run.bat"
goto :eof

:fail
echo.
echo ОШИБКА установки. Проверьте интернет и запустите загрузчик ещё раз.
echo Если не помогло — пришлите скриншот этого окна.
pause
exit /b 1
