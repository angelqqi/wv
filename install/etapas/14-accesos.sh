#!/usr/bin/env bash
# Registro de accesos y avisos (wv-access, wv-mail). El correo queda desactivado
# datos:
source "$(dirname "${BASH_SOURCE[0]}")/../lib.sh"

C=$REPO_DIR/configs/access
S=$REPO_DIR/scripts
ETC=$ROOT/etc/wv-vpn

paso "Programas"
instalar_programa 750 "$S/wv-mail.py" /usr/local/sbin/wv-mail
instalar_programa 750 "$S/wv-access.py" /usr/local/sbin/wv-access
ok "wv-access y wv-mail"

paso "Configuracion"
install -d -m 750 "$ETC"
install -d -m 700 "$ROOT/var/lib/wv-access"
# se cambian despues desde el menu: si existen no se pisan
for f in access.json mail.json holidays.json mail-messages.json; do
  [ -e "$ETC/$f" ] || install -m 640 "$C/$f" "$ETC/$f"
done
if [ ! -e "$ROOT/var/log/wv-access.log" ]; then
  install -m 640 /dev/null "$ROOT/var/log/wv-access.log"
  chown root:adm "$ROOT/var/log/wv-access.log"
fi
install -D -m 644 "$C/logrotate" "$ROOT/etc/logrotate.d/wv-access"
install -D -m 644 "$C/wv-access.service" "$ROOT/etc/systemd/system/wv-access.service"
ok "aplicada"

paso "Revision periodica"
"$ROOT/usr/local/sbin/wv-access" apply || fallo "wv-access no pudo aplicar su configuracion"
bad=$("$ROOT/usr/local/sbin/wv-access" health) || fallo "wv-access no pudo revisarse"
[ -z "$bad" ] || fallo "wv-access informa: $bad"
ok "activa"
printf '   El correo de avisos se activa despues: sudo wv-app > Servidor > Correo de avisos\n'
