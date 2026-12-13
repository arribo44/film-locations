"""
Django settings for film_locations project.
"""

import os
from pathlib import Path

from django.core.exceptions import ImproperlyConfigured
from django.utils.csp import CSP

BASE_DIR = Path(__file__).resolve().parent.parent

def env_bool(name, default):
    return os.environ.get(name, '1' if default else '0') == '1'


# Sûr par défaut : le mode debug ne s'active qu'explicitement (DJANGO_DEBUG=1 en développement).
DEBUG = env_bool('DJANGO_DEBUG', False)

# Clé lue depuis l'environnement ; une clé de développement n'est tolérée qu'avec DEBUG.
SECRET_KEY = os.environ.get('DJANGO_SECRET_KEY')
if not SECRET_KEY:
    if not DEBUG:
        raise ImproperlyConfigured("La variable d'environnement DJANGO_SECRET_KEY est obligatoire.")
    SECRET_KEY = 'django-insecure-dev-only-do-not-use-in-production'

ALLOWED_HOSTS = os.environ.get('DJANGO_ALLOWED_HOSTS', 'localhost,127.0.0.1').split(',')
CSRF_TRUSTED_ORIGINS = [o for o in os.environ.get('DJANGO_CSRF_TRUSTED_ORIGINS', '').split(',') if o]

# Mode maintenance : DJANGO_MAINTENANCE=1 affiche la page 503 au public (le personnel connecté passe)
MAINTENANCE_MODE = os.environ.get('DJANGO_MAINTENANCE', '0') == '1'


INSTALLED_APPS = [
    'adminlte3',
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',
    'crispy_forms',
    'crispy_bootstrap5',
    'axes',
    'locations',
]

MIDDLEWARE = [
    'django.middleware.security.SecurityMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.locale.LocaleMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
    'django.middleware.csp.ContentSecurityPolicyMiddleware',
    'locations.middleware.MaintenanceModeMiddleware',
    # En dernier, comme le demande django-axes
    'axes.middleware.AxesMiddleware',
]

ROOT_URLCONF = 'film_locations.urls'

TEMPLATES = [
    {
        'BACKEND': 'django.template.backends.django.DjangoTemplates',
        'DIRS': [BASE_DIR / 'templates'],
        'APP_DIRS': True,
        'OPTIONS': {
            'context_processors': [
                'django.template.context_processors.debug',
                'django.template.context_processors.request',
                'django.template.context_processors.i18n',
                'django.contrib.auth.context_processors.auth',
                'django.contrib.messages.context_processors.messages',
                'locations.context_processors.app_version',
            ],
        },
    },
]

WSGI_APPLICATION = 'film_locations.wsgi.application'

DATABASES = {
    'default': {
        'ENGINE': 'django.db.backends.sqlite3',
        'NAME': os.environ.get('DJANGO_SQLITE_PATH', str(BASE_DIR / 'db.sqlite3')),
    }
}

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

LANGUAGE_CODE = 'fr'

LANGUAGES = [
    ('fr', 'Français'),
    ('en', 'English'),
]

LOCALE_PATHS = [BASE_DIR / 'locale']

TIME_ZONE = 'Europe/Paris'

USE_I18N = True

USE_TZ = True

STATIC_URL = '/static/'
STATICFILES_DIRS = [BASE_DIR / 'static']
STATIC_ROOT = BASE_DIR / 'staticfiles'

DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'

CRISPY_ALLOWED_TEMPLATE_PACKS = 'bootstrap5'
CRISPY_TEMPLATE_PACK = 'bootstrap5'

LOGIN_URL = 'login'
LOGIN_REDIRECT_URL = 'admin_import'
LOGOUT_REDIRECT_URL = 'film_map'


