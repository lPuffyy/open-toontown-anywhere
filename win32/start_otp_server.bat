@echo off
title Open Toontown - OTP Server
cd /d "%~dp0..\otpgo"
bin\otpgo_windows_amd64.exe config\otp.yml
pause
