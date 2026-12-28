#!/bin/bash
# Deja este Mac de pantalla fija. Se puede repetir sin problema.
set -euo pipefail

if [ "${1:-}" = root ]; then # se llama a sí mismo con sudo; la contraseña llega por la entrada
  IFS= read -r clave
  pmset -c sleep 0 displaysleep 0 disksleep 0
  pmset -a acwake 1 # si se durmió con la batería, despierta al volver la luz
  pmset repeat wakeorpoweron MTWRFSU 07:00:00
  # Formato de macOS para entrar solo: XOR con clave fija, relleno a múltiplos de 12.
  (umask 077; printf %s "$clave" | perl -0777 -ne '
    my @k = (125,137,82,35,210,188,221,234,163,185,31);
    my @c = (unpack("C*", $_), (0) x (12 - length($_) % 12));
    binmode STDOUT; print pack("C*", map { $c[$_] ^ $k[$_ % 11] } 0..$#c)' > /etc/kcpassword)
  chmod 600 /etc/kcpassword
  defaults write /Library/Preferences/com.apple.loginwindow autoLoginUser "$2"
  exit
fi

aqui=$(cd "$(dirname "$0")" && pwd)
if fdesetup status | grep -q 'is On'; then
  echo 'FileVault está activado: macOS no deja entrar solo. Desactívalo antes.' >&2
  exit 1
fi
IFS= read -rsp 'Contraseña de este Mac: ' clave; echo
# Una línea para sudo (que así la comprueba) y otra para la parte de root.
printf '%s\n%s\n' "$clave" "$clave" | sudo -k -S -p '' bash "$aqui/instalar.sh" root "$USER"

defaults -currentHost write com.apple.screensaver idleTime -int 0

agente="$HOME/Library/LaunchAgents/lomito.pantalla.plist"
mkdir -p "$(dirname "$agente")"
cat > "$agente" <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>Label</key><string>lomito.pantalla</string>
  <key>ProgramArguments</key><array><string>/bin/bash</string><string>$aqui/pantalla.sh</string></array>
  <key>RunAtLoad</key><true/>
  <!-- Si se cae, vuelve; si se sale con Cmd+Q, no. -->
  <key>KeepAlive</key><dict><key>SuccessfulExit</key><false/></dict>
  <key>ProcessType</key><string>Interactive</string>
</dict></plist>
PLIST
plutil -lint -s "$agente"
launchctl bootout "gui/$UID/lomito.pantalla" 2>/dev/null || true
launchctl bootstrap "gui/$UID" "$agente"
echo 'Listo.'
