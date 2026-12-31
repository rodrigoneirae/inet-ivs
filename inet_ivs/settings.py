
import os
from datetime import datetime
from pathlib import Path

from celery.schedules import crontab
from django.core.exceptions import ImproperlyConfigured
from dotenv import load_dotenv

# Build paths inside the project like this: BASE_DIR / 'subdir'.
BASE_DIR = Path(__file__).resolve().parent.parent

# Local development credentials do not override explicitly supplied variables.
if os.environ.get('DJANGO_DEBUG', 'true').lower() == 'true':
    load_dotenv(BASE_DIR / '.env.dev', override=False)


# Quick-start development settings - unsuitable for production
# See https://docs.djangoproject.com/en/6.1/howto/deployment/checklist/

# SECURITY WARNING: keep the secret key used in production secret!
DEBUG = os.environ.get('DJANGO_DEBUG', 'true').lower() == 'true'
SECRET_KEY = os.environ.get('DJANGO_SECRET_KEY')
INVENTARIO_APP_TOKEN = os.environ.get('INVENTARIO_APP_TOKEN', '').strip()
if not SECRET_KEY:
    if not DEBUG:
        raise ImproperlyConfigured('DJANGO_SECRET_KEY is required when DEBUG is false.')
    SECRET_KEY = 'django-insecure-local-development-only'

# SECURITY WARNING: don't run with debug turned on in production!
ALLOWED_HOSTS = [host.strip() for host in os.environ.get(
    'DJANGO_ALLOWED_HOSTS', 'localhost,127.0.0.1'
).split(',') if host.strip()]
CSRF_TRUSTED_ORIGINS = [origin.strip() for origin in os.environ.get(
    'DJANGO_CSRF_TRUSTED_ORIGINS', ''
).split(',') if origin.strip()]


# Application definition

INSTALLED_APPS = [
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',
    'channels',
    'modulo.acceso',
    'modulo.anymarket',
    'modulo.informat',
    'modulo.catalogo',
    'modulo.pedidos_inet',
    'modulo.inventario',
    'modulo.shopify',
    'modulo.dte_pdf',
]

MIDDLEWARE = [
    'django.middleware.security.SecurityMiddleware',
    'whitenoise.middleware.WhiteNoiseMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
]

ROOT_URLCONF = 'inet_ivs.urls'

TEMPLATES = [
    {
        'BACKEND': 'django.template.backends.django.DjangoTemplates',
        'DIRS': [BASE_DIR / 'templates']
        ,
        'APP_DIRS': True,
        'OPTIONS': {
            'context_processors': [
                'django.template.context_processors.request',
                'django.contrib.auth.context_processors.auth',
                'django.contrib.messages.context_processors.messages',
            ],
        },
    },
]

WSGI_APPLICATION = 'inet_ivs.wsgi.application'
ASGI_APPLICATION = 'inet_ivs.asgi.application'

CHANNEL_LAYERS = {
    'default': {
        'BACKEND': 'channels_redis.core.RedisChannelLayer',
        'CONFIG': {'hosts': [os.environ.get('REDIS_URL', 'redis://localhost:6379/0')]},
    },
}

CACHES = {
    'default': {'BACKEND': 'django.core.cache.backends.locmem.LocMemCache'},
    'api_rate_limit': {
        'BACKEND': 'django.core.cache.backends.redis.RedisCache',
        'LOCATION': os.environ.get('REDIS_URL', 'redis://localhost:6379/0'),
    },
    'informat_tokens': {
        'BACKEND': 'django.core.cache.backends.redis.RedisCache',
        'LOCATION': os.environ.get('REDIS_URL', 'redis://localhost:6379/0'),
    },
}
INFORMAT_REDIS_URL = os.environ.get('REDIS_URL', 'redis://localhost:6379/0')

