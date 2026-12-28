import json
import subprocess
import tempfile
from pathlib import Path
from unittest.mock import patch

from django.contrib.auth.models import User
from django.test import SimpleTestCase, TestCase

from pyezvizapi.exceptions import EzvizApiError

from camaras import config, detector, horarios, voz
from camaras.ezviz import _orden, centrar, mover, sin_contador


@patch("camaras.go2rtc.asegurar")
@patch("camaras.go2rtc.registrar")
@patch("camaras.go2rtc.borrar")
@patch("camaras.ezviz.hay_sesion", return_value=False)
class Acceso(TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self._patch_archivo = patch.object(config, "ARCHIVO", Path(self._tmp.name, "camaras.json"))
        self._patch_archivo.start()
        config._guardar_lista([
            {"id": "puerta", "nombre": "Puerta principal", "tipo": "rtsp", "ip": "192.0.2.10", "code": "ABCDEF", "serie": "TESTPUERTA"},
            {"id": "camara2", "nombre": "Entrada Garaje", "tipo": "rtsp", "ip": "192.0.2.11", "code": "", "serie": "TESTCAM2"},
            {"id": "terreno", "nombre": "Terreno arriba", "tipo": "nube", "ip": "", "code": "", "serie": "TESTTERRENO"},
        ])

    def tearDown(self):
        self._patch_archivo.stop()
        self._tmp.cleanup()

    def pedir(self, uri, auth="/auth"):
        return self.client.get(auth, headers={"X-Forwarded-Uri": uri}).status_code

    def entrar(self):
        self.client.force_login(User.objects.create_user("ana"))

    def test_sin_sesion_no_pasa_nada(self, *_):
        self.assertEqual(self.pedir("/"), 302)
        self.assertEqual(self.pedir("/api/camaras"), 401)
        self.assertEqual(self.pedir("/api/ws?src=puerta", "/auth/video"), 401)
        self.assertEqual(self.client.get("/api/camaras").status_code, 401)
        self.assertEqual(self.client.get("/api/personas").status_code, 401)

    def test_con_sesion_solo_nuestras_camaras(self, *_):
        self.entrar()
        self.assertEqual(self.pedir("/"), 204)
        self.assertEqual(self.pedir("/api/ws?src=puerta", "/auth/video"), 204)
        for mala in (
            "/api/ws",
            "/api/ws?src=",
            "/api/ws?src=camara2",  # sin código
            "/api/ws?src=rtsp://otra/cosa",
            "/api/ws?src=puerta&src=rtsp://otra/cosa",
            "/api/ws?src=rtsp://otra/cosa&src=puerta",
            "/api/ws?src=puerta&name=x",
            "/api/%77s?src=rtsp://otra/cosa",
        ):
            self.assertEqual(self.pedir(mala, "/auth/video"), 403, mala)

    def test_lista(self, *_):
        self.entrar()
        camaras = self.client.get("/api/camaras").json()
        self.assertEqual(
            {c["id"]: c["lista"] for c in camaras},
            {"puerta": True, "camara2": False, "terreno": False},
        )
        # El código secreto nunca se expone en la respuesta JSON.
        self.assertTrue(all("code" not in c for c in camaras))

    def test_crud_varias_camaras(self, _, borrar_stream, registrar_stream, _asegurar):
        self.assertEqual(self.client.post("/api/camaras", "{}", content_type="application/json").status_code, 401)
        self.entrar()
        # Añadir 10 cámaras más sin límite y con ids únicos
        for i in range(1, 11):
            r = self.client.post(
                "/api/camaras",
                json.dumps({"nombre": f"Patio {i}", "tipo": "rtsp", "ip": f"192.0.2.{20 + i}", "code": "SECRET1", "serie": f"SERIE00{i}"}),
                content_type="application/json",
            )
            self.assertEqual(r.status_code, 201)
            self.assertNotIn("code", r.json())
        self.assertEqual(len(self.client.get("/api/camaras").json()), 13)
        self.assertEqual(registrar_stream.call_count, 10)

        # Editar sin mandar code conserva el anterior
        r = self.client.put(
            "/api/camaras/patio_1",
            json.dumps({"nombre": "Patio Norte", "tipo": "rtsp", "ip": "192.0.2.99", "code": "", "serie": "SERIE001"}),
            content_type="application/json",
        )
        self.assertEqual(r.status_code, 200)
        self.assertEqual(config.obtener("patio_1")["code"], "SECRET1")
        self.assertEqual(config.obtener("patio_1")["ip"], "192.0.2.99")

        # IP inválida rechazada
        bad = self.client.post(
            "/api/camaras",
            json.dumps({"nombre": "Mala", "tipo": "rtsp", "ip": "192.0.2.1/bad", "code": "ABCDEF"}),
            content_type="application/json",
        )
        self.assertEqual(bad.status_code, 400)

        # Borrar cámara y limpiar stream
        r = self.client.delete("/api/camaras/patio_1")
        self.assertEqual(r.status_code, 200)
        borrar_stream.assert_called_with("patio_1")
        self.assertIsNone(config.obtener("patio_1"))

    @patch("camaras.ezviz.mover", return_value=True)
    def test_mover(self, mover, *_):
        self.assertEqual(self.client.post("/api/mover/puerta/UP/START").status_code, 401)
        self.entrar()
        self.assertEqual(self.client.get("/api/mover/puerta/UP/START").status_code, 405)
        self.assertEqual(self.client.post("/api/mover/otra/UP/START").status_code, 404)
        self.assertEqual(self.client.post("/api/mover/puerta/ZOOMIN/START").status_code, 404)
        mover.assert_not_called()
        self.assertEqual(self.client.post("/api/mover/puerta/UP/START").json(), {"UP": True})
        mover.assert_called_once_with("TESTPUERTA", "UP", "START")

    @patch("camaras.ezviz.centrar", return_value={"LEFT": False})
    def test_centrar(self, centrar, *_):
        self.assertEqual(self.client.post("/api/centrar/puerta?x=0.2&y=0.5").status_code, 401)
        self.entrar()
        for mala in ("", "?x=0.2", "?x=2&y=0", "?x=nan&y=0", "?x=a&y=0"):
            self.assertEqual(self.client.post("/api/centrar/puerta" + mala).status_code, 400, mala)
        centrar.assert_not_called()
        self.assertEqual(self.client.post("/api/centrar/puerta?x=0.2&y=0.5").json(), {"LEFT": False})
        centrar.assert_called_once_with("TESTPUERTA", 0.2, 0.5)

    @patch("camaras.ezviz._ptz")
    def test_sirena(self, camara, *_):
        self.assertEqual(self.client.post("/api/sirena/puerta/START").status_code, 401)
        self.entrar()
        self.assertEqual(self.client.get("/api/sirena/puerta/START").status_code, 405)
        self.assertEqual(self.client.post("/api/sirena/otra/START").status_code, 404)
        self.assertEqual(self.client.post("/api/sirena/puerta/1").status_code, 404)
        camara.sound_alarm.assert_not_called()
        self.assertEqual(self.client.post("/api/sirena/puerta/START").status_code, 200)
        camara.sound_alarm.assert_called_with("TESTPUERTA", 2)
        self.assertEqual(self.client.post("/api/sirena/puerta/STOP").status_code, 200)
        camara.sound_alarm.assert_called_with("TESTPUERTA", 1)

    @patch("camaras.ezviz._ptz")
    def test_ajustar(self, camara, *_):
        self.assertEqual(self.client.post("/api/ajustes/puerta/foco/1").status_code, 401)
        self.entrar()
        for mala in ("otra/foco/1", "puerta/foco/2", "puerta/vision/3", "puerta/otro/1"):
            self.assertEqual(self.client.post(f"/api/ajustes/{mala}").status_code, 404, mala)
        camara.set_switch.assert_not_called()
        self.assertEqual(self.client.post("/api/ajustes/puerta/foco/1").status_code, 200)
        camara.set_switch.assert_called_once_with("TESTPUERTA", 303, 1)

    def test_foto_solo_las_nuestras(self, *_):
        self.assertEqual(self.client.get("/api/foto/x").status_code, 401)
        self.entrar()
        self.assertEqual(self.client.get("/api/foto/x").status_code, 404)

    @patch("camaras.ezviz._ptz")
    def test_movimiento(self, camara, *_):
        self.assertEqual(self.client.get("/api/movimiento/terreno").status_code, 401)
        self.entrar()
        self.assertEqual(self.client.get("/api/movimiento/otra").status_code, 404)
        camara.get_alarminfo.return_value = {"alarms": [
            {"alarmStartTime": 9, "picUrl": ""},  # desconexión: no es movimiento
            {"alarmStartTime": 7, "picUrl": "https://x"},
        ]}
        with patch.dict("camaras.ezviz._ultimos", clear=True):
            for _ in range(3):
                self.assertEqual(self.client.get("/api/movimiento/terreno").json()["hora"], 7)
        camara.get_alarminfo.assert_called_once()  # varias pantallas, una sola pregunta

    @patch("camaras.horarios.ezviz.ajustar")
    def test_horario(self, ajustar, *_):
        self.entrar()
        with tempfile.TemporaryDirectory() as d, patch.object(horarios, "ARCHIVO", Path(d, "h.json")):
            for mala in ("", "?desde=22:00", "?desde=24:00&hasta=07:00", "?desde=07:00&hasta=07:00"):
                self.assertEqual(self.client.post("/api/horario/puerta" + mala).status_code, 400, mala)
            self.assertEqual(self.client.post("/api/horario/puerta?desde=22:00&hasta=07:00").status_code, 200)
            self.assertEqual(horarios.leer(), {"TESTPUERTA": ["22:00", "07:00"]})
            ajustar.reset_mock()
            horarios._aplicado.clear()
            for ahora in ("21:59", "21:59", "22:00", "00:00", "06:59", "07:00"):
                horarios.aplicar(ahora)
            self.assertEqual([c.args[2] for c in ajustar.call_args_list], [0, 1, 0])  # solo los cambios
            self.client.delete("/api/horario/puerta")
            self.assertEqual(horarios.leer(), {})

    @patch("camaras.voz.decir")
    def test_mensajes(self, decir, *_):
        self.assertEqual(self.client.post("/api/hablar/puerta").status_code, 401)
        self.entrar()
        webm = subprocess.run(
            "ffmpeg -v error -f lavfi -i sine -t 1 -c:a libopus -f webm -".split(), capture_output=True, check=True
        ).stdout
        with tempfile.TemporaryDirectory() as d, patch.object(voz, "MENSAJES", Path(d, "m")):
            ruta = f"/api/mensajes?nombre={voz.quote('../¿Quién es?')}"
            self.assertEqual(self.client.post(ruta, b"nada", content_type="audio/webm").status_code, 400)
            self.assertEqual(self.client.post(ruta, webm, content_type="audio/webm").status_code, 200)
            self.assertEqual(len(voz.mensajes()), 1)
            self.assertEqual(len(list(Path(d, "m").iterdir())), 1)  # el nombre no se sale de la carpeta
            self.assertEqual(self.client.post("/api/hablar/puerta?nombre=otro").status_code, 404)
            self.assertEqual(self.client.post(ruta.replace("mensajes", "hablar/puerta")).status_code, 200)
            tramas = list(voz.iter_hcnetsdk_talk_aac_frames(voz.io.BytesIO(decir.call_args.args[1])))
            self.assertGreater(len(tramas), 15)
            self.client.delete(ruta)
            self.assertEqual(voz.mensajes(), [])


class Mover(SimpleTestCase):
    @patch("camaras.ezviz.threading.Timer")
    @patch("camaras.ezviz._orden")
    def test_siempre_hay_freno(self, orden, timer):
        orden.side_effect = OSError
        with self.assertRaises(OSError):
            mover("X", "UP", "START")
        timer.return_value.start.assert_called_once()  # armado aunque falle arrancar
        with self.assertRaises(OSError):
            mover("X", "UP", "STOP")
        timer.return_value.cancel.assert_not_called()  # y sigue si falla parar
        orden.side_effect = None
        mover("X", "UP", "STOP")
        timer.return_value.cancel.assert_called_once()


class Centrar(SimpleTestCase):
    @patch("camaras.ezviz.time.sleep")
    @patch("camaras.ezviz.mover")
    def test_un_eje_en_el_tope_no_impide_el_otro(self, mover, sleep):
        mover.side_effect = [True, False, False, False]
        self.assertEqual(centrar("X", 0.1, 0.9), {"LEFT": True, "DOWN": False})
        self.assertEqual(
            [c.args[1:] for c in mover.call_args_list],
            [("LEFT", "START"), ("LEFT", "STOP"), ("DOWN", "START"), ("DOWN", "STOP")],
        )
        sleep.assert_called_once()
        self.assertAlmostEqual(sleep.call_args.args[0], 0.39 / 0.49)

    @patch("camaras.ezviz._ptz")
    def test_el_tope_no_es_un_fallo(self, ptz):
        ptz.ptz_control.side_effect = EzvizApiError("Could not control PTZ: response code=1310735")
        self.assertTrue(_orden("X", "UP", "START"))
        ptz.ptz_control.assert_called_once()


class Detector(SimpleTestCase):
    def test_quien_esta(self):
        with patch.dict(detector._vistas, clear=True), patch.object(detector, "_pedido"):
            detector.anotar("a", True, 100)
            self.assertEqual(detector.presentes(100), [])  # una imagen suelta no basta
            detector.anotar("a", True, 101)
            detector.anotar("b", True, 104)
            detector.anotar("b", True, 105)
            detector.anotar("a", False, 106)
            detector.anotar("a", True, 107)  # sigue siendo la misma visita
            self.assertEqual(detector.presentes(108), ["b", "a"])  # primero la última en llegar
            self.assertEqual(detector.presentes(121), ["a"])
            self.assertEqual(detector.presentes(130), [])

    def test_en_una_imagen_vacia_no_hay_nadie(self):
        self.assertFalse(detector.cargar()(bytes([128]) * detector.BYTES))


class Contador(SimpleTestCase):
    def test_quita_la_marca_falsa_y_nada_mas(self):
        cabecera, video = b"\0\0\1\xba" + bytes(9) + b"\xfe", b"\0\0\1\xe0video"
        self.assertEqual(
            sin_contador(cabecera + b"\xff\xff\0\0\1\xbe" + video),
            cabecera + b"\xff" * 6 + video,
        )
