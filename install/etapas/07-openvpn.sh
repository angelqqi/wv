#!/usr/bin/env bash
# VPN (OpenVPN) con clave y codigo temporal: certificado, llaves, plantilla de perfil y firewall
# datos: address
source "$(dirname "${BASH_SOURCE[0]}")/../lib.sh"

C=$REPO_DIR/configs
OVPN=$ROOT/etc/openvpn
SRV=$OVPN/server
TEMPLATE=$OVPN/client-template.ovpn

exigir_ip_actual
paso "Paquetes"
apt_wv install openvpn libpam-google-authenticator qrencode openssl
ok "instalados"

paso "Certificado y llaves del servidor"
# plazos del certificado: si el archivo ya existe lo cambio quien administra, no se pisa
instalar_programa 750 "$C/cert-policy.py" /usr/local/sbin/wv-cert-policy
[ -e "$ROOT/etc/wv-vpn/cert.json" ] || install -D -m 640 "$C/cert/cert.json" "$ROOT/etc/wv-vpn/cert.json"
cert_dias=$(WV_CERT_JSON=$ROOT/etc/wv-vpn/cert.json "$ROOT/usr/local/sbin/wv-cert-policy" | cut -d' ' -f1 || true)
[ -n "$cert_dias" ] ||
  fallo "los plazos del certificado no son validos (ver el mensaje anterior; archivo /etc/wv-vpn/cert.json)"
install -d -m 755 "$SRV" "$OVPN/ccd"
install -d -m 700 "$OVPN/otp" "$OVPN/client-keys"
# nunca se regeneran: los perfiles entregados dejarian de funcionar
if [ ! -e "$SRV/server.crt" ] || [ ! -e "$SRV/server.key" ]; then
  [ ! -e "$SRV/server.crt" ] && [ ! -e "$SRV/server.key" ] ||
    fallo "hay certificado sin llave (o al reves) en $SRV: restaurelo desde una copia"
  (umask 077; openssl req -x509 -newkey ec -pkeyopt ec_paramgen_curve:secp384r1 -sha384 -nodes -days "$cert_dias" \
    -subj "/CN=wv-server" -keyout "$SRV/server.key" -out "$SRV/server.crt" 2>/dev/null) ||
    fallo "no se pudo crear el certificado"
  chmod 644 "$SRV/server.crt"
fi
if [ ! -e "$SRV/tls-crypt-v2-server.key" ]; then
  (umask 077; openvpn --genkey tls-crypt-v2-server "$SRV/tls-crypt-v2-server.key")
fi
# la lee el verificador, que corre sin privilegios (solo contiene identificadores)
[ -e "$OVPN/tls-revoked.list" ] || install -m 644 /dev/null "$OVPN/tls-revoked.list"
instalar_programa 755 "$C/wv-vpn/tls-verify" /usr/local/lib/wv-vpn/tls-verify
ok "listos (el certificado vence $(openssl x509 -in "$SRV/server.crt" -noout -enddate | cut -d= -f2))"

paso "Configuracion del servidor y del inicio de sesion"
respaldar "$SRV/server.conf"
install -m 644 "$C/openvpn-server.conf" "$SRV/server.conf"
install -D -m 644 "$C/pam-openvpn" "$ROOT/etc/pam.d/openvpn"
ok "aplicada"

paso "Plantilla de los perfiles"
remote=$(cfg address | cut -d/ -f1)
# si alguien puso un nombre (dominio) en vez de la IP, se conserva
old=$(awk '$1=="remote" {print $2; exit}' "$TEMPLATE" 2>/dev/null || true)
if [[ $old == *[a-zA-Z]* ]]; then remote=$old; fi
fp=$(openssl x509 -in "$SRV/server.crt" -noout -fingerprint -sha256 | cut -d= -f2)
[ -n "$fp" ] || fallo "no se pudo leer la huella del certificado"
new=$(mktemp)
{ cat "$C/ovpn-aviso.txt"; sed -e "s/@REMOTE@/$remote/" -e "s/@FINGERPRINT@/$fp/" "$C/client-template.ovpn"; } > "$new"
install -m 600 "$new" "$TEMPLATE"
rm -f "$new"
# renovacion del certificado en curso: la plantilla debe seguir llevando tambien la huella del certificado siguiente
if { [ -s "$ROOT/var/lib/wv-vpn/cert-next.json" ] || [ -s "$ROOT/var/lib/wv-vpn/cert-prev.json" ]; } && [ -x "$ROOT/usr/local/sbin/wv-vpn" ]; then
  "$ROOT/usr/local/sbin/wv-vpn" cert plantilla || fallo "no se pudo conservar la huella del certificado siguiente (wv-vpn cert plantilla)"
fi
# acceso desde internet activo (reinstalacion): wv-internet fija la direccion de los perfiles
[ ! -x "$ROOT/usr/local/sbin/wv-internet" ] || "$ROOT/usr/local/sbin/wv-internet" plantilla
remote=$(awk '$1=="remote" {print $2; exit}' "$TEMPLATE")
ok "los perfiles apuntaran a $remote"

paso "Firewall y servicio"
regla_lan 1194 udp 'openvpn lan'
systemctl daemon-reload
systemctl enable openvpn-server@server
systemctl restart openvpn-server@server
up=no
for _ in 1 2 3 4 5 6 7 8 9 10; do
  if ip -4 addr show dev tun0 2>/dev/null | grep -q '10\.8\.0\.1'; then up=yes; break; fi
  sleep 1
done
[ "$up" = yes ] && systemctl is-active --quiet openvpn-server@server ||
  fallo "la VPN no quedo activa (journalctl -u openvpn-server@server)"
ok "VPN activa en 10.8.0.1"

paso "Samba tambien por la VPN"
systemctl restart smbd
sleep 3
ss -Hltn 'sport = :445' | grep -q '10\.8\.0\.1:445' || fallo "Samba no escucha en la direccion de la VPN"
ok "las carpetas responden por la VPN"