CELERY_BROKER_URL = os.environ.get('CELERY_BROKER_URL', 'redis://localhost:6379/1')
CELERY_RESULT_BACKEND = os.environ.get('CELERY_RESULT_BACKEND', 'redis://localhost:6379/2')
CELERY_ACCEPT_CONTENT = ['json']
CELERY_TASK_SERIALIZER = 'json'
CELERY_RESULT_SERIALIZER = 'json'
CELERY_TIMEZONE = os.environ.get('CATALOGO_TIME_ZONE', 'America/Santiago')
CELERY_BROKER_CONNECTION_RETRY_ON_STARTUP = True
CELERY_WORKER_CONCURRENCY = int(os.environ.get('CELERY_WORKER_CONCURRENCY', '2'))
CELERY_BEAT_SCHEDULE = {
    'sincronizar-usuarios-ivs': {
        'task': 'modulo.acceso.tasks.sincronizar_usuarios_ivs',
        'schedule': 3600.0,
    },
    'sincronizar-maestro-catalogo': {
        'task': 'modulo.catalogo.tasks.sincronizar_maestro_catalogo',
        'schedule': crontab(hour=3, minute=0),
    },
    'sincronizar-imagenes-catalogo': {
        'task': 'modulo.catalogo.tasks.sincronizar_imagenes_catalogo',
        'schedule': crontab(hour=3, minute=30),
    },
}

DTE_PDF_SOURCE_DIR = os.environ.get('DTE_PDF_SOURCE_DIR', '').strip()
if DTE_PDF_SOURCE_DIR:
    CELERY_BEAT_SCHEDULE['indexar-dte-pdf-nc'] = {
        'task': 'modulo.dte_pdf.tasks.indexar_dte_pdf',
        'schedule': 3600.0,
    }
    CELERY_BEAT_SCHEDULE['indexar-dte-pdf-recientes'] = {
        'task': 'modulo.dte_pdf.tasks.indexar_dte_pdf_recientes',
        'schedule': 60.0,
    }

ANYMARKET_TOKEN = os.environ.get('ANYMARKET_TOKEN', '')
SHOPIFY_CREDENTIAL_KEY = os.environ.get('SHOPIFY_CREDENTIAL_KEY', '')
# Activación explícita: nunca enviar documentos reales solo por desplegar código.
PEDIDOS_INET_ENABLED = os.environ.get('PEDIDOS_INET_ENABLED', 'false').lower() == 'true'
PEDIDOS_INET_DOCUMENTOS_PERMITIDOS = {
    codigo.strip() for codigo in os.environ.get('PEDIDOS_INET_DOCUMENTOS_PERMITIDOS', '').split(',')
    if codigo.strip()
}
if PEDIDOS_INET_ENABLED:
    CELERY_BEAT_SCHEDULE['procesar-cola-pedidos-inet'] = {
        'task': 'modulo.pedidos_inet.tasks.procesar_pedidos_inet',
        'schedule': 60.0,
    }
INFORMAT_TOKEN_PRODUCTOS = os.environ.get('INFORMAT_TOKEN_PRODUCTOS', '')
try:
    INFORMAT_TOKEN_TTL = int(os.environ.get('INFORMAT_TOKEN_TTL', '86400'))
except ValueError as exc:
    raise ImproperlyConfigured('INFORMAT_TOKEN_TTL debe ser un entero entre 60 y 86400 segundos.') from exc
if not 60 <= INFORMAT_TOKEN_TTL <= 86400:
    raise ImproperlyConfigured('INFORMAT_TOKEN_TTL debe ser un entero entre 60 y 86400 segundos.')
try:
    INFORMAT_TIMEOUT = int(os.environ.get('INFORMAT_TIMEOUT', '15'))
except ValueError as exc:
    raise ImproperlyConfigured('INFORMAT_TIMEOUT debe ser un entero entre 1 y 120 segundos.') from exc
if not 1 <= INFORMAT_TIMEOUT <= 120:
    raise ImproperlyConfigured('INFORMAT_TIMEOUT debe ser un entero entre 1 y 120 segundos.')
