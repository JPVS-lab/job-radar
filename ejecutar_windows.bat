@echo off
REM Job Radar - complemento en tu PC: Indeed y SERVIR (bloquean a GitHub). LinkedIn llega por alertas de correo.
REM Lo demas ya te llega por el correo diario de GitHub, asi que aqui no se repite.
REM Tus datos van en credenciales.bat (NO se sube a GitHub). Crealo con estas dos lineas:
REM   set GMAIL_USER=tu_correo@gmail.com
REM   set GMAIL_APP_PASSWORD=tu_contrasena_de_aplicacion
cd /d "%~dp0"
if exist credenciales.bat call credenciales.bat
python job_radar.py --email --only indeed,servir
start "" "%~dp0reports\latest.html"
