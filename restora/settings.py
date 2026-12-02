from pathlib import Path
import environ
BASE_DIR = Path(__file__).resolve().parent.parent
env = environ.Env(DEBUG=(bool, False))
environ.Env.read_env(BASE_DIR / '.env')
SECRET_KEY = env('SECRET_KEY', default='unsafe-dev-key-change-me')
DEBUG = env('DEBUG', default=False)
if not DEBUG and SECRET_KEY == 'unsafe-dev-key-change-me':
    raise RuntimeError('Set a unique SECRET_KEY in the environment before production startup.')
ALLOWED_HOSTS = env.list('ALLOWED_HOSTS', default=['localhost', '127.0.0.1'])
# Cloud container health probes connect through loopback even when public traffic
# is restricted to the deployment hostname. Keep these internal Host values valid.
for internal_host in ('localhost', '127.0.0.1'):
    if internal_host not in ALLOWED_HOSTS:
        ALLOWED_HOSTS.append(internal_host)
INSTALLED_APPS = ['django.contrib.admin','django.contrib.auth','django.contrib.contenttypes','django.contrib.sessions','django.contrib.messages','django.contrib.staticfiles','rest_framework','drf_spectacular','accounts','core','operations','finance']
MIDDLEWARE = ['django.middleware.security.SecurityMiddleware','whitenoise.middleware.WhiteNoiseMiddleware','django.contrib.sessions.middleware.SessionMiddleware','django.middleware.common.CommonMiddleware','django.middleware.csrf.CsrfViewMiddleware','django.contrib.auth.middleware.AuthenticationMiddleware','django.contrib.messages.middleware.MessageMiddleware','django.middleware.clickjacking.XFrameOptionsMiddleware']
ROOT_URLCONF = 'restora.urls'
TEMPLATES = [{'BACKEND':'django.template.backends.django.DjangoTemplates','DIRS':[BASE_DIR/'templates'],'APP_DIRS':True,'OPTIONS':{'context_processors':['django.template.context_processors.request','django.contrib.auth.context_processors.auth','django.contrib.messages.context_processors.messages']}}]
WSGI_APPLICATION = 'restora.wsgi.application'
ASGI_APPLICATION = 'restora.asgi.application'
REDIS_URL = env('REDIS_URL', default='')
CHANNEL_LAYERS = {'default': {'BACKEND': 'channels_redis.core.RedisChannelLayer','CONFIG': {'hosts': [REDIS_URL]}}} if REDIS_URL else {'default': {'BACKEND': 'channels.layers.InMemoryChannelLayer'}}
DATABASES = {'default': env.db('DATABASE_URL', default=f'sqlite:///{BASE_DIR / "dev.sqlite3"}')}
DATABASES['default']['CONN_MAX_AGE'] = env.int('DB_CONN_MAX_AGE', default=60)
AUTH_USER_MODEL = 'accounts.User'
AUTH_PASSWORD_VALIDATORS = [{'NAME':'django.contrib.auth.password_validation.UserAttributeSimilarityValidator'},{'NAME':'django.contrib.auth.password_validation.MinimumLengthValidator'},{'NAME':'django.contrib.auth.password_validation.CommonPasswordValidator'},{'NAME':'django.contrib.auth.password_validation.NumericPasswordValidator'}]
LANGUAGE_CODE='en-us'; TIME_ZONE='Asia/Kolkata'; USE_I18N=True; USE_TZ=True
STATIC_URL='static/'; STATIC_ROOT=BASE_DIR/'staticfiles'; STATICFILES_DIRS=[BASE_DIR/'static']; STORAGES={'staticfiles':{'BACKEND':'whitenoise.storage.CompressedManifestStaticFilesStorage'}}
DEFAULT_AUTO_FIELD='django.db.models.BigAutoField'
REST_FRAMEWORK={'DEFAULT_AUTHENTICATION_CLASSES':['rest_framework_simplejwt.authentication.JWTAuthentication','rest_framework.authentication.SessionAuthentication'],'DEFAULT_PERMISSION_CLASSES':['rest_framework.permissions.IsAuthenticated'],'DEFAULT_SCHEMA_CLASS':'drf_spectacular.openapi.AutoSchema'}
SPECTACULAR_SETTINGS={'TITLE':'RESTORA API','DESCRIPTION':'RESTORA hospitality management foundation API','VERSION':'1.0.0'}
CSRF_TRUSTED_ORIGINS=env.list('CSRF_TRUSTED_ORIGINS',default=[])
EMAIL_BACKEND=env('EMAIL_BACKEND',default='django.core.mail.backends.console.EmailBackend')
EMAIL_HOST=env('EMAIL_HOST',default='localhost')
EMAIL_PORT=env.int('EMAIL_PORT',default=25)
EMAIL_USE_TLS=env.bool('EMAIL_USE_TLS',default=False)
EMAIL_HOST_USER=env('EMAIL_HOST_USER',default='')
EMAIL_HOST_PASSWORD=env('EMAIL_HOST_PASSWORD',default='')
DEFAULT_FROM_EMAIL=env('DEFAULT_FROM_EMAIL',default='RESTORA <noreply@localhost>')
if not DEBUG:
 SECURE_PROXY_SSL_HEADER=('HTTP_X_FORWARDED_PROTO','https')
 SESSION_COOKIE_SECURE=True
 CSRF_COOKIE_SECURE=True
 SECURE_CONTENT_TYPE_NOSNIFF=True
 X_FRAME_OPTIONS='DENY'
 SECURE_SSL_REDIRECT=env.bool('SECURE_SSL_REDIRECT',default=False)
 SECURE_HSTS_SECONDS=env.int('SECURE_HSTS_SECONDS',default=31536000)
 SECURE_HSTS_INCLUDE_SUBDOMAINS=env.bool('SECURE_HSTS_INCLUDE_SUBDOMAINS',default=True)
 SECURE_HSTS_PRELOAD=env.bool('SECURE_HSTS_PRELOAD',default=False)
 CSRF_COOKIE_SAMESITE='Lax'
 SESSION_COOKIE_SAMESITE='Lax'
