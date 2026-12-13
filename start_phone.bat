@echo off
chcp 65001 >nul
cd /d "%~dp0"
if not exist .venv (
  echo Сначала один раз запустите start.bat и создайте учётную запись.
  pause
  exit /b 1
)
call .venv\Scripts\activate.bat
echo Режим "с телефона": приложение доступно в вашей домашней сети.
python run.py --lan
pause
