#!/usr/bin/env bash
# AppArmor: Samba confinado en modo estricto
# datos:
source "$(dirname "${BASH_SOURCE[0]}")/../lib.sh"

C=$REPO_DIR/configs
D=$ROOT/etc/apparmor.d
SMB=$ROOT/etc/samba/smb.conf

paso "Paquetes"
apt_wv install apparmor-utils apparmor-profiles
ok "instalados"

paso "Perfiles"
[ -e "$D/usr.sbin.smbd" ] && [ -e "$D/who" ] || fallo "faltan los perfiles de Samba o de who en $D"
install -D -m 644 "$C/apparmor/local-who" "$D/local/who"
apparmor_parser -r "$D/who" || fallo "no se pudo cargar el perfil de who"
# si ya estaban cargados en modo de aviso, pasan a estricto
aa-enforce "$D/usr.sbin.smbd" >/dev/null || fallo "no se pudo poner Samba en modo estricto"
# los permisos de las carpetas solo se regeneran si smb.conf es mas nuevo que lo generado
touch "$SMB"
systemctl restart smbd
sleep 3
ok "cargados"

paso "Comprobacion"
systemctl is-active --quiet smbd || fallo "Samba no quedo activo (journalctl -u smbd; journalctl -k | grep DENIED)"
aa-status --json | python3 -c 'import json,sys; sys.exit(json.load(sys.stdin)["profiles"].get("smbd") != "enforce")' ||
  fallo "el perfil de Samba no esta en modo estricto (sudo aa-status)"
grep -q '/srv/samba/' "$D/samba/smbd-shares" 2>/dev/null ||
  fallo "AppArmor no tiene permiso sobre las carpetas compartidas ($D/samba/smbd-shares)"
ss -Hltn 'sport = :445' | grep -q ':445' || fallo "Samba no escucha en el puerto 445"
ok "Samba en modo estricto"