# --- Sécurité HTTPS (production) ----------------------------------------------
# Actif dès que DEBUG est faux ; DJANGO_HTTPS=0 le coupe (site servi en HTTP, tests locaux).
HTTPS = env_bool('DJANGO_HTTPS', not DEBUG)
SECURE_SSL_REDIRECT = HTTPS
SESSION_COOKIE_SECURE = HTTPS
CSRF_COOKIE_SECURE = HTTPS
# HSTS : difficile à annuler une fois envoyé, donc à activer explicitement (ex. 31536000)
SECURE_HSTS_SECONDS = int(os.environ.get('DJANGO_HSTS_SECONDS', '0'))
SECURE_HSTS_INCLUDE_SUBDOMAINS = env_bool('DJANGO_HSTS_SUBDOMAINS', False)
SECURE_HSTS_PRELOAD = env_bool('DJANGO_HSTS_PRELOAD', False)
# Derrière un proxy (nginx, Caddy…) qui termine le HTTPS et transmet X-Forwarded-Proto
if env_bool('DJANGO_BEHIND_PROXY', False):
    SECURE_PROXY_SSL_HEADER = ('HTTP_X_FORWARDED_PROTO', 'https')
SESSION_COOKIE_HTTPONLY = True
X_FRAME_OPTIONS = 'DENY'

# --- Content Security Policy (natif Django 6) ----------------------------------
# Les cartes Folium sont des iframes srcdoc : elles héritent de cette politique et ont besoin
# de scripts en ligne et de leurs CDN. 'unsafe-inline' reste donc nécessaire pour les scripts :
# la CSP limite surtout les origines autorisées (pas de script ni d'envoi de données ailleurs).
CDN_HOSTS = ['https://cdn.jsdelivr.net', 'https://cdnjs.cloudflare.com', 'https://code.jquery.com']
SECURE_CSP = {
    'default-src': [CSP.SELF],
    'script-src': [CSP.SELF, CSP.UNSAFE_INLINE, *CDN_HOSTS],
    'style-src': [CSP.SELF, CSP.UNSAFE_INLINE, *CDN_HOSTS, 'https://fonts.googleapis.com',
                  'https://netdna.bootstrapcdn.com'],
    'font-src': [CSP.SELF, 'data:', *CDN_HOSTS, 'https://fonts.gstatic.com', 'https://netdna.bootstrapcdn.com'],
    # Affiches et photos (Wikimedia Commons), tuiles de carte
    'img-src': [CSP.SELF, 'data:', 'https:'],
    'connect-src': [CSP.SELF],
    'frame-src': [CSP.SELF],
    'object-src': [CSP.NONE],
    'base-uri': [CSP.SELF],
    'form-action': [CSP.SELF],
    'frame-ancestors': [CSP.NONE],
}

# --- Limite des tentatives de connexion (django-axes) --------------------------
AUTHENTICATION_BACKENDS = [
    'axes.backends.AxesStandaloneBackend',
    'django.contrib.auth.backends.ModelBackend',
]
AXES_FAILURE_LIMIT = 5                       # échecs avant blocage
AXES_COOLOFF_TIME = 1                        # heures de blocage
AXES_LOCKOUT_PARAMETERS = [['username', 'ip_address']]
AXES_RESET_ON_SUCCESS = True
AXES_LOCKOUT_TEMPLATE = 'errors/lockout.html'
if env_bool('DJANGO_BEHIND_PROXY', False):
    AXES_IPWARE_META_PRECEDENCE_ORDER = ['HTTP_X_FORWARDED_FOR', 'REMOTE_ADDR']

# --- Cache (cartes) -------------------------------------------------------------
# Fichiers sur disque : partagé entre les processus du serveur, donc une modification
# en base invalide les cartes pour tous les workers.
CACHES = {
    'default': {
        'BACKEND': 'django.core.cache.backends.filebased.FileBasedCache',
        'LOCATION': os.environ.get('DJANGO_CACHE_DIR', str(BASE_DIR / '.cache')),
        'TIMEOUT': 24 * 3600,
        'OPTIONS': {'MAX_ENTRIES': 2000},
    }
}

# --- Journaux ---------------------------------------------------------------------
LOGGING = {
    'version': 1,
    'disable_existing_loggers': False,
    'handlers': {'console': {'class': 'logging.StreamHandler'}},
    'root': {'handlers': ['console'], 'level': 'WARNING'},
    'loggers': {
        'locations': {'handlers': ['console'], 'level': 'INFO', 'propagate': False},
    },
}