# Excepción explícita a la regla de HTTPS: algunas instalaciones de Informat solo publican HTTP.
# Requiere la bandera y un host autorizado. Las credenciales de SSI y el token viajan sin cifrar,
# así que el tramo debe ser una red privada o un túnel cifrado.
INFORMAT_PERMITIR_HTTP = os.environ.get('INFORMAT_PERMITIR_HTTP', 'false').lower() == 'true'
INFORMAT_HTTP_HOSTS_PERMITIDOS = frozenset(
    host.strip().lower()
    for host in os.environ.get('INFORMAT_HTTP_HOSTS_PERMITIDOS', '').split(',')
    if host.strip()
)
URLTOKEN = os.environ.get('URLTOKEN', '')
EMPRUT = os.environ.get('EMPRUT', '')
CONID = os.environ.get('CONID', '')
APLID = os.environ.get('APLID', '')
WSPRODUCTOSVENTAS = os.environ.get('WSPRODUCTOSVENTAS', '')
WSCOMERCIAL = os.environ.get('WSCOMERCIAL', '')
INET_PEDIDO_DOCUMENTO = os.environ.get('INET_PEDIDO_DOCUMENTO', '771')
INET_PEDIDO_BODEGA = os.environ.get('INET_PEDIDO_BODEGA', '10')
INET_PEDIDO_SUCURSAL = os.environ.get('INET_PEDIDO_SUCURSAL', '1')
INET_PEDIDO_LISTA = os.environ.get('INET_PEDIDO_LISTA', '1')
INET_PEDIDO_CONDICION = os.environ.get('INET_PEDIDO_CONDICION', '0')
INET_PEDIDO_VENDEDOR = os.environ.get('INET_PEDIDO_VENDEDOR', '85644700')
INET_PEDIDO_CLIENTE = os.environ.get('INET_PEDIDO_CLIENTE', '85644700')
INET_PRODUCTO_DESPACHO = os.environ.get('INET_PRODUCTO_DESPACHO', '8030001')
INET_RECAUDACION_EQUIPO = os.environ.get('INET_RECAUDACION_EQUIPO', '1')
INET_RECAUDACION_CAJERO = os.environ.get('INET_RECAUDACION_CAJERO', '0')
INET_RECAUDACION_FORMA_PAGO = os.environ.get('INET_RECAUDACION_FORMA_PAGO', '0')
URL_WSCOMERCIAL = os.environ.get('URL_WSCOMERCIAL', '')
URL_WSPRODUCTOSVENTAS = os.environ.get('URL_WSPRODUCTOSVENTAS', '')
ANYMARKET_ENVIRONMENT = os.environ.get('ANYMARKET_ENVIRONMENT', 'production')
ANYMARKET_PLATFORM = os.environ.get('ANYMARKET_PLATFORM', 'INET')
ANYMARKET_ENABLED = os.environ.get('ANYMARKET_ENABLED', 'false').lower() == 'true'
ANYMARKET_TIME_ZONE = os.environ.get('ANYMARKET_TIME_ZONE', 'America/Santiago')
try:
    ANYMARKET_IMPORTAR_DESPUES_ID = int(os.environ.get('ANYMARKET_IMPORTAR_DESPUES_ID', '0'))
except ValueError as exc:
    raise ImproperlyConfigured('ANYMARKET_IMPORTAR_DESPUES_ID debe ser un entero no negativo.') from exc
if ANYMARKET_IMPORTAR_DESPUES_ID < 0:
    raise ImproperlyConfigured('ANYMARKET_IMPORTAR_DESPUES_ID debe ser un entero no negativo.')
