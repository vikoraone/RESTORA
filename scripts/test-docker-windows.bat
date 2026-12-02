@echo off
setlocal
cd /d "%~dp0.."

docker compose exec -T web python manage.py check
if errorlevel 1 exit /b %errorlevel%

docker compose exec -T web python manage.py makemigrations --check --dry-run
if errorlevel 1 exit /b %errorlevel%

docker compose exec -T web python manage.py test --verbosity 1
exit /b %errorlevel%
