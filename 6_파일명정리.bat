@echo off
chcp 65001 >NUL
cd /d "%~dp0"
set PY=python
py -V:3.13-32 -c "1" >NUL 2>&1 && set PY=py -V:3.13-32
echo ===== 과거 파일명 정리 (방광스캔/우로플로우 전체 연도) =====
%PY% fix_names.py
echo.
set /p OK=위 [수정] 목록대로 이름을 바꿀까요? (Y 입력): 
if /i not "%OK%"=="Y" ( echo 취소했습니다. & pause & exit /b )
%PY% fix_names.py --apply
pause
