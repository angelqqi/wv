#!/usr/bin/env bash
# Fail2ban: bloqueo de direcciones tras varios intentos fallidos (SSH, Webmin y VPN)
# datos: admin_pc
source "$(dirname "${BASH_SOURCE[0]}")/../lib.sh"

C=$REPO_DIR/configs
F=$ROOT/etc/fail2ban

paso "Paquetes"
apt_wv install fail2ban python3-systemd
ok "instalados"

paso "Reglas"
exempt=$(cfg admin_pc)
install -D -m 644 "$C/fail2ban-wv-openvpn.conf" "$F/filter.d/wv-openvpn.conf"
new=$(mktemp)
sed -E "s/ *@ADMIN_PC@/${exempt:+ $exempt}/" "$C/fail2ban-jail.local" > "$new"
respaldar "$F/jail.local"
install -m 644 "$new" "$F/jail.local"
rm -f "$new"
fail2ban-client -t >/dev/null || fallo "la configuracion de Fail2ban no es valida"
ok "aplicadas (direccion que nunca se bloquea: ${exempt:-ninguna, solo el propio servidor})"

paso "Servicio"
systemctl enable fail2ban
systemctl restart fail2ban
for _ in 1 2 3 4 5 6 7 8 9 10; do
  fail2ban-client ping >/dev/null 2>&1 && break
  sleep 1
done
jails=$(fail2ban-client status) || fallo "Fail2ban no quedo activo (journalctl -u fail2ban)"
for j in sshd webmin-auth wv-openvpn; do
  grep -qE "(:|,)[[:space:]]*$j(,|$)" <<<"$jails" || fallo "falta la regla $j (journalctl -u fail2ban)"
done
ok "tres reglas activas"
