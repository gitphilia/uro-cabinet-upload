@echo off
chcp 65001 >NUL
net session >NUL 2>&1
if %errorlevel% neq 0 (
  echo [!] 우클릭 - 관리자 권한으로 실행 하세요.
  pause
  exit /b
)
cd /d "%~dp0"
echo 32비트 Python 3.13 설치 중...
py install 3.13-32
py -V:3.13-32 -m pip install --upgrade pip pywinauto pillow
py -V:3.13-32 -c "import struct,pywinauto;print('OK',struct.calcsize('P')*8,'bit')"
echo.
echo 위에 "OK 32 bit" 가 보이면 성공입니다.
pause
