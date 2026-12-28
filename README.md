<img src="assets/icon.svg" width="64" height="64" alt="">

# lomito_cameras

Las cámaras EZVIZ de casa en una página propia. React + Django + go2rtc, en Docker.

## Ponerlo en marcha

1. `cp .env.example .env` y rellénalo con el usuario y la contraseña de la página.
2. `docker compose up -d --build`
3. Abre `http://localhost:8080`, inicia sesión y pulsa **+** (abajo a la derecha) para añadir todas las cámaras que quieras (locales por RTSP o de batería por nube EZVIZ).

Para ver la cámara de batería (Terreno) y girar cualquiera, inicia sesión en EZVIZ una vez:

    docker compose exec back python manage.py ezviz_login

Guarda la sesión, no la contraseña. Si algún día deja de verse, repite el comando.

## Cómo funciona

- **Cámaras ilimitadas:** añádelas, edítalas o bórralas desde el botón **+** sin reiniciar Docker. Se guardan en el volumen persistente `/datos/camaras.json` (fuera de Git) y se sincronizan automáticamente con `go2rtc`.
- **Cámaras locales (RTSP, ej. H8c):** directo por la red local, solo vídeo (`#media=video`) para no bloquear el audio bidireccional.
- **Cámaras de batería (nube EZVIZ, ej. CB8c):** se encienden 30 s cada 10 minutos, 1 minuto cuando detectan algo y 5 minutos al ponerlas en grande. El resto del tiempo se ve la última imagen, con su hora. El aviso necesita la detección de movimiento activada en los ajustes. Con su botón se apagan del todo.
- **Personas:** en pantalla ancha, la cámara en la que aparece alguien se pone en grande sola y vuelve a su sitio cuando se va (15 s sin verlo). En las locales lo mira este servidor con [YOLOX](https://github.com/Megvii-BaseDetection/YOLOX) (`back/camaras/detector.py`), dos imágenes por segundo y solo mientras haya una pantalla abierta; en las de batería vale el aviso de EZVIZ. Lo que elijas a mano no se mueve hasta que pasan 5 minutos sin tocar nada. Si se pone en grande sin haber nadie, sube `UMBRAL`.
- **Girar:** pulsa una cámara para ponerla en grande y mantén pulsada una flecha, o pulsa un punto de la imagen para centrarlo.
- **Sirena:** con la cámara en grande, mantén pulsado su botón 2 s. Un toque la para; si no, se corta sola a los 60 s. Va por la nube de EZVIZ, también en las H8c.
- **Hablar:** con la cámara en grande, mantén pulsado el micrófono, habla y suelta: suena al soltar (50 s como mucho). El navegador solo da el micrófono en `localhost` o por https (`tailscale serve 8080`).
- **Ajustes** (el icono de los mandos): foco, seguir lo que se mueve, visión nocturna, detección y su horario, posiciones guardadas, mensajes de voz y fotos de los avisos. Las posiciones son las mismas que en la app de EZVIZ.
- **Horario de detección:** lo lleva este servidor (las cámaras rechazan cambiar el suyo), así que tiene que estar encendido.

Reserva en el router las IP locales de tus cámaras RTSP para que no cambien.

No abras el puerto 8080 en el router. Desde fuera de casa, entra por Tailscale.

## Despliegue automático

Los pushes normales a `main` no despliegan. Para desplegar una versión definitiva en el servidor:

    git tag v1.0.0
    git push origin v1.0.0

## Pantalla fija (macOS)

En el Mac que se queda puesto con las cámaras, una vez:

    bash pantalla/instalar.sh

Pide la contraseña del Mac. Enchufado no se duerme, entra solo en tu usuario al encenderse y abre las cámaras a pantalla completa. La primera vez hay que entrar en la página. Para salir, Cmd+Q; vuelve en el siguiente arranque.

- El inicio automático guarda la contraseña del Mac en `/etc/kcpassword`, apenas disimulada: quien tenga el Mac entra en tu usuario.
- Sustituye los encendidos y apagados programados del Mac por un encendido diario a las 7:00, por si un apagón largo agota la batería.

Con un Docker Desktop antiguo (4.6), las conexiones que pasan 5 minutos quietas se quedan bloqueadas y la cámara de batería no conecta. Con Docker cerrado, pon `"vpnKitMaxPortIdleTime": 31536000` en `~/Library/Group Containers/group.com.docker/settings.json`.

Para deshacerlo: `launchctl unload ~/Library/LaunchAgents/lomito.pantalla.plist`, borra ese archivo, desactiva el inicio automático en Preferencias > Usuarios, y `sudo pmset restoredefaults`.

## Tests

    docker compose exec back python manage.py test
