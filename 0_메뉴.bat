@echo off
net session >NUL 2>&1
if %errorlevel% neq 0 (
  powershell -NoProfile -Command "Start-Process -FilePath '%~f0' -Verb RunAs"
  exit /b
)
cd /d "%~dp0"
mode con: cols=90 lines=40
set PY=python
py -V:3.13-32 -c "1" >NUL 2>&1 && set PY=py -V:3.13-32
%PY% menu.py
if errorlevel 1 pause
