@echo off
setlocal
title GameStream Center - Agente Windows 7
cd /d "%~dp0"
echo ==========================================
echo       GAMESTREAM CENTER - AGENTE
echo ==========================================
echo.
if "%GAMESTREAM_TOKEN%"=="" (
  echo ERROR: Configura GAMESTREAM_TOKEN en esta ventana.
  echo No escribas el token en un archivo publico.
  echo.
  set /p GAMESTREAM_TOKEN=Token privado:
)
if "%GAMESTREAM_SERVER%"=="" (
  set /p GAMESTREAM_SERVER=Direccion WSS del tunel (wss://.../stream/guest):
)
if "%GAMESTREAM_FFMPEG%"=="" set GAMESTREAM_FFMPEG=C:\ffmpeg\bin\ffmpeg.exe
if not exist "%GAMESTREAM_FFMPEG%" (
  echo ERROR: No se encontro FFmpeg en:
  echo %GAMESTREAM_FFMPEG%
  echo Instala una compilacion compatible con Windows 7 y configura GAMESTREAM_FFMPEG.
  pause
  exit /b 1
)
where py >nul 2>nul
if errorlevel 1 (
  echo ERROR: No se encontro el lanzador Python (py).
  echo Instala Python 3.8 x64 compatible con Windows 7 y marca Add Python to PATH.
  pause
  exit /b 1
)
py -3.8 -c "import websockets,psutil" >nul 2>nul
if errorlevel 1 (
  echo Instalando dependencias...
  py -3.8 -m pip install websockets==12.0 psutil==5.9.8
  if errorlevel 1 (
    echo ERROR instalando dependencias.
    pause
    exit /b 1
  )
)
if "%GAMESTREAM_SERVER%"=="" (
  echo ERROR: Falta la direccion WSS del agente.
  pause
  exit /b 1
)
echo.
echo Edita games.json para configurar el titulo y ejecutable de tu juego.
echo El agente solo inicia juegos incluidos en esa lista.
echo.
py -3.8 agent.py --server "%GAMESTREAM_SERVER%" --token "%GAMESTREAM_TOKEN%" --ffmpeg "%GAMESTREAM_FFMPEG%"
echo.
echo El agente termino. Revisa el mensaje anterior.
pause