ANYMARKET_AUTO_DOCUMENTOS_ENABLED = os.environ.get('ANYMARKET_AUTO_DOCUMENTOS_ENABLED', 'false').lower() == 'true'
ANYMARKET_AUTO_REINTENTOS_ENABLED = os.environ.get('ANYMARKET_AUTO_REINTENTOS_ENABLED', 'false').lower() == 'true'
ANYMARKET_AUTO_DOCUMENTOS_DESDE = None
if ANYMARKET_AUTO_DOCUMENTOS_ENABLED:
    if not ANYMARKET_ENABLED:
        raise ImproperlyConfigured('La emisión automática requiere ANYMARKET_ENABLED=true.')
    try:
        ANYMARKET_AUTO_DOCUMENTOS_DESDE = datetime.fromisoformat(
            os.environ['ANYMARKET_AUTO_DOCUMENTOS_DESDE']
        )
    except (KeyError, ValueError) as exc:
        raise ImproperlyConfigured('Configura ANYMARKET_AUTO_DOCUMENTOS_DESDE en formato ISO 8601.') from exc
    if ANYMARKET_AUTO_DOCUMENTOS_DESDE.utcoffset() is None:
        raise ImproperlyConfigured('ANYMARKET_AUTO_DOCUMENTOS_DESDE debe incluir zona horaria.')
if ANYMARKET_ENABLED:
    CELERY_BEAT_SCHEDULE['sincronizar-pedidos-anymarket'] = {
        'task': 'modulo.anymarket.tasks.sincronizar_pedidos',
        'schedule': 60.0,
    }
    CELERY_BEAT_SCHEDULE['reconciliar-pedidos-anymarket'] = {
        'task': 'modulo.anymarket.tasks.reconciliar_pedidos',
        'schedule': crontab(hour=3, minute=0),
    }
    if ANYMARKET_AUTO_DOCUMENTOS_ENABLED:
        CELERY_BEAT_SCHEDULE['crear-documentos-anymarket'] = {
            'task': 'modulo.anymarket.tasks.crear_documentos_pendientes',
            'schedule': 60.0,
        }
        if ANYMARKET_AUTO_REINTENTOS_ENABLED:
            CELERY_BEAT_SCHEDULE['reintentar-documentos-anymarket'] = {
                'task': 'modulo.anymarket.tasks.reintentar_documentos_seguros',
                'schedule': 600.0,
            }
if ANYMARKET_AUTO_REINTENTOS_ENABLED and not ANYMARKET_AUTO_DOCUMENTOS_ENABLED:
    raise ImproperlyConfigured('Los reintentos automáticos requieren ANYMARKET_AUTO_DOCUMENTOS_ENABLED=true.')


# Database
# https://docs.djangoproject.com/en/6.1/ref/settings/#databases

DATABASES = {
    'default': {
        'ENGINE': 'django.db.backends.postgresql',
        'NAME': os.environ.get('POSTGRES_DB', 'inet-ivs'),
        'USER': os.environ.get('POSTGRES_USER', ''),
        'PASSWORD': os.environ.get('POSTGRES_PASSWORD', ''),
        'HOST': os.environ.get('POSTGRES_HOST', '192.168.0.8'),
        'PORT': os.environ.get('POSTGRES_PORT', '5432'),
        'OPTIONS': {'connect_timeout': 5},
    }
}

if os.environ.get('IVS_SAT_USER'):
    DATABASES['ivs_sat'] = {
        'ENGINE': 'django.db.backends.postgresql',
        'NAME': os.environ.get('IVS_SAT_DB', 'IVS_SAT'),
        'USER': os.environ['IVS_SAT_USER'],
        'PASSWORD': os.environ.get('IVS_SAT_PASSWORD', ''),
        'HOST': os.environ.get('IVS_SAT_HOST', '192.168.0.8'),
        'PORT': os.environ.get('IVS_SAT_PORT', '5432'),
        'OPTIONS': {'connect_timeout': 5},
    }

