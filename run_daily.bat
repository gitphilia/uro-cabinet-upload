@echo off
chcp 65001 >NUL
cd /d "%~dp0"
set PY=python
py -V:3.13-32 -c "1" >NUL 2>&1 && set PY=py -V:3.13-32
%PY% cabinet_upload.py --real --days 14 --stop-at 13:55 --organize
