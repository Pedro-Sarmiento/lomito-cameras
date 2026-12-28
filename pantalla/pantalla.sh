#!/bin/bash
# Lo lanza launchd al entrar en el usuario: Docker, esperar a la página y Chrome a pantalla completa.
export PATH="/usr/local/bin:$PATH"
docker info >/dev/null 2>&1 || open -ga Docker
until curl -fs -o /dev/null http://localhost:8080/login/; do sleep 3; done
# Perfil aparte: no toca el Chrome normal y recuerda la sesión.
exec "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome" --kiosk \
  --user-data-dir="$HOME/Library/Application Support/lomito-pantalla" \
  --no-first-run --no-default-browser-check --disable-session-crashed-bubble \
  http://localhost:8080/
