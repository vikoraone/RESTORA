@echo off
cd /d D:\RESTORA
docker compose up --build -d
docker compose exec web python manage.py createsuperuser
