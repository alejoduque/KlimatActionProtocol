"""
Django settings for arguman project.

For more information on this file, see
https://docs.djangoproject.com/en/1.6/topics/settings/

For the full list of settings and their values, see
https://docs.djangoproject.com/en/1.6/ref/settings/
"""

# Build paths inside the project like this: os.path.join(BASE_DIR, ...)
import os
BASE_DIR = os.path.dirname(os.path.dirname(__file__))

from datetime import timedelta

# Quick-start development settings - unsuitable for production
# See https://docs.djangoproject.com/en/1.6/howto/deployment/checklist/

# SECURITY WARNING: keep the secret key used in production secret!
SECRET_KEY = 'qlp_henm3k-$7u@9b(@coqgpd1-2xmtox%a8_#*r9=0wh5d0oo'

# SECURITY WARNING: don't run with debug turned on in production!
DEBUG = True

TEMPLATE_DEBUG = True

ALLOWED_HOSTS = []


# Application definition

INSTALLED_APPS = (
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',
    'django.contrib.humanize',
    'django.contrib.sitemaps',

    'typogrify',
    'rest_framework',
    'rest_framework.authtoken',
    'profiles',
    'premises',
    'nouns',
    'newsfeed',
    'blog',
    'api',
    'spaces',
)

MIDDLEWARE_CLASSES = (
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
    'profiles.middleware.GuestAuthenticationMiddleware',
    'i18n.middleware.SubdomainLanguageMiddleware',
    'i18n.middleware.MultipleProxyMiddleware'
)

LOCALE_PATHS = (
    os.path.join(BASE_DIR, 'locale/'),
)

ROOT_URLCONF = 'main.urls'

WSGI_APPLICATION = 'main.wsgi.application'


# Database
# https://docs.djangoproject.com/en/1.6/ref/settings/#databases

DATABASES = {
    'default': {
        'ENGINE': 'django.db.backends.sqlite3',
        'NAME': os.path.join(BASE_DIR, 'db.sqlite3'),
    }
}

# Internationalization
# https://docs.djangoproject.com/en/1.6/topics/i18n/

PREVENT_LANGUAGE_REDIRECTION = False

REDIRECTED_PATHS = (
    '/',
    '/newsfeed',
    '/news',
    '/stats',
    '/about',
    '/blog',
    '/new-argument'
)

DEFAULT_LANGUAGE = 'en'

BASE_DOMAIN = 'arguman.org'

AVAILABLE_LANGUAGES = (
    'en',
    'es',
    'it',
    'de',
)

LANGUAGE_CODE_MAPPING = {
    'ch': 'zh-Hans'
}

LANGUAGE_CODE_MAPPING_REVERSED = {
    v.lower(): k for k, v in LANGUAGE_CODE_MAPPING.iteritems()
}

TIME_ZONE = 'UTC'

USE_I18N = True

USE_L10N = True

USE_TZ = True


# Static files (CSS, JavaScript, Images)
# https://docs.djangoproject.com/en/1.6/howto/static-files/

STATIC_URL = '/static/'

STATICFILES_DIRS = (
    os.path.join(os.path.dirname(__file__), "../static"),
)


TEMPLATE_DIRS = (
    os.path.join(os.path.dirname(__file__), "../templates"),
)


# Authentication Settings
AUTHENTICATION_BACKENDS = (
    'django.contrib.auth.backends.ModelBackend',
)


AUTH_USER_MODEL = 'profiles.Profile'


# Rules
CONTENT_DELETION = {
    'MAX_PREMISE_COUNT': 2,
    'HAS_EMPTY_CONTENT_DELETION': True,
    'LAST_DELETION_DATE': timedelta(hours=1)
}



LOGIN_URL = '/login/'
LOGIN_REDIRECT_URL = '/'

TEMPLATE_CONTEXT_PROCESSORS = (
    "django.contrib.auth.context_processors.auth",
    "django.core.context_processors.debug",
    "django.core.context_processors.i18n",
    "django.core.context_processors.media",
    "django.core.context_processors.static",
    "django.core.context_processors.tz",
    "django.core.context_processors.request",
    "django.contrib.messages.context_processors.messages")



DEFAULT_FROM_EMAIL = 'info@arguman.org'
EMAIL_BACKEND = 'main.postmark_backend.EmailBackend'


