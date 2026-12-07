@echo off
echo [진료실 PC 에서 실행 - 관리자 아님, 그냥 더블클릭] X: 드라이브 다시 연결
echo.
net use X: /delete /y >nul 2>&1
net use X: \\192.168.0.100\CABFile /persistent:yes
if errorlevel 1 (
  echo 연결 실패 - 서버 PC가 켜져 있는지 확인하고, 8_서버접속등록.bat 을 먼저 실행하세요.
  pause & exit /b
)
echo 랜카드 절전 끄기(관리자 권한 창이 뜨면 예)
powershell -Command "Start-Process powershell -Verb RunAs -ArgumentList '-Command','Get-NetAdapter -Physical | ForEach-Object { Disable-NetAdapterPowerManagement -Name $_.Name -ErrorAction SilentlyContinue }'"
echo.
echo 완료. 탐색기에서 X: 가 빨간 X로 보여도 한 번 열면 바로 붙습니다(윈도우 표시 문제).
pause
