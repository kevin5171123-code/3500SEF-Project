@echo off
cd /d "%~dp0"
py -3 tests\run_full_suite.py --install
pause
