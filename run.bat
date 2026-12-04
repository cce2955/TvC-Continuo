@echo off
setlocal EnableExtensions

rem === Resolve paths ===
set "ROOT=%~dp0"

rem venv python
set "PYEXE=%ROOT%.venv\Scripts\python.exe"

rem app
set "APPDIR=%ROOT%tdp-modules"
set "MAIN=%APPDIR%\main.py"

rem -------------------------------------------------
rem Check for the project virtual environment.
rem -------------------------------------------------
if exist "%PYEXE%" goto HAVE_VENV

echo [run.bat] Python virtual environment not found at:
echo   "%PYEXE%"
echo Follow "how to install.txt" to create it and install dependencies.
set "ERR=1"
goto END

:HAVE_VENV

rem -------------------------------------------------
rem Step 2: check main.py exists
rem -------------------------------------------------
if exist "%MAIN%" goto RUN_APP

echo [run.bat] ERROR: Can't find main.py at:
echo   "%MAIN%"
set "ERR=1"
goto END

:RUN_APP
pushd "%APPDIR%"
set "PYTHONPATH=%APPDIR%"
set "PYTHONUTF8=1"

echo [run.bat] Using interpreter:
"%PYEXE%" -c "import sys; print(sys.executable)"
echo [run.bat] Import check:
"%PYEXE%" -c "import pygame,sys; print('pygame', pygame.__version__)"

echo.
"%PYEXE%" "%MAIN%" %*
set "ERR=%ERRORLEVEL%"

popd

:END
if not defined ERR set "ERR=0"
endlocal & exit /b %ERR%
