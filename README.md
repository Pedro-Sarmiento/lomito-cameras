<img src="assets/icon.svg" width="64" height="64" alt="">

# lomito_cameras

Las cámaras EZVIZ de casa en una página propia. React + Django + go2rtc, en Docker.

## Ponerlo en marcha

1. `cp .env.example .env` y rellénalo: contraseña de la página, IPs locales, números de serie y códigos de las cámaras.
2. `docker compose up -d --build`
3. Abre `http://localhost:8080`, o `http://IP-DEL-MAC:8080` desde otro aparato de casa.

Para ver la cámara de batería (Terreno) y girar cualquiera, inicia sesión en EZVIZ una vez:

    docker compose exec back python manage.py ezviz_login

Guarda la sesión, no la contraseña. Si algún día deja de verse, repite el comando.

## Cómo funciona

- **Puerta y Entrada Garaje (H8c):** directo por la red local (RTSP).
- **Terreno (CB8c):** por la nube de EZVIZ. Encendida hasta que la apagas con su botón; encendida gasta batería.
- **Girar:** pulsa una cámara para ponerla en grande y mantén pulsada una flecha, o pulsa un punto de la imagen para centrarlo.
- **Sirena:** con la cámara en grande, mantén pulsado su botón 2 s. Un toque la para; si no, se corta sola a los 60 s. Va por la nube de EZVIZ, también en las H8c.
- **Hablar:** con la cámara en grande, mantén pulsado el micrófono, habla y suelta: suena al soltar (50 s como mucho). El navegador solo da el micrófono en `localhost` o por https (`tailscale serve 8080`).
- **Ajustes** (el icono de los mandos): foco, seguir lo que se mueve, visión nocturna, detección y su horario, posiciones guardadas, mensajes de voz y fotos de los avisos. Las posiciones son las mismas que en la app de EZVIZ.
- **Horario de detección:** lo lleva este servidor (las cámaras rechazan cambiar el suyo), así que tiene que estar encendido.

En `go2rtc.yaml`, las H8c van solo con vídeo (`#media=video`): con el sonido abierto no dejan hablar por ellas.

Las IP y números de serie de las cámaras van en `.env`: reserva las IP en el router para que no cambien.
Los nombres se cambian en `back/camaras/config.py`.

No abras el puerto 8080 en el router. Desde fuera de casa, entra por Tailscale.

## Despliegue automático

Los pushes normales a `main` no despliegan. Para desplegar una versión definitiva en el servidor:

    git tag v1.0.0
    git push origin v1.0.0

## Tests

    docker compose exec back python manage.py test
