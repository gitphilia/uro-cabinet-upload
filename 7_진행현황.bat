@echo off
chcp 65001 >NUL
cd /d "%~dp0"
set PY=python
py -V:3.13-32 -c "1" >NUL 2>&1 && set PY=py -V:3.13-32
echo ===== 월별 업로드 진행 현황 (서버 Cabinet 기준) =====
%PY% cabinet_upload.py --status --since 20240401
pause
