"""Lo que va por la nube de EZVIZ: los mandos y el vídeo de la cámara de batería."""
import hashlib
import json
import os
import re
import threading
import time
import uuid
from dataclasses import replace

from django.conf import settings
from pyezvizapi import EzvizClient
from pyezvizapi.devices.ptz import (
    create_ptz_preset,
    delete_ptz_preset,
    goto_ptz_preset,
    list_ptz_presets,
)
from pyezvizapi.exceptions import EzvizApiError, PyEzvizError
from pyezvizapi.streaming.capture import AutoClipSource
from pyezvizapi.streaming.live import AutoMediaStream, LiveMpegtsStream

def _camara_nube(serie):
    from . import config

    cam = config.por_serie(serie)
    return cam if cam and cam.get("tipo") == "nube" else None
SESION = settings.DATOS / "ezviz.json"
_candado = threading.Lock()
_ptz = None
_frenos = {}
TOPE = "code=1310735"
YA_ESTA = "code 1310724"  # se le pide ir a la posición en la que está
FOCO, SEGUIR = 303, 650
_fotos = {}


def hay_sesion():
    return SESION.exists()


def _guardar(token, identidad):
    # Primero a un temporal: un corte de luz a medias no debe perder la sesión.
    tmp = SESION.with_suffix(".tmp")
    tmp.touch(mode=0o600)
    tmp.write_text(json.dumps({"token": token, "identidad": identidad}))
    tmp.replace(SESION)


def cliente(usuario=None, clave=None):
    datos = {} if usuario else json.loads(SESION.read_text())
    identidad = datos.get("identidad") or uuid.uuid4().hex
    return EzvizClient(
        usuario,
        clave,
        token=datos.get("token"),
        feature_code=identidad,
        on_token_updated=lambda token: _guardar(token, identidad),
    )


def _pedir(orden):
    global _ptz
    with _candado:
        try:
            _ptz = _ptz or cliente()  # reutilizar la conexión ahorra 0,3 s por orden
            return orden(_ptz)
        except Exception as error:  # sesión caducada o conexión cerrada
            if TOPE in str(error) or YA_ESTA in str(error):
                raise
            _ptz = sesion_nueva()
            return orden(_ptz)


def sesion_nueva():
    c = cliente()
    c.login()  # renueva la sesión guardada
    return c


def _orden(serie, hacia, accion):
    """Devuelve True si la cámara dice que está en el tope."""
    try:
        _pedir(lambda c: c.ptz_control(hacia, serie, accion))
    except EzvizApiError as error:
        if TOPE not in str(error):
            raise
        return True
    return False


def sirena(serie, accion):
    """La cámara la corta sola a los 60 s."""
    _pedir(lambda c: c.sound_alarm(serie, 2 if accion == "START" else 1))


def _estado(c, serie):
    datos = c.get_device_infos(serie)
    return datos.get(serie, datos)


def _foto(url, serie):
    """El navegador no ve la dirección de EZVIZ, solo una clave que vale mientras no se reinicie."""
    if not url:
        return None
    clave = hashlib.sha256(url.encode()).hexdigest()[:16]
    _fotos[clave] = url, serie
    return clave


def foto(clave):
    """Lanza KeyError si no la hemos dado nosotros. Va aparte de los mandos: puede tardar."""
    url, serie = _fotos[clave]
    cam = _camara_nube(serie)
    cifrado = (cam.get("code") or None) if cam else None
    return cliente().download_alarm_image(url, serie, encryption_key=cifrado)


def ajustes(serie):
    estado, posiciones, avisos = _pedir(lambda c: (
        _estado(c, serie),
        list_ptz_presets(c, serie, channel=1),
        c.get_alarminfo(serie, limit=30)["alarms"],
    ))
    encendidos = {i["type"] for i in estado["SWITCH"] if i["enable"]}
    return {
        "foco": FOCO in encendidos,
        "seguir": SEGUIR in encendidos,
        "detecta": bool(estado["STATUS"]["globalStatus"]),
        "vision": estado["STATUS"]["optionals"]["NightVision_Model"]["graphicType"],
        "posiciones": [
            {"n": p["index"], "nombre": p["name"], "foto": _foto(p["picUrl"], serie)} for p in posiciones
        ],
        # Sin foto solo vienen los de "cámara desconectada".
        "avisos": [
            {"hora": a["alarmStartTime"], "foto": _foto(a["picUrl"], serie)} for a in avisos if a["picUrl"]
        ],
    }


_ultimos = {}  # serie: (cuándo se preguntó, último aviso)


