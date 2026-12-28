import os
import threading

from django.core.wsgi import get_wsgi_application

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "camaras.settings")
application = get_wsgi_application()

from .horarios import bucle  # noqa: E402 - necesita los ajustes ya cargados

threading.Thread(target=bucle, daemon=True).start()
