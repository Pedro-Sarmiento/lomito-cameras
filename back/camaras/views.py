import json
import logging
import re
from functools import wraps
from subprocess import CalledProcessError
from urllib.parse import urlsplit

from django.core.exceptions import BadRequest
from django.http import Http404, HttpResponse, JsonResponse, StreamingHttpResponse
from django.shortcuts import redirect
from django.views.decorators.csrf import ensure_csrf_cookie
from django.views.decorators.http import require_http_methods

from . import config, detector, ezviz, go2rtc, horarios, voz

log = logging.getLogger(__name__)


def auth(request):
    """Caddy pregunta aquí antes de servir cualquier cosa."""
    if request.user.is_authenticated:
        return HttpResponse(status=204)
    api = request.headers.get("X-Forwarded-Uri", "").startswith("/api/")
    return HttpResponse(status=401) if api else redirect("/login/")


def auth_video(request):
    """go2rtc abre cualquier URL que reciba en src: solo pasan nuestras cámaras."""
    if not request.user.is_authenticated:
        return HttpResponse(status=401)
    consulta = urlsplit(request.headers.get("X-Forwarded-Uri", "")).query
    permitidas = {f"src={c['id']}": c for c in config.listar() if config.lista_para_ver(c)}
    camara = permitidas.get(consulta)
    if not camara:
        return HttpResponse(status=403)
    go2rtc.asegurar(camara)
    return HttpResponse(status=204)


def api(*metodos):
    """Exige haber entrado, cambia el id de la cámara por su serie y responde en JSON."""

    def decorar(vista):
        @require_http_methods(metodos)
        @wraps(vista)
        def envuelta(request, id=None, **datos):
            if not request.user.is_authenticated:
                return HttpResponse(status=401)
            if id is not None:
                camara = config.obtener(id)
                if not camara or not camara.get("serie"):
                    raise Http404
                datos["serie"] = camara["serie"]
            try:
                respuesta = vista(request, **datos)
            except (Http404, BadRequest):
                raise
            except Exception:
                log.exception("Falló %s", request.path)
                return HttpResponse(status=502)
            if isinstance(respuesta, HttpResponse):
                return respuesta
            return JsonResponse({} if respuesta is None else respuesta, safe=False)

        return envuelta

    return decorar


def _nombre(request):
    nombre = request.GET.get("nombre", "").strip()
    if not 1 <= len(nombre) <= 20:  # así cabe siempre como nombre de archivo
        raise BadRequest
    return nombre


def _publica(c):
    """Campos seguros para el navegador (nunca devuelve el código de verificación)."""
    return {
        "id": c["id"],
        "nombre": c["nombre"],
        "tipo": c.get("tipo", "rtsp"),
        "ip": c.get("ip", ""),
        "serie": c.get("serie", ""),
        "tiene_code": bool(c.get("code")),
        "bateria": c.get("tipo") == "nube",
        "mueve": bool(c.get("serie")) and ezviz.hay_sesion(),
        "lista": config.lista_para_ver(c),
    }


def _json_body(request):
    try:
        return json.loads(request.body or b"{}")
    except ValueError:
        raise BadRequest("JSON no válido")


@ensure_csrf_cookie
@api("GET", "POST")
def camaras(request):
    if request.method == "POST":
        try:
            camara = config.crear(_json_body(request))
        except ValueError as e:
            return JsonResponse({"error": str(e)}, status=400)
        go2rtc.registrar(camara)
        return JsonResponse(_publica(camara), status=201)
    return [_publica(c) for c in config.listar()]


@require_http_methods(["PUT", "DELETE"])
def camara_detalle(request, id):
    if not request.user.is_authenticated:
        return HttpResponse(status=401)
    if request.method == "DELETE":
        try:
            borrada = config.eliminar(id)
        except KeyError:
            raise Http404
        go2rtc.borrar(id)
        if borrada.get("serie"):
            horarios.guardar(borrada["serie"], None)
        return JsonResponse({})
    try:
        camara = config.actualizar(id, _json_body(request))
    except KeyError:
        raise Http404
    except ValueError as e:
        return JsonResponse({"error": str(e)}, status=400)
    go2rtc.registrar(camara)
    return JsonResponse(_publica(camara))


