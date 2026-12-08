@echo off
title DJ Link Remote
cd /d "%~dp0"
python bridge.py
if errorlevel 1 (
  echo.
  echo No se pudo iniciar DJ Link Remote.
  echo Comprueba que Python y las dependencias estan instalados.
  pause
)
