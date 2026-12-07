@echo off
net session >nul 2>&1 || (powershell -Command "Start-Process '%~f0' -Verb RunAs" & exit /b)
echo [서버 PC 192.168.0.100 에서 실행] cabread 계정 비밀번호 변경
echo 새 비밀번호를 두 번 입력하세요 (입력해도 화면에 안 보이는 게 정상)
echo.
net user cabread *
if errorlevel 1 (echo 변경 실패 & pause & exit /b)
net user cabread | findstr /i "암호 Password 활성 active"
echo.
echo 완료. 이제 진료실 PC에서 8_서버접속등록.bat 을 실행해 새 비밀번호를 등록하세요.
pause