@api("POST")
def mover(request, serie, hacia, accion):
    if hacia not in ("UP", "DOWN", "LEFT", "RIGHT") or accion not in ("START", "STOP"):
        raise Http404
    return {hacia: ezviz.mover(serie, hacia, accion)}


@api("POST")
def centrar(request, serie):
    try:
        x, y = float(request.GET["x"]), float(request.GET["y"])
    except (KeyError, ValueError):
        raise BadRequest
    if not (0 <= x <= 1 and 0 <= y <= 1):
        raise BadRequest
    return ezviz.centrar(serie, x, y)


@api("POST")
def sirena(request, serie, accion):
    if accion not in ("START", "STOP"):
        raise Http404
    log.warning("Sirena %s %s (%s)", serie, accion, request.user)
    ezviz.sirena(serie, accion)


@api("GET")
def ajustes(request, serie):
    return ezviz.ajustes(serie) | {"horario": horarios.leer().get(serie), "mensajes": voz.mensajes()}


@api("GET")
def movimiento(request, serie):
    return ezviz.ultimo_aviso(serie)


@api("GET")
def personas(request):
    return detector.presentes()


@api("POST")
def ajustar(request, serie, que, valor):
    if que not in ezviz.AJUSTES or valor not in ezviz.AJUSTES[que][0]:
        raise Http404
    ezviz.ajustar(serie, que, valor)


@api("POST", "DELETE")
def horario(request, serie):
    if request.method == "DELETE":
        return horarios.guardar(serie, None)
    tramo = [request.GET.get("desde", ""), request.GET.get("hasta", "")]
    if tramo[0] == tramo[1] or not all(re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", h, re.A) for h in tramo):
        raise BadRequest
    horarios.guardar(serie, tramo)
    horarios.aplicar()


@api("POST")
def nueva_posicion(request, serie):
    if not request.body.startswith(b"\xff\xd8"):
        raise BadRequest
    ezviz.guardar_posicion(serie, _nombre(request), request.body)


@api("POST", "DELETE")
def posicion(request, serie, n):
    (ezviz.ir_a if request.method == "POST" else ezviz.borrar_posicion)(serie, n)


@api("GET")
def foto(request, clave):
    try:
        imagen = ezviz.foto(clave)
    except KeyError:
        raise Http404
    tipo = "image/png" if imagen.startswith(b"\x89PNG") else "image/jpeg"
    return HttpResponse(
        imagen,
        content_type=tipo,
        headers={"Cache-Control": "private, max-age=31536000", "X-Content-Type-Options": "nosniff"},
    )


def _grabacion(request):
    try:
        return voz.convertir(request.body)
    except CalledProcessError:
        raise BadRequest


@api("POST")
def hablar(request, serie):
    """Con ?nombre= suena un mensaje guardado; si no, lo que venga grabado."""
    if "nombre" in request.GET:
        try:
            aac = voz.leer(_nombre(request))
        except FileNotFoundError:
            raise Http404
    else:
        aac = _grabacion(request)
    voz.decir(serie, aac)


@api("POST", "DELETE")
def mensajes(request):
    nombre = _nombre(request)
    if request.method == "POST":
        return voz.guardar(nombre, _grabacion(request))
    try:
        voz.borrar(nombre)
    except FileNotFoundError:
        raise Http404


def stream_nube(request, id):
    """Solo lo lee go2rtc, y solo mientras alguien mira. Caddy no publica esta ruta."""
    camara = config.obtener(id)
    if not camara or camara.get("tipo") != "nube" or not camara.get("serie"):
        raise Http404

    def trozos():
        try:
            with ezviz.abrir_nube(camara["serie"], camara.get("code") or None) as video:
                trozo = video.read()
                # El vídeo puede pararse sin que se cierre la conexión: este hilo esperaría
                # siempre, y solo hay 8. Así read() falla y se cierra. La librería no lo ofrece,
                # es suyo por dentro: comprobarlo al subirla de versión.
                if trozo:
                    video._reader.settimeout(15)
                while trozo:
                    yield trozo
                    trozo = video.read()
        except Exception:
            log.exception("La cámara %s no dio vídeo", id)

    return StreamingHttpResponse(trozos(), content_type="video/mp2t")
