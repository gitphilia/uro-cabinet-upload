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
echo ===== 밀린 파일 기간 업로드 =====
echo 한 달 단위: 202607 처럼 6자리 입력
echo 기간 지정: 20260701 20260731 처럼 시작 끝 8자리 두 개 입력
set /p R=기간: 
set A=
set B=
for /f "tokens=1,2" %%a in ("%R%") do (set A=%%a& set B=%%b)
if "%B%"=="" (set S=%A%01& set E=%A%31) else (set S=%A%& set E=%B%)
echo.
echo [1/2] %S% ~ %E% 목록 확인 (아직 안 올림)
%PY% cabinet_upload.py --list --since %S% --until %E%
echo.
set /p OK=위 목록대로 실제로 올릴까요? (Y 입력): 
if /i not "%OK%"=="Y" ( echo 취소했습니다. & pause & exit /b )
echo 의사랑 진료실 화면만 띄워두고, 실행 중에는 마우스/키보드를 건드리지 마세요.
%PY% cabinet_upload.py --real --since %S% --until %E%
pause
