#!/bin/sh
# Lanzador de la app de administracion (Rich + questionary). Se instala como /usr/local/sbin/wv-app.
# -B: Python no escribe archivos de cache en /opt/watchtower (AIDE los marcaria como cambios);
# los .pyc se generan una sola vez al instalar.
[ "$(id -u)" = 0 ] || { echo "ERROR: ejecute con sudo: sudo wv-app" >&2; exit 1; }
APP=${WV_APP_DIR:-/opt/watchtower/app}
[ -x "$APP/venv/bin/python" ] || { echo "ERROR: la app no esta instalada: sudo wv-install --etapa 08" >&2; exit 1; }
exec "$APP/venv/bin/python" -B "$APP/app.py" "$@"
