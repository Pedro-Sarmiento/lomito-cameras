"""Hablar por las cámaras. Va por la nube de EZVIZ: por la red local, las H8c se reinician."""
import io
import subprocess
import threading
from urllib.parse import quote, unquote

from django.conf import settings
from pyezvizapi.streaming.local.hcnetsdk.talk import iter_hcnetsdk_talk_aac_frames
from pyezvizapi.streaming.talk import open_talk

from . import ezviz

MENSAJES = settings.DATOS / "mensajes"
_turno = threading.Lock()


def convertir(audio):
    """De lo que grabe el navegador a lo que piden las cámaras. Como mucho, 50 s."""
    # El silencio del principio y del final es para que no se coma palabras.
    orden = (
        "ffmpeg -v error -protocol_whitelist pipe -i pipe:0 -vn -t 50 -ac 1 -ar 16000"
        " -af dynaudnorm,adelay=300,apad=pad_dur=0.5 -c:a aac -b:a 32k -f adts pipe:1"
    )
    return subprocess.run(orden.split(), input=audio, capture_output=True, check=True, timeout=30).stdout


def decir(serie, aac):
    """Vuelve cuando ha terminado de sonar."""
    tramas = list(iter_hcnetsdk_talk_aac_frames(io.BytesIO(aac)))
    with _turno:
        with ezviz._candado:
            c = ezviz.sesion_nueva()
        # Es el cifrado que usa la propia app; la librería obliga a decir que se sabe que es débil.
        with open_talk(c, route="relay", serial=serie, allow_legacy_relay=True, timeout=25) as altavoz:
            for trama in tramas:
                altavoz.send_audio(trama)


def _archivo(nombre):
    return MENSAJES / f"{quote(nombre, safe='')}.aac"


def mensajes():
    return sorted(unquote(m.stem) for m in MENSAJES.glob("*.aac"))


def guardar(nombre, aac):
    MENSAJES.mkdir(exist_ok=True)
    _archivo(nombre).write_bytes(aac)


def leer(nombre):
    return _archivo(nombre).read_bytes()


def borrar(nombre):
    _archivo(nombre).unlink()
