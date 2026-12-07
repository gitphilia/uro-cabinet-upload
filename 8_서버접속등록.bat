@echo off
echo ===== 서버 Cabinet 접속 정보 등록 (한 번만) =====
echo 서버 공유폴더 계정 cabread 의 비밀번호를 입력하세요. (입력해도 화면에 안 보입니다)
cmdkey /add:192.168.0.100 /user:SERVER-PC-NAME\cabread /pass
echo.
echo 접속 확인 중...
dir "\\192.168.0.100\CABFile" >NUL 2>&1 && (echo [성공] 서버 Cabinet 폴더에 접속됩니다.) || (echo [실패] 접속 안 됨 - 비밀번호 또는 서버 전원/공유 설정을 확인하세요.)
dir "\\192.168.0.8\Uroflow" >NUL 2>&1 && (echo [성공] 우로플로우 PC 폴더에 접속됩니다.) || (echo [참고] 우로플로우 PC 접속 안 됨 - PC가 꺼져 있으면 정상입니다.)
pause
