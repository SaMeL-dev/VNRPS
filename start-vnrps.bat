@echo off
title VNRPS Launcher
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0start-vnrps.ps1"
exit /b %ERRORLEVEL%
