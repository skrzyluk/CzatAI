@echo off
rem CzatAI - uruchomienie aplikacji (serwer na 127.0.0.1:8000 + okno CzatAI albo przegladarka)
cd /d "%~dp0"
title CzatAI
if not exist ".venv\Scripts\python.exe" (
    echo CzatAI nie jest jeszcze zainstalowany: brak srodowiska .venv. Instrukcja instalacji: README.md
    pause
    exit /b 1
)
".venv\Scripts\python.exe" app.py %*
if errorlevel 1 pause
