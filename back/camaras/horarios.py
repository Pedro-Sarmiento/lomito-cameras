"""Detección por horario. Las cámaras rechazan cambiar el suyo, así que lo lleva este servidor."""
import json
import logging
import threading
import time

from django.conf import settings
from django.utils import timezone

from . import ezviz

log = logging.getLogger(__name__)
ARCHIVO = settings.DATOS / "horarios.json"
_candado = threading.Lock()
_aplicado = {}


def leer():
    return json.loads(ARCHIVO.read_text()) if ARCHIVO.exists() else {}


def guardar(serie, tramo):
    """tramo: ["22:00", "07:00"], o None para quitarlo."""
    with _candado:
        todos = leer()
        todos.pop(serie, None)
        if tramo:
            todos[serie] = tramo
        tmp = ARCHIVO.with_suffix(".tmp")
        tmp.write_text(json.dumps(todos))
        tmp.replace(ARCHIVO)
        _aplicado.pop(serie, None)


def dentro(tramo, ahora):
    desde, hasta = tramo
    if desde < hasta:
        return desde <= ahora < hasta
    return ahora >= desde or ahora < hasta  # pasa por la medianoche


def aplicar(ahora=None):
    """Solo actúa al cambiar de tramo: lo que se toque a mano dura hasta entonces."""
    ahora = ahora or timezone.localtime().strftime("%H:%M")
    for serie, tramo in leer().items():
        toca = dentro(tramo, ahora)
        if _aplicado.get(serie) == toca:
            continue
        try:
            ezviz.ajustar(serie, "detecta", int(toca))
            _aplicado[serie] = toca
        except Exception:  # se reintenta en la próxima vuelta
            log.exception("No se pudo aplicar el horario de %s", serie)


def bucle():
    while True:
        try:
            aplicar()
        except Exception:
            log.exception("Falló el horario")
        time.sleep(30)
