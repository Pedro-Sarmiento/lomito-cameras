"""Las cámaras. El id coincide con el nombre del stream en go2rtc.yaml."""
import os

from . import ezviz

CAMARAS = {
    "puerta": {"nombre": "Puerta principal", "code": "PUERTA_CODE", "ip": "PUERTA_IP", "serie_env": "PUERTA_SERIE"},
    "camara2": {"nombre": "Entrada Garaje", "code": "CAMARA2_CODE", "ip": "CAMARA2_IP", "serie_env": "CAMARA2_SERIE"},
    "terreno": {"nombre": "Terreno arriba", "nube": True, "serie_env": "TERRENO_SERIE"},
}


def serie(id):
    return os.environ.get(CAMARAS[id]["serie_env"], "")


def disponibles():
    """Sin código no se conecta: reintentar con una clave vacía puede bloquear la cámara."""
    return {
        id
        for id, c in CAMARAS.items()
        if (
            ezviz.hay_sesion() and bool(serie(id))
            if c.get("nube")
            else bool(os.environ.get(c["code"]) and os.environ.get(c["ip"]))
        )
    }