if os.environ.get('SQLSERVER_DB'):
    sqlserver_extra_params = ''
    if os.environ.get('SQLSERVER_TRUST_SERVER_CERTIFICATE', 'false').lower() == 'true':
        sqlserver_extra_params = 'TrustServerCertificate=yes;'
    DATABASES['sqlserver'] = {
        'ENGINE': 'mssql',
        'NAME': os.environ['SQLSERVER_DB'],
        'USER': os.environ.get('SQLSERVER_USER', ''),
        'PASSWORD': os.environ.get('SQLSERVER_PASSWORD', ''),
        'HOST': os.environ.get('SQLSERVER_HOST', '192.168.0.10'),
        'PORT': os.environ.get('SQLSERVER_PORT', '1433'),
        'OPTIONS': {
            'python_driver': 'mssql_python',
            'connection_timeout': 5,
            'connection_retries': 0,
            'extra_params': sqlserver_extra_params,
        },
    }

DATABASE_ROUTERS = ['inet_ivs.db_router.ExternalDatabaseRouter']

AUTHENTICATION_BACKENDS = ['modulo.acceso.backends.IVSBackend']
LOGIN_URL = 'login'
LOGIN_REDIRECT_URL = '/'
LOGOUT_REDIRECT_URL = '/'


# Password validation
# https://docs.djangoproject.com/en/6.1/ref/settings/#auth-password-validators

AUTH_PASSWORD_VALIDATORS = [
    {
        'NAME': 'django.contrib.auth.password_validation.UserAttributeSimilarityValidator',
    },
    {
        'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator',
    },
    {
        'NAME': 'django.contrib.auth.password_validation.CommonPasswordValidator',
    },
    {
        'NAME': 'django.contrib.auth.password_validation.NumericPasswordValidator',
    },
]


# Internationalization
# https://docs.djangoproject.com/en/6.1/topics/i18n/

LANGUAGE_CODE = 'en-us'

TIME_ZONE = os.environ.get('DJANGO_TIME_ZONE', 'UTC')

USE_I18N = True

USE_TZ = True


# Static files (CSS, JavaScript, Images)
# https://docs.djangoproject.com/en/6.1/howto/static-files/

STATIC_URL = '/static/'
STATICFILES_DIRS = [BASE_DIR / 'static']
STATIC_ROOT = BASE_DIR / 'staticfiles'
STORAGES = {
    'default': {'BACKEND': 'django.core.files.storage.FileSystemStorage'},
    'staticfiles': {'BACKEND': 'whitenoise.storage.CompressedManifestStaticFilesStorage'},
}
CATALOGO_SOURCE_DIR = os.environ.get('CATALOGO_SOURCE_DIR', '/mnt/catalogo_web')
PEDIDO_PDF_MARCA = os.environ.get('PEDIDO_PDF_MARCA', '')
PEDIDO_PDF_RAZON_SOCIAL = os.environ.get('PEDIDO_PDF_RAZON_SOCIAL', 'INVERSIERRA S.A.')
PEDIDO_PDF_RUT = os.environ.get('PEDIDO_PDF_RUT', '85.644.700-6')
PEDIDO_PDF_DIRECCION = os.environ.get(
    'PEDIDO_PDF_DIRECCION', 'Av. Pedro Fontova 6350. Huechuraba. Santiago.',
)
PEDIDO_PDF_GIRO = os.environ.get(
    'PEDIDO_PDF_GIRO', 'Distribución, Exportación y Comercialización de Menaje',
)
CATALOGO_STORAGE_ROOT = Path(os.environ.get('CATALOGO_STORAGE_ROOT', BASE_DIR / 'media' / 'catalogo'))

if not DEBUG:
    SECURE_PROXY_SSL_HEADER = ('HTTP_X_FORWARDED_PROTO', 'https')
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True


# Email
# https://docs.djangoproject.com/en/6.1/topics/email/#topic-email-configuration

MAILERS = {
    'default': {
        # No hay envío de correo en producción: nunca registrar mensajes por consola.
        'BACKEND': ('django.core.mail.backends.console.EmailBackend' if DEBUG
                    else 'django.core.mail.backends.dummy.EmailBackend'),
    },
}
# Decisión operativa explícita: producción no ofrece funcionalidades por email.
# No silenciar los demás controles de despliegue, especialmente los de HTTPS.
if not DEBUG:
    SILENCED_SYSTEM_CHECKS = ['mail.E001']
