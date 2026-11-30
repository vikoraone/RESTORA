@echo off
setlocal
if not exist D:\RESTORA mkdir D:\RESTORA
robocopy "%~dp0.." "D:\RESTORA" /E /XD .git .venv __pycache__ /XF .env
if errorlevel 8 exit /b %errorlevel%
cd /d D:\RESTORA
if not exist .env copy .env.example .env
echo Configure D:\RESTORA\.env with a unique SECRET_KEY, a PostgreSQL 16 DATABASE_URL using localhost, and your database password.
notepad .env
pause
if not exist .venv py -3.12 -m venv .venv
call .venv\Scripts\activate.bat
python -m pip install --upgrade pip
pip install -r requirements.txt
python manage.py migrate
python manage.py createsuperuser
python -m uvicorn restora.asgi:application --host 0.0.0.0 --port 8000
