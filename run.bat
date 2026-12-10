@echo off
rem Windows (cmd or double-click): find Python 3 and hand over to launch.py.
cd /d "%~dp0"
where py >nul 2>nul && (py -3 launch.py %* & goto :eof)
where python >nul 2>nul && (python launch.py %* & goto :eof)
echo Python 3.9 or newer is needed: https://www.python.org/downloads/
pause
