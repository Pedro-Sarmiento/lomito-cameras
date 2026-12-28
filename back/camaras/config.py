"""Cámaras dinámicas guardadas en /datos/camaras.json (fuera de Git).

Si el archivo todavía no existe y hay variables heredadas en .env (PUERTA_*, CAMARA2_*,
TERRENO_*), las importa automáticamente para no perder una configuración previa.
"""
import json
import os
import re
import threading
import unicodedata

from django.conf import settings

from . import ezviz

ARCHIVO = settings.DATOS / "camaras.json"
_candado = threading.Lock()
_IP_RE = re.compile(r"^[A-Za-z0-9._-]+$")
_SERIE_RE = re.compile(r"^[A-Za-z0-9_-]{4,32}$")
_TIPOS = ("rtsp", "nube")


def _desde_env():
    """Importación única desde variables heredadas de .env si existen."""
    iniciales = []
    if os.environ.get("PUERTA_IP") or os.environ.get("PUERTA_CODE") or os.environ.get("PUERTA_SERIE"):
        iniciales.append({
            "id": "puerta",
            "nombre": "Puerta principal",
            "tipo": "rtsp",
            "ip": os.environ.get("PUERTA_IP", "").strip(),
            "code": os.environ.get("PUERTA_CODE", "").strip(),
            "serie": os.environ.get("PUERTA_SERIE", "").strip(),
        })
    if os.environ.get("CAMARA2_IP") or os.environ.get("CAMARA2_CODE") or os.environ.get("CAMARA2_SERIE"):
        iniciales.append({
            "id": "camara2",
            "nombre": "Entrada Garaje",
            "tipo": "rtsp",
            "ip": os.environ.get("CAMARA2_IP", "").strip(),
            "code": os.environ.get("CAMARA2_CODE", "").strip(),
            "serie": os.environ.get("CAMARA2_SERIE", "").strip(),
        })
    if os.environ.get("TERRENO_SERIE"):
        iniciales.append({
            "id": "terreno",
            "nombre": "Terreno arriba",
            "tipo": "nube",
            "ip": "",
            "code": os.environ.get("TERRENO_CODE", "").strip(),
            "serie": os.environ.get("TERRENO_SERIE", "").strip(),
        })
    return iniciales


def _guardar_lista(lista):
    ARCHIVO.parent.mkdir(parents=True, exist_ok=True)
    tmp = ARCHIVO.with_suffix(".tmp")
    tmp.touch(mode=0o600)
    tmp.write_text(json.dumps(lista, ensure_ascii=False, indent=2))
    tmp.replace(ARCHIVO)


def listar():
    """Devuelve la lista ordenada de cámaras configuradas."""
    with _candado:
        if ARCHIVO.exists():
            return json.loads(ARCHIVO.read_text())
        iniciales = _desde_env()
        if iniciales:
            _guardar_lista(iniciales)
        return iniciales


def obtener(cid):
    for c in listar():
        if c["id"] == cid:
            return c
    return None


def por_serie(serie):
    if not serie:
        return None
    for c in listar():
        if c.get("serie") == serie:
            return c
    return None


def lista_para_ver(camara):
    """Sin código/IP no se conecta: reintentar con clave vacía puede bloquear la cámara."""
    if camara.get("tipo") == "nube":
        return ezviz.hay_sesion() and bool(camara.get("serie"))
    return bool(camara.get("ip") and camara.get("code"))


def disponibles():
    return {c["id"] for c in listar() if lista_para_ver(c)}


def _slug(nombre, existentes):
    limpio = unicodedata.normalize("NFKD", nombre).encode("ascii", "ignore").decode()
    base = re.sub(r"[^a-z0-9]+", "_", limpio.lower()).strip("_")[:24] or "camara"
    candidato = base
    n = 2
    while candidato in existentes:
        candidato = f"{base}_{n}"
        n += 1
    return candidato


def _validar(datos, anterior=None):
    if not isinstance(datos, dict):
        raise ValueError("Datos inválidos")
    nombre = str(datos.get("nombre", "")).strip()
    if not 1 <= len(nombre) <= 40:
        raise ValueError("El nombre debe tener entre 1 y 40 caracteres")
    tipo = str(datos.get("tipo", "rtsp")).strip()
    if tipo not in _TIPOS:
        raise ValueError("Tipo de cámara no válido")
    ip = str(datos.get("ip", "")).strip() if tipo == "rtsp" else ""
    serie = str(datos.get("serie", "")).strip()
    code_enviado = datos.get("code")
    if code_enviado is None or str(code_enviado).strip() == "":
        code = anterior.get("code", "") if anterior else ""
    else:
        code = str(code_enviado).strip()

    if tipo == "rtsp":
        if not ip or not _IP_RE.fullmatch(ip):
            raise ValueError("Indica una IP o host válido para la cámara local")
        if not code or any(ch in code for ch in "@/ \t\r\n"):
            raise ValueError("Indica el código de verificación de la cámara")
    else:
        if not serie:
            raise ValueError("La cámara en la nube necesita número de serie")
        if code and any(ch in code for ch in "@/ \t\r\n"):
            raise ValueError("El código contiene caracteres no válidos")

    if serie and not _SERIE_RE.fullmatch(serie):
        raise ValueError("Número de serie no válido")

    return {"nombre": nombre, "tipo": tipo, "ip": ip, "code": code, "serie": serie}


def crear(datos):
    with _candado:
        lista = json.loads(ARCHIVO.read_text()) if ARCHIVO.exists() else _desde_env()
        existentes = {c["id"] for c in lista}
        limpio = _validar(datos)
        camara = {"id": _slug(limpio["nombre"], existentes), **limpio}
        lista.append(camara)
        _guardar_lista(lista)
        return camara


def actualizar(cid, datos):
    with _candado:
        lista = json.loads(ARCHIVO.read_text()) if ARCHIVO.exists() else _desde_env()
        for i, c in enumerate(lista):
            if c["id"] == cid:
                limpio = _validar(datos, anterior=c)
                actualizada = {"id": cid, **limpio}
                lista[i] = actualizada
                _guardar_lista(lista)
                return actualizada
        raise KeyError(cid)


def eliminar(cid):
    with _candado:
        lista = json.loads(ARCHIVO.read_text()) if ARCHIVO.exists() else _desde_env()
        nueva = [c for c in lista if c["id"] != cid]
        if len(nueva) == len(lista):
            raise KeyError(cid)
        _guardar_lista(nueva)
        return next(c for c in lista if c["id"] == cid)
