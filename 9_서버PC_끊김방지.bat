@echo off
net session >nul 2>&1 || (powershell -Command "Start-Process '%~f0' -Verb RunAs" & exit /b)
echo [서버 PC 192.168.0.100 에서 실행] 공유 끊김 방지 설정
echo.
echo 1) 공유 유휴 끊기 끔
net config server /autodisconnect:-1
reg add HKLM\SYSTEM\CurrentControlSet\Services\LanmanServer\Parameters /v autodisconnect /t REG_DWORD /d 0xffffffff /f
echo 2) 절전/최대절전 끔 (전원 연결 시)
powercfg /change standby-timeout-ac 0
powercfg /change hibernate-timeout-ac 0
powercfg /hibernate off
echo 3) 랜카드 절전 끔
powershell -Command "Get-NetAdapter -Physical | ForEach-Object { Disable-NetAdapterPowerManagement -Name $_.Name -ErrorAction SilentlyContinue }; Get-NetAdapter -Physical | Format-Table Name,Status,LinkSpeed"
echo.
echo 완료. 서버 PC를 한 번 재부팅하면 확실합니다.
pause
