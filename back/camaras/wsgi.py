import os
import threading

from django.core.wsgi import get_wsgi_application

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "camaras.settings")
application = get_wsgi_application()

from . import config, detector, go2rtc  # noqa: E402 - necesita los ajustes ya cargados
from .horarios import bucle  # noqa: E402

threading.Thread(target=bucle, daemon=True).start()
threading.Thread(target=detector.bucle, daemon=True).start()
threading.Thread(target=go2rtc.sincronizar_al_arrancar, args=(config.listar,), daemon=True).start()