def ultimo_aviso(serie):
    """La última detección, con su foto. Preguntarlo no despierta a la cámara.
    Se guarda 12 s, también si falla: haya las pantallas que haya, EZVIZ recibe una pregunta."""
    cuando, aviso = _ultimos.get(serie, (None, {"hora": None, "foto": None}))
    if cuando is not None and time.monotonic() - cuando < 12:
        return aviso
    _ultimos[serie] = time.monotonic(), aviso
    # Sin foto solo vienen los de "cámara desconectada".
    for a in _pedir(lambda c: c.get_alarminfo(serie, limit=5)["alarms"]):
        if a["picUrl"]:
            aviso = {"hora": a["alarmStartTime"], "foto": _foto(a["picUrl"], serie)}
            break
    _ultimos[serie] = time.monotonic(), aviso
    return aviso


def _vision(c, serie, modo):
    ahora = _estado(c, serie)["STATUS"]["optionals"]["NightVision_Model"]
    c.set_night_vision_settings(serie, modo, int(ahora["luminance"]), int(ahora["duration"]))


# Cada ajuste, con los valores que admite.
AJUSTES = {
    "foco": ((0, 1), lambda c, serie, v: c.set_switch(serie, FOCO, v)),
    "seguir": ((0, 1), lambda c, serie, v: c.set_switch(serie, SEGUIR, v)),
    "detecta": ((0, 1), lambda c, serie, v: c.set_camera_defence(serie, v)),
    "vision": ((0, 1, 2), _vision),  # blanco y negro, color, inteligente
}


def ajustar(serie, que, valor):
    _pedir(lambda c: AJUSTES[que][1](c, serie, valor))


def ir_a(serie, n):
    try:
        _pedir(lambda c: goto_ptz_preset(c, serie, n, channel=1))
    except PyEzvizError as error:
        if YA_ESTA not in str(error):
            raise


def guardar_posicion(serie, nombre, jpeg):
    _pedir(lambda c: create_ptz_preset(c, serie, nombre, channel=1, thumbnail=jpeg))


def borrar_posicion(serie, n):
    _pedir(lambda c: delete_ptz_preset(c, serie, n, channel=1))


def mover(serie, hacia, accion):
    """START gira hasta el STOP. Si no llega (se cierra la página), para sola a los 10 s."""
    if accion == "START":
        if anterior := _frenos.pop(serie, None):
            anterior.cancel()
        freno = _frenos[serie] = threading.Timer(10, _orden, (serie, hacia, "STOP"))
        freno.daemon = True
        freno.start()
    tope = _orden(serie, hacia, accion)
    if accion == "STOP" and (freno := _frenos.pop(serie, None)):
        freno.cancel()
    return tope


# Medido: qué parte de la imagen recorre por segundo, y cuánto de más por lo que tarda
# la orden de parar. En horizontal y en vertical.
GIRO_H8C = ((0.213, 0.045), (0.49, 0.01))
GIRO_CB8C = ((0.35, 0), (0.7, 0.045))


def centrar(serie, x, y):
    """Lleva al centro el punto (x, y) de la imagen, de 0 a 1. Estas cámaras no saben ir
    a un punto ni girar en diagonal: se calcula el tiempo de cada eje, uno tras otro.
    Devuelve hacia dónde ha girado y si ahí está el tope."""
    topes = {}
    giro = GIRO_CB8C if _camara_nube(serie) else GIRO_H8C
    ejes = zip((x, y), (("LEFT", "RIGHT"), ("UP", "DOWN")), giro)
    for valor, (menos, mas), (velocidad, extra) in ejes:
        falta = abs(valor - 0.5)
        if falta < 0.03:
            continue
        hacia = mas if valor > 0.5 else menos
        try:
            topes[hacia] = mover(serie, hacia, "START")
            if not topes[hacia]:
                time.sleep(max(0, (falta - extra) / velocidad))
        finally:
            topes[hacia] = mover(serie, hacia, "STOP") or topes.get(hacia, False)
    return topes


def sin_contador(datos):
    """La cámara numera los fotogramas en el relleno de cada cabecera PS. Del 441 al 511
    ese número (00 00 01 XX) parece una marca de inicio, y ffmpeg pierde fotogramas."""
    return re.sub(rb"(\x00\x00\x01\xba.{9}\xfe).{6}", rb"\1" + b"\xff" * 6, datos, flags=re.S)


class Fuente(AutoMediaStream):
    def iter_media_packets(self, **k):
        for p in super().iter_media_packets(**k):
            yield replace(p, body=sin_contador(p.body))


def abrir_nube(serie, code=None):
    with _candado:
        c = sesion_nueva()
    espera = 30  # tarda en despertar
    return LiveMpegtsStream(
        Fuente(c, serie, AutoClipSource(mode="cloud", timeout=espera)),
        "/app/ffmpeg-mudo",
        startup_timeout=espera,
        close_timeout=15,
        media_key=code or None,
    )
