import os
import environ
from pathlib import Path
from django.core.exceptions import ImproperlyConfigured

# Build paths inside the project like this: BASE_DIR / 'subdir'.
BASE_DIR = Path(__file__).resolve().parent.parent

# Inicializa o django-environ
env = environ.Env(
    DEBUG=(bool, False)
)

# Lê o ficheiro .env localizado na raiz do projeto
environ.Env.read_env(os.path.join(BASE_DIR, '.env'))

# Configurações de Segurança lidas do .env
SECRET_KEY = env('SECRET_KEY')
DEBUG = env.bool('DEBUG', default=False)

ALLOWED_HOSTS = env.list('ALLOWED_HOSTS', default=['127.0.0.1', 'localhost'])
RENDER_EXTERNAL_HOSTNAME = env('RENDER_EXTERNAL_HOSTNAME', default='')
if RENDER_EXTERNAL_HOSTNAME and RENDER_EXTERNAL_HOSTNAME not in ALLOWED_HOSTS:
    ALLOWED_HOSTS.append(RENDER_EXTERNAL_HOSTNAME)


# Application definition

INSTALLED_APPS = [
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',

    # Third-party apps
    'rest_framework',
    'corsheaders',
    'django_filters',
    'drf_spectacular',

    # Minhas Apps
    'restaurante',
]

MIDDLEWARE = [
    'corsheaders.middleware.CorsMiddleware',
    'django.middleware.security.SecurityMiddleware',
    'restaurante.middleware.PrivateResponses',
    'whitenoise.middleware.WhiteNoiseMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
    'restaurante.middleware.LoginRateLimit',
]

ROOT_URLCONF = 'core.urls'

TEMPLATES = [
    {
        'BACKEND': 'django.template.backends.django.DjangoTemplates',
        'DIRS': [BASE_DIR / 'templates'],
        'APP_DIRS': True,
        'OPTIONS': {
            'context_processors': [
                'django.template.context_processors.request',
                'django.contrib.auth.context_processors.auth',
                'django.contrib.messages.context_processors.messages',
                'restaurante.context_processors.identidade_da_casa',
            ],
        },
    },
]

WSGI_APPLICATION = 'core.wsgi.application'
LOGIN_URL = '/entrar/'
LOGIN_REDIRECT_URL = '/painel/'
LOGOUT_REDIRECT_URL = '/'
LOGIN_RATE_LIMIT_WINDOW = env.int('LOGIN_RATE_LIMIT_WINDOW', default=300)
LOGIN_RATE_LIMIT_ACCOUNT = env.int('LOGIN_RATE_LIMIT_ACCOUNT', default=20)
LOGIN_RATE_LIMIT_IP = env.int('LOGIN_RATE_LIMIT_IP', default=100)
if min(LOGIN_RATE_LIMIT_WINDOW, LOGIN_RATE_LIMIT_ACCOUNT, LOGIN_RATE_LIMIT_IP) < 1:
    raise ImproperlyConfigured('Os limites de login devem ser inteiros positivos.')


# Database - Conexão via PostgreSQL usando a URL do .env
# Exemplo no .env: DATABASE_URL=postgres://postgres:senha@localhost:5432/mesa_facil
DATABASES = {'default': env.db('DATABASE_URL')}
DATABASES['default'].setdefault('OPTIONS', {})['connect_timeout'] = 3
if DATABASES['default']['ENGINE'] != 'django.db.backends.postgresql':
    raise ImproperlyConfigured('A aplicação exige PostgreSQL. SQLite só é permitido em core.test_settings.')


# Password validation
AUTH_PASSWORD_VALIDATORS = [
    {'NAME': 'django.contrib.auth.password_validation.UserAttributeSimilarityValidator'},
    {'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator'},
    {'NAME': 'django.contrib.auth.password_validation.CommonPasswordValidator'},
    {'NAME': 'django.contrib.auth.password_validation.NumericPasswordValidator'},
]


# Padrão Brasileiro (RNF13)
LANGUAGE_CODE = 'pt-br'
TIME_ZONE = 'America/Sao_Paulo'

USE_I18N = True
USE_TZ = True


# Static & Media files (Imagens dos produtos e QR Codes)
STATIC_URL = 'static/'
STATICFILES_DIRS = [BASE_DIR / 'static']
STATIC_ROOT = BASE_DIR / 'staticfiles'

MEDIA_URL = '/media/'
MEDIA_ROOT = Path(env('MEDIA_ROOT', default=str(BASE_DIR / 'media')))

