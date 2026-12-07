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
echo ************ 실제 업로드 ************
echo 의사랑 진료실 화면만 띄워두고, 실행 중에는 마우스/키보드를 건드리지 마세요.
set /p SINCE=시작날짜(예 20261101, 그냥 엔터=오늘): 
set /p OK=정말 실제로 올릴까요? (Y 입력): 
if /i not "%OK%"=="Y" exit /b
if "%SINCE%"=="" (%PY% cabinet_upload.py --real) else (%PY% cabinet_upload.py --real --since %SINCE%)
pause
