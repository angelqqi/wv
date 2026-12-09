#!/usr/bin/env bash
# Herramienta de cuentas (wv-vpn), menu y app de administracion, cambio de red (wv-setip) carpetas por area y reglas de firewall
# datos: initial_account
source "$(dirname "${BASH_SOURCE[0]}")/../lib.sh"

C=$REPO_DIR/configs
S=$REPO_DIR/scripts
SBIN=$ROOT/usr/local/sbin
ETC=$ROOT/etc/wv-vpn

paso "Paquetes"
apt_wv install whiptail qrencode python3 python3-venv
ok "instalados"

paso "Programas"
# modulo comun de todas las herramientas wv-*: se instala junto a ellas (el instalador deja cada programa en un solo lugar)
instalar_programa 640 "$S/wv_common.py" /usr/local/lib/wv-vpn/wv_common.py
instalar_programa 750 "$S/wv-vpn.py" /usr/local/sbin/wv-vpn
instalar_programa 750 "$S/wv-app.sh" /usr/local/sbin/wv-app
instalar_programa 750 "$S/wv-setip.sh" /usr/local/sbin/wv-setip
instalar_programa 750 "$S/wv-internet.sh" /usr/local/sbin/wv-internet
instalar_programa 750 "$S/wv-restaurar.py" /usr/local/sbin/wv-restaurar
# puntos de restauracion: los ajustes del usuario nunca se pisan
[ -e "$ETC/restaurar.json" ] || install -D -m 640 "$C/restaurar/restaurar.json" "$ETC/restaurar.json"
instalar_programa 644 "$C/wv-vpn/wordlist-es.txt" /usr/local/share/wv-vpn/wordlist-es.txt
instalar_programa 644 "$C/wv-vpn/NOTICE.txt" /usr/local/share/wv-vpn/NOTICE.txt
# acceso desde internet: apagado por defecto; los ajustes del usuario nunca se pisan
[ -e "$ETC/internet.json" ] || install -D -m 600 "$C/wv-vpn/internet.json" "$ETC/internet.json"
install -m 644 "$C/system/wv-internet-ddns.service" "$C/system/wv-internet-ddns.timer" "$ROOT/etc/systemd/system/"
systemctl daemon-reload
ok "wv-vpn, wv-app, wv-setip, wv-internet y wv-restaurar"

paso "App de administracion"
# Textual no viene en Ubuntu en la version que usa la app: va en un entorno aislado con versiones y huellas fijas
# (configs/app/requirements.txt). Los .pyc se generan ahora; el lanzador arranca con -B para no escribir mas.
APP=$OPT/app
install -d -m 755 "$APP"
for f in app.py constantes.py datos.py entrega.py paleta.py ventanas.py estilo.tcss; do install -m 644 "$REPO_DIR/app/$f" "$APP/$f"; done
install -d -m 755 "$APP/vistas"
for f in "$REPO_DIR"/app/vistas/*.py; do install -m 644 "$f" "$APP/vistas/$(basename "$f")"; done
[ -x "$APP/venv/bin/python" ] || python3 -m venv "$APP/venv" || fallo "no se pudo crear el entorno de la app (falta python3-venv)"
"$APP/venv/bin/python" -m pip install --quiet --disable-pip-version-check --require-hashes --no-deps --retries 3 \
  -r "$C/app/requirements.txt" || fallo "no se pudo instalar Textual (sin internet o huella distinta): vuelva a ejecutar sudo wv-install"
"$APP/venv/bin/python" -m compileall -q "$APP" || fallo "no se pudo precompilar la app"
chmod -R go-w "$APP"
ok "sudo wv-app"

paso "Configuracion"
install -d -m 750 "$ETC"
# roles.json y wv.conf se cambian despues en cada instalacion: si existen no se pisan
[ -e "$ETC/roles.json" ] || install -m 640 "$C/wv-vpn/roles.json" "$ETC/roles.json"
account=$(cfg initial_account)
if [ ! -e "$ETC/wv.conf" ]; then
  sed -E "s/^breakglass *=.*/breakglass = $account/" "$C/wv-vpn/wv.conf" > "$ETC/wv.conf"
  chmod 640 "$ETC/wv.conf"
fi
grep -qE "^breakglass = $account$" "$ETC/wv.conf" ||
  aviso "$ETC/wv.conf indica otra cuenta inicial; no se cambio"
install -m 640 "$C/wv-vpn/webmin-modules.list" "$ETC/webmin-modules.list"
install -D -m 644 "$C/wv-vpn/logrotate" "$ROOT/etc/logrotate.d/wv-vpn"
if [ ! -e "$ROOT/var/log/wv-vpn.log" ]; then
  install -m 640 /dev/null "$ROOT/var/log/wv-vpn.log"
  chown root:adm "$ROOT/var/log/wv-vpn.log"
fi
install -d -m 700 "$ROOT/root/wv-vpn-out"
ok "aplicada"

paso "Carpetas de cada rol y area"
"$SBIN/wv-vpn" shares-sync --yes || fallo "no se pudieron preparar las carpetas compartidas"
ok "listas"

paso "Reglas de firewall de la VPN"
"$SBIN/wv-vpn" fw-sync || fallo "no se pudieron crear las reglas por rol"
"$SBIN/wv-vpn" roles || fallo "wv-vpn no puede leer los roles"
ok "listas (la revision completa, wv-vpn check, se hace al final de la instalacion)"
