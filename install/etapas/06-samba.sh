#!/usr/bin/env bash
# Carpetas compartidas (Samba): carpetas de los roles fijos, configuracion estricta y firewall
# datos: interface address
source "$(dirname "${BASH_SOURCE[0]}")/../lib.sh"

C=$REPO_DIR/configs
SMB=$ROOT/etc/samba/smb.conf
SHARES=$ROOT/srv/samba

exigir_ip_actual
paso "Paquetes"
apt_wv install samba acl
# nmbd (nombres NetBIOS) no se usa: solo queda el puerto 445
systemctl disable --now nmbd 2>/dev/null || true
systemctl mask nmbd
ok "instalados"

paso "Disco de los archivos compartidos"
if grep -qE "^[^#[:space:]]+[[:space:]]+/srv/samba/?[[:space:]]" "$ROOT/etc/fstab" 2>/dev/null; then
  mountpoint -q "$SHARES" || fallo "/etc/fstab indica un disco para /srv/samba y no esta montado: revise el disco"
  ok "los archivos van en su propio disco"
else
  aviso "los archivos quedaran en el mismo disco que el sistema (ver la guia: disco de datos). Se continua."
fi

paso "Grupos y carpetas de los roles fijos"
# las areas de la empresa se crean despues, desde el menu
install -d -m 755 "$SHARES"
for g in sistemas direccion; do
  getent group "$g" >/dev/null || groupadd "$g"
  install -d "$SHARES/$g"
  chown "root:$g" "$SHARES/$g"
  chmod 2770 "$SHARES/$g"
done
ok "creados"

paso "Configuracion"
iface=$(cfg interface)
new=$(mktemp)
sed -E "s/^([[:space:]]*interfaces = lo )[^ ]+/\1$iface/" "$C/smb.conf" > "$new"
grep -qE "^[[:space:]]*interfaces = lo $iface " "$new" || fallo "no se pudo escribir la interfaz $iface en smb.conf"
# el archivo de las areas lo escribe wv-vpn: si ya existe no se toca
[ -e "$ROOT/etc/samba/wv-areas.conf" ] || install -D -m 644 /dev/null "$ROOT/etc/samba/wv-areas.conf"
testparm -s "$new" >/dev/null 2>&1 || fallo "la configuracion de Samba no es valida"
respaldar "$SMB"
install -D -m 644 "$new" "$SMB"
rm -f "$new"
install -D -m 644 "$C/smbd-after-openvpn.conf" "$ROOT/etc/systemd/system/smbd.service.d/after-openvpn.conf"
ok "aplicada"

paso "Bloqueo de la cuenta compartida: 3 fallos, 15 minutos"
pdbedit -P "bad lockout attempt" -C 3 >/dev/null
pdbedit -P "lockout duration" -C 15 >/dev/null
pdbedit -P "reset count minutes" -C 15 >/dev/null
ok "aplicado"

paso "Firewall y servicio"
regla_lan 445 tcp 'samba smb3'
systemctl daemon-reload
systemctl enable smbd
systemctl restart smbd
sleep 3
systemctl is-active --quiet smbd || fallo "Samba no quedo activo (systemctl status smbd)"
[ -n "$(ss -Hltn 'sport = :445')" ] || fallo "Samba no escucha en el puerto 445"
[ -z "$(ss -Hltn 'sport = :139')" ] || fallo "quedo abierto el puerto antiguo 139"
ok "Samba escucha solo en el puerto 445"
