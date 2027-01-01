@echo off
title OptiOS Gaming - Arreglo de teclado y raton
echo ==============================================
echo     OPTIOS GAMING - CONFIGURACION DE ENTRADA
echo ==============================================
echo.
echo Desactivando aceleracion del puntero...
reg add "HKCU\Control Panel\Mouse" /v MouseSpeed /t REG_SZ /d 0 /f
reg add "HKCU\Control Panel\Mouse" /v MouseThreshold1 /t REG_SZ /d 0 /f
reg add "HKCU\Control Panel\Mouse" /v MouseThreshold2 /t REG_SZ /d 0 /f
echo Estableciendo velocidad normal del puntero...
reg add "HKCU\Control Panel\Mouse" /v MouseSensitivity /t REG_SZ /d 10 /f
echo Activando el plan de energia de alto rendimiento...
powercfg /setactive SCHEME_MIN
echo Actualizando los parametros de usuario...
RUNDLL32.EXE USER32.DLL,UpdatePerUserSystemParameters
echo.
echo Configuracion aplicada al usuario actual.
echo Si el puntero aun se siente raro, abre Panel de control ^> Mouse
echo y deja la velocidad en la posicion central (6 de 11).
echo.
pause
