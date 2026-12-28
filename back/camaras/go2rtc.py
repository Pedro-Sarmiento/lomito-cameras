"""Sincronización dinámica de streams en go2rtc (solo red interna de Docker)."""
import json
import logging
import os
import threading
import time
from urllib.error import URLError
from urllib.parse import quote
from urllib.request import Request, urlopen

log = logging.getLogger(__name__)
BASE = os.environ.get("GO2RTC_URL", "http://go2rtc:1984")
_candado = threading.Lock()


def url_stream(camara):
    """Construye la fuente go2rtc de una cámara (RTSP local o nube EZVIZ)."""
    if camara.get("tipo") == "nube":
        return f"ffmpeg:http://back:8000/interno/stream/{camara['id']}.ts#video=h264#width=1920"
    ip = camara.get("ip", "").strip()
    code = camara.get("code", "").strip()
    if not (ip and code):
        return None
    return f"rtsp://admin:{quote(code, safe='')}@{ip}:554/ch1/main#media=video"


def _peticion(metodo, ruta, timeout=5):
    req = Request(f"{BASE}{ruta}", method=metodo)
    with urlopen(req, timeout=timeout) as r:
        return r.read()


def actuales():
    """Streams actualmente registrados en go2rtc."""
    try:
        datos = json.loads(_peticion("GET", "/api/streams") or b"{}")
        return set(datos.keys()) if isinstance(datos, dict) else set()
    except (URLError, OSError, ValueError):
        return None


def registrar(camara):
    """Registra o reemplaza una cámara concreta en go2rtc."""
    fuente = url_stream(camara)
    cid = camara["id"]
    with _candado:
        try:
            _peticion("DELETE", f"/api/streams?src={quote(cid, safe='')}")
        except (URLError, OSError):
            pass
        if not fuente:
            return False
        try:
            _peticion("PUT", f"/api/streams?name={quote(cid, safe='')}&src={quote(fuente, safe='')}")
            return True
        except (URLError, OSError):
            log.warning("No se pudo registrar el stream %s en go2rtc", cid)
            return False


def borrar(cid):
    with _candado:
        try:
            _peticion("DELETE", f"/api/streams?src={quote(cid, safe='')}")
        except (URLError, OSError):
            pass


def sincronizar(camaras):
    """Asegura que todas las cámaras configuradas estén registradas en go2rtc."""
    for c in camaras:
        registrar(c)


def asegurar(camara):
    """Si go2rtc se reinició y perdió el stream, lo vuelve a registrar al instante."""
    activos = actuales()
    if activos is None or camara["id"] not in activos:
        registrar(camara)


def sincronizar_al_arrancar(obtener_camaras):
    """Reintenta al inicio por si Django arranca antes que go2rtc."""
    for _ in range(20):
        if actuales() is not None:
            sincronizar(obtener_camaras())
            return
        time.sleep(1)
