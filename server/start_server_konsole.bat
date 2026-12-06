@echo off
cd /d "%~dp0"
title PS3Stream-Server
.venv\Scripts\python.exe ps3stream_server.py -v %*
pause
