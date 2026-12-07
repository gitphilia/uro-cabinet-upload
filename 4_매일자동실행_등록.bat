@echo off
chcp 65001 >NUL
net session >NUL 2>&1
if %errorlevel% neq 0 (
  echo [!] 우클릭 - 관리자 권한으로 실행 하세요.
  pause
  exit /b
)
schtasks /Create /TN "Mediraum Cabinet 자동업로드" /TR "\"%~dp0run_daily.bat\"" /SC DAILY /ST 13:05 /RL HIGHEST /IT /F
echo.
echo 등록 확인:
schtasks /Query /TN "Mediraum Cabinet 자동업로드" /V /FO LIST | findstr /i "작업 이름 다음 실행 상태 Task Next Status"
echo.
echo 매일 13:05 실행, 13:55 이후에는 새 환자를 시작하지 않습니다.
echo 지우려면: schtasks /Delete /TN "Mediraum Cabinet 자동업로드" /F
pause
