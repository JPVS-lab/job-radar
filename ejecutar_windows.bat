@echo off
REM Job Radar - ejecucion diaria en Windows
REM Tus datos van en credenciales.bat (NO se sube a GitHub). Crealo con estas dos lineas:
REM   set GMAIL_USER=tu_correo@gmail.com
REM   set GMAIL_APP_PASSWORD=tu_contrasena_de_aplicacion
cd /d "%~dp0"
if exist credenciales.bat call credenciales.bat
python job_radar.py --email
start "" "%~dp0reports\latest.html"
