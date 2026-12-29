import os

from django.core.wsgi import get_wsgi_application

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
# Gunicorn загружает этот объект как точку входа HTTP-запросов в Django.
application = get_wsgi_application()
