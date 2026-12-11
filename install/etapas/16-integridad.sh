#!/usr/bin/env bash
# Integridad de archivos (AIDE) y creacion de la base. Espera el cierre de la cuenta inicial
# datos:
source "$(dirname "${BASH_SOURCE[0]}")/../lib.sh"

C=$REPO_DIR/configs
S=$REPO_DIR/scripts
ETC=$ROOT/etc/wv-vpn
WVAIDE=$ROOT/usr/local/sbin/wv-aide

# la base es la foto del sistema ya terminado: crear administradores y cerrar la cuenta lo cambia
if cuenta_abierta; then
  printf '\n   Todavia no se crea la base de integridad: la cuenta inicial sigue abierta.\n'
  printf '   1. sudo wv-app: crear el primer usuario administrador y su cuenta de administracion (si aun no existen).\n'
  printf '   2. Entrar por SSH como ese administrador y cerrar la cuenta inicial (sudo wv-app, Servidor > Instalacion).\n'
  printf '   3. En esa sesion: sudo wv-install --etapa 16 y despues sudo wv-install --etapa 17\n'
  exit "$WAIT_CODE"
fi

paso "Comprobar la auditoria tras el reinicio"
auditoria_en_arranque || fallo "falta reiniciar el servidor (sudo reboot) antes de crear la base"
wanted=$(cat "$ROOT"/etc/audit/rules.d/6[01]-wv*.rules | grep -c '^-a ')
loaded=$(auditctl -l | grep -cE '^-[aw] ') || true
[ "$loaded" -ge "$wanted" ] || fallo "hay $loaded reglas de auditoria cargadas y se esperaban $wanted"
ok "$loaded reglas cargadas"

paso "Programa y configuracion"
instalar_programa 750 "$S/wv-aide.py" /usr/local/sbin/wv-aide
[ -e "$ETC/aide.json" ] || install -m 640 "$C/aide/aide.json" "$ETC/aide.json"
"$WVAIDE" apply || fallo "wv-aide no pudo aplicar su configuracion"
systemctl reset-failed dailyaidecheck.service dailyaidecheck-buildcache.service 2>/dev/null || true
ok "aplicada"

paso "Base de integridad (puede tardar varios minutos)"
if [ -e "$ROOT/var/lib/aide/aide.db" ]; then
  # nunca se rehace sola: aceptar cambios es una decision de quien administra
  aviso "ya existe una base y se conserva: para renovarla, sudo wv-aide review y sudo wv-aide accept"
else
  "$WVAIDE" init || fallo "no se pudo crear la base"
  ok "creada"
fi