# WhiteNoise para servir estáticos em produção
STORAGES = {
    'default': {'BACKEND': 'django.core.files.storage.FileSystemStorage'},
    'staticfiles': {
        'BACKEND': 'whitenoise.storage.CompressedManifestStaticFilesStorage',
    },
}

# Default primary key field type
DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'

CORS_ALLOW_ALL_ORIGINS = False
CORS_ALLOWED_ORIGINS = env.list('CORS_ALLOWED_ORIGINS', default=[])

# Django REST Framework
REST_FRAMEWORK = {
    'DEFAULT_PARSER_CLASSES': [
        'restaurante.security.SafeJSONParser',
        'rest_framework.parsers.FormParser',
        'rest_framework.parsers.MultiPartParser',
    ],
    'DEFAULT_SCHEMA_CLASS': 'drf_spectacular.openapi.AutoSchema',
    'DEFAULT_FILTER_BACKENDS': [
        'django_filters.rest_framework.DjangoFilterBackend',
        'rest_framework.filters.SearchFilter',
        'rest_framework.filters.OrderingFilter',
    ],
    'DEFAULT_PAGINATION_CLASS': 'rest_framework.pagination.PageNumberPagination',
    'PAGE_SIZE': 50,
    'DEFAULT_AUTHENTICATION_CLASSES': [
        'restaurante.security.CsrfSessionAuthentication',
    ],
    'DEFAULT_PERMISSION_CLASSES': [
        'rest_framework.permissions.AllowAny',
    ],
}

# drf-spectacular (Documentação da API — Swagger / OpenAPI)
SPECTACULAR_SETTINGS = {
    'TITLE': 'MesaFácil API',
    'DESCRIPTION': 'API REST do sistema MesaFácil — Pedidos por QR Code',
    'VERSION': '1.0.0',
    'SERVE_INCLUDE_SCHEMA': False,
    'LANGUAGE': 'pt-br',
}

CSRF_TRUSTED_ORIGINS = env.list('CSRF_TRUSTED_ORIGINS', default=[])
render_origin = f'https://{RENDER_EXTERNAL_HOSTNAME}' if RENDER_EXTERNAL_HOSTNAME else ''
if render_origin and render_origin not in CSRF_TRUSTED_ORIGINS:
    CSRF_TRUSTED_ORIGINS.append(render_origin)
PUBLIC_BASE_URL = env('PUBLIC_BASE_URL', default=render_origin or 'http://localhost:8000').rstrip('/')
SESSION_COOKIE_SECURE = not DEBUG
CSRF_COOKIE_SECURE = not DEBUG
SECURE_CONTENT_TYPE_NOSNIFF = True
X_FRAME_OPTIONS = 'DENY'
SECURE_SSL_REDIRECT = env.bool('SECURE_SSL_REDIRECT', default=not DEBUG)
SECURE_HSTS_SECONDS = env.int('SECURE_HSTS_SECONDS', default=0 if DEBUG else 3600)

if env.bool('RENDER', default=False):
    # Render termina o TLS no proxy; Django precisa reconhecer o HTTPS original.
    SECURE_PROXY_SSL_HEADER = ('HTTP_X_FORWARDED_PROTO', 'https')

LOGGING = {
    'version': 1,
    'disable_existing_loggers': False,
    'filters': {'private_tokens': {'()': 'restaurante.logging.PrivateTokenFilter'}},
    'handlers': {'safe_console': {'class': 'logging.StreamHandler', 'filters': ['private_tokens']}},
    'loggers': {
        'django': {'handlers': ['safe_console'], 'level': 'INFO', 'propagate': False},
        'django.server': {'handlers': ['safe_console'], 'level': 'INFO', 'propagate': False},
        'gunicorn.error': {'handlers': ['safe_console'], 'level': 'INFO', 'propagate': False},
    },
}

MP_ACCESS_TOKEN = env('MP_ACCESS_TOKEN', default='')
MP_WEBHOOK_SECRET = env('MP_WEBHOOK_SECRET', default='')
MP_COLLECTOR_ID = env('MP_COLLECTOR_ID', default='')
MP_PRODUCAO = env.bool('MP_PRODUCAO', default=False)
VAPID_PUBLIC_KEY = env('VAPID_PUBLIC_KEY', default='')
VAPID_PRIVATE_KEY = env('VAPID_PRIVATE_KEY', default='')
VAPID_SUBJECT = env('VAPID_SUBJECT', default='')
