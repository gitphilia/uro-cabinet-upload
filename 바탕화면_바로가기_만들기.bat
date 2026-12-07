@echo off
powershell -NoProfile -ExecutionPolicy Bypass -Command "$d=[Environment]::GetFolderPath('Desktop'); $s=(New-Object -ComObject WScript.Shell).CreateShortcut((Join-Path $d '의사랑 Cabinet 업로드.lnk')); $s.TargetPath='%~dp00_메뉴.bat'; $s.WorkingDirectory='%~dp0'; $s.IconLocation='D:\ysr2000\exe\fwchart.exe,0'; $s.Save(); Write-Host ('바탕화면에 만들었습니다: ' + (Join-Path $d '의사랑 Cabinet 업로드.lnk'))"
pause
