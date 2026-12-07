@echo off
chcp 65001 >NUL
net session >NUL 2>&1
if %errorlevel% neq 0 (
  echo [!] 우클릭 - 관리자 권한으로 실행 하세요.
  pause
  exit /b
)
cd /d "%~dp0"
set PY=python
py -V:3.13-32 -c "1" >NUL 2>&1 && set PY=py -V:3.13-32
set /p SINCE=시작날짜(예 20261101, 그냥 엔터=오늘): 
if "%SINCE%"=="" (%PY% cabinet_upload.py --list) else (%PY% cabinet_upload.py --list --since %SINCE%)
pause
