"""En qué cámaras de la red local hay alguien, para ponerlas en grande.

La de batería no pasa por aquí: sus avisos de EZVIZ ya son solo de personas.
"""
import logging
import subprocess
import threading
import time

from . import config, go2rtc

log = logging.getLogger(__name__)
MODELO = "/modelos/yolox_tiny.onnx"
LADO, ALTO = 416, 234  # el modelo es cuadrado; la imagen, 16:9
BYTES = LADO * ALTO * 3
POR_SEGUNDO = 2
UMBRAL = 0.45  # si pone en grande cámaras vacías, subirlo; si no ve a la gente, bajarlo
SE_FUE = 15  # segundos sin verla
SIN_MIRAR = 60  # si ninguna pantalla pregunta, no se gasta procesador

_vistas = {}  # id: (desde cuándo está, última vez que se la vio, imágenes seguidas)
_imagenes = {}  # id: la última sin analizar
_pedido = float("-inf")


def anotar(id, hay, ahora):
    """Para darla por llegada tiene que salir en dos imágenes seguidas."""
    desde, ultima, seguidas = _vistas.get(id, (0, float("-inf"), 0))
    seguidas = seguidas + 1 if hay else 0
    estaba = ahora - ultima < SE_FUE
    if hay and (estaba or seguidas > 1):
        desde, ultima = desde if estaba else ahora, ahora
    _vistas[id] = desde, ultima, seguidas


def presentes(ahora=None):
    """Las cámaras con alguien; primero, donde acaba de llegar."""
    global _pedido
    _pedido = ahora = time.monotonic() if ahora is None else ahora
    dentro = [(desde, id) for id, (desde, ultima, _) in list(_vistas.items()) if ahora - ultima < SE_FUE]
    return [id for _, id in sorted(dentro, reverse=True)]


def cargar():
    """Devuelve la función que mira si hay alguien en una imagen."""
    import numpy as np  # aquí, para que los comandos de manage.py no carguen con ello
    import onnxruntime as ort

    opciones = ort.SessionOptions()
    opciones.intra_op_num_threads = 1  # el resto del procesador es para el vídeo
    sesion = ort.InferenceSession(MODELO, opciones, providers=["CPUExecutionProvider"])
    entrada = np.full((1, 3, LADO, LADO), 114, np.float32)

    def hay_alguien(imagen):
        entrada[0, :, :ALTO] = np.frombuffer(imagen, np.uint8).reshape(ALTO, LADO, 3).transpose(2, 0, 1)
        salida = sesion.run(None, {"images": entrada})[0][0]
        # Cada fila: caja (4), si hay algo y qué es; el primer tipo es persona.
        return bool((salida[:, 4] * salida[:, 5]).max() > UMBRAL)

    return hay_alguien


def _leer(id, proceso):
    # Se queda solo la última: si el procesador no llega, se saltan imágenes en vez de ir con retraso.
    while len(imagen := proceso.stdout.read(BYTES)) == BYTES:
        _imagenes[id] = imagen


def _conectar(lecturas):
    """Abre y cierra las lecturas que tocan. Usa el vídeo pequeño de cada cámara."""
    urls = {}
    if time.monotonic() - _pedido < SIN_MIRAR:
        for c in config.listar():
            if c.get("tipo") == "rtsp" and config.lista_para_ver(c):
                urls[c["id"]] = go2rtc.url_stream(c).replace("/ch1/main#media=video", "/ch1/sub")
    for id, (url, proceso) in list(lecturas.items()):
        if urls.get(id) != url or proceso.poll() is not None:
            proceso.kill()
            proceso.wait()
            del lecturas[id]
    for id, url in urls.items():
        if id not in lecturas:
            # Sin sus mensajes de error: llevan la dirección con el código de la cámara.
            proceso = subprocess.Popen(
                ["ffmpeg", "-v", "quiet", "-nostdin", "-rtsp_transport", "tcp", "-timeout", "10000000",
                 "-threads", "1", "-i", url, "-an", "-vf", f"fps={POR_SEGUNDO},scale={LADO}:{ALTO}",
                 "-f", "rawvideo", "-pix_fmt", "bgr24", "-"],
                stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            )
            threading.Thread(target=_leer, args=(id, proceso), daemon=True).start()
            lecturas[id] = url, proceso


def bucle():
    hay_alguien, lecturas, revisar = None, {}, 0
    while True:
        try:
            if time.monotonic() > revisar:
                revisar = time.monotonic() + 15
                _conectar(lecturas)
            for id in list(_imagenes):
                imagen = _imagenes.pop(id)
                hay_alguien = hay_alguien or cargar()
                anotar(id, hay_alguien(imagen), time.monotonic())
            time.sleep(0.1)
        except Exception:
            log.exception("Falló el detector de personas")
            time.sleep(30)