REST_FRAMEWORK = {
    # Use Django's standard `django.contrib.auth` permissions,
    # or allow read-only access for unauthenticated users.
    'DEFAULT_PERMISSION_CLASSES': [
        'rest_framework.permissions.AllowAny'
    ],
    'DEFAULT_AUTHENTICATION_CLASSES': (
        'rest_framework.authentication.TokenAuthentication',
        'rest_framework.authentication.SessionAuthentication',
    ),
    'DEFAULT_RENDERER_CLASSES': (
        'rest_framework.renderers.JSONRenderer',
    ),
    'DEFAULT_PARSER_CLASSES': (
        'rest_framework.parsers.JSONParser',
    ),
    'DEFAULT_THROTTLE_CLASSES': (
        'rest_framework.throttling.AnonRateThrottle',
        'rest_framework.throttling.UserRateThrottle'
    ),
    'DEFAULT_THROTTLE_RATES': {
        'anon': '1000/hour',
        'user': '2000/hour'
    },
    'PAGINATE_BY': 10,
    'PAGINATE_BY_PARAM': 'page_size',
    'MAX_PAGINATE_BY': 100,
    'UNICODE_JSON': False,
    'DATETIME_FORMAT': '%d-%m-%Y %H:%m'
}

MONGODB_HOST = "localhost"
MONGODB_DATABASE = "arguman"

SITE_URL = "arguman.org"

# Markitup Settings
MARKITUP_SET = 'markitup/sets/markdown'
MARKITUP_FILTER = ('markdown.markdown', {'safe_mode': False})

BLOG_FEED_TITLE = "Arguman.org Blog'u"
BLOG_FEED_DESCRIPTION = "Arguman analizi platformu"
BLOG_URL = "http://arguman.org/blog"

# default premise view: 'tree' or 'list'
DEFAULT_PREMISE_VIEW = 'tree'

# Assembly rooms. The realtime relay (realtime/) is expected at /_rooms on
# the same host unless REALTIME_WS_URL is set, e.g.
# 'wss://rooms.example.org/_rooms', or ':8001/_rooms' for the page's own
# hostname on another port.
REALTIME_WS_URL = None

# WebRTC ICE servers. Without them, voice and video often fail even on one
# wifi (browsers hide local addresses) and never pass between networks
# (4G, carrier NAT). Run your own coturn (realtime/coturn/install.sh) and set
# TURN_HOST and TURN_SECRET (coturn's static-auth-secret): every page then
# gets credentials that expire after TURN_TTL seconds (main/ice.py).
# TURN_TLS: coturn also listens with TLS on 5349 (for networks that only
# let https out).
TURN_HOST = None   # e.g. 'klap.example.org'
TURN_SECRET = None
TURN_TTL = 24 * 3600
TURN_TLS = True

# Used only when TURN_SECRET is not set, as it is:
# [{"urls": ["stun:turn.example.org:3478"]},
#  {"urls": ["turn:turn.example.org:3478"], "username": "u", "credential": "p"}]
ICE_SERVERS = []

# Spaces (spaces/): files people share. Never served as static or media files:
# only the view of a space gives them out, after it checks the secret link.
MEDIA_ROOT = os.path.join(os.path.dirname(BASE_DIR), 'space_files')

# nginx reads these files; by default big uploads could only be read by Django
FILE_UPLOAD_PERMISSIONS = 0o644

# Behind nginx, the internal location that serves MEDIA_ROOT, e.g.
# '/_space_files/' (see docs/spaces.md). None: Django sends the files itself.
SPACE_FILES_ACCEL = None

SPACE_MAX_FILE_BYTES = 20 * 1024 * 1024  # nginx: client_max_body_size 20M
SPACE_MAX_BYTES = 200 * 1024 * 1024
SPACE_MAX_TEXT = 200000  # characters of one text, summary or notes
SPACE_CREATE_PER_HOUR = 10
SPACE_UPLOADS_PER_HOUR = 200
SPACE_MESSAGES_PER_HOUR = 1000

LOGGING = {
    'version': 1,
    'disable_existing_loggers': False,
    'handlers': {
        'null': {
            'class': 'django.utils.log.NullHandler',
        },
    },
    'loggers': {
        'django.security.DisallowedHost': {
            'handlers': ['null'],
            'propagate': False,
     },
    }
}

try:
    from settings_local import *
except ImportError:
    print "settings_local.py not found!"
