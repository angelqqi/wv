#!/usr/bin/env bash
# Panel web (Webmin): paquete verificado, solo por la VPN, sin acceso de root y con registros
# datos: initial_account
source "$(dirname "${BASH_SOURCE[0]}")/../lib.sh"

C=$REPO_DIR/configs
VERSION=2.680                       # version probada en este proyecto
KEY_URL=https://download.webmin.com/developers-key.asc
KEY_FPR=7D1AE915F3DCFADA344A4FCB2D223B918916F2A2
KEYRING=$ROOT/usr/share/keyrings/webmin-developers.gpg
WM=$ROOT/etc/webmin
CONF=$WM/miniserv.conf

paso "Llave del repositorio de Webmin"
apt_wv install curl gpg
tmp=$(mktemp -d)
trap 'rm -rf "${tmp:?}"' EXIT
curl -fsS --max-time 60 -o "$tmp/key.asc" "$KEY_URL" || fallo "no se pudo descargar la llave de Webmin"
got=$(gpg --homedir "$tmp" --batch --show-keys --with-colons "$tmp/key.asc" 2>/dev/null |
  awk -F: '$1=="pub" {p=1} $1=="fpr" && p {print $10; p=0}')
[ "$got" = "$KEY_FPR" ] || fallo "la llave descargada no es la esperada (huella: ${got:-ninguna}): no se instala Webmin"
gpg --homedir "$tmp" --batch --yes --dearmor -o "$tmp/key.gpg" "$tmp/key.asc"
install -D -m 644 "$tmp/key.gpg" "$KEYRING"
install -D -m 644 "$C/webmin.list" "$ROOT/etc/apt/sources.list.d/webmin.list"
ok "huella verificada"

paso "Webmin $VERSION"
have=$(dpkg-query -W -f='${Version}' webmin 2>/dev/null || true)
if [ -z "$have" ]; then
  apt_actualizar_listas || fallo "no se pudo descargar la lista de paquetes"
  apt_wv install "webmin=$VERSION" || fallo "no se pudo instalar Webmin $VERSION: no se instala otra version"
  ok "instalado"
elif [ "$have" = "$VERSION" ]; then
  ok "ya estaba instalado"
else
  aviso "esta instalada la version $have (la probada es $VERSION): se conserva"
fi

paso "Programas propios y arranque despues de la VPN"
instalar_programa 750 "$C/webmin-no-root.sh" /usr/local/sbin/wv-webmin-no-root
instalar_programa 750 "$C/webmin-logs.sh" /usr/local/sbin/wv-webmin-logs
install -D -m 644 "$C/webmin-after-openvpn.conf" "$ROOT/etc/systemd/system/webmin.service.d/after-openvpn.conf"
systemctl daemon-reload
ok "instalados"

paso "Ajustes del panel"
# el primer ajuste reescribe la lista de usuarios web: no se repite cuando ya hay administradores
if grep -q '^adm-' "$WM/miniserv.users" 2>/dev/null; then
  aviso "ya hay cuentas de administrador: se conservan los usuarios y ajustes iniciales del panel"
else
  WV_WEBMIN_DIR=$WM bash "$C/webmin-setup.sh" "$(cfg initial_account)" || fallo "fallaron los ajustes iniciales de Webmin"
fi
WV_PAM=$ROOT/etc/pam.d/webmin WV_CONF=$CONF bash "$C/webmin-no-root.sh" || fallo "no se pudo bloquear el acceso de root"
WV_CONF=$CONF WV_GCONF=$WM/config WV_ROTATE=$ROOT/etc/logrotate.d/wv-webmin bash "$C/webmin-logs.sh" ||
  fallo "no se pudo configurar la conservacion de los registros"
# sin esta linea no queda el puerto UDP de busqueda de servidores abierto en todas las direcciones
sed -i '/^listen=/d' "$CONF"
# Webmin agrega estas lineas en el primer uso: puestas desde ahora, el archivo no cambia despues
# de crear la base de integridad
for c in 401 403 404; do
  grep -q "^error_handler_$c=" "$CONF" || echo "error_handler_$c=$c.cgi" >> "$CONF"
done
install -D -m 644 "$C/webmin-custom-lang" "$WM/authentic-theme/custom-lang"
ok "aplicados"

paso "Servicio"
systemctl enable webmin
systemctl restart webmin
up=no
for _ in 1 2 3 4 5 6 7 8 9 10 11 12 13 14 15; do
  if ss -Hltn 'sport = :10000' | grep -q '10\.8\.0\.1:10000'; then up=yes; break; fi
  sleep 1
done
[ "$up" = yes ] && systemctl is-active --quiet webmin ||
  fallo "Webmin no quedo activo en la VPN (ver $ROOT/var/webmin/miniserv.error)"
[ "$(ss -Hltn 'sport = :10000' | grep -vc '10\.8\.0\.1:10000')" = 0 ] || fallo "Webmin escucha fuera de la VPN"
[ -z "$(ss -Hlun 'sport = :10000')" ] || fallo "quedo abierto el puerto 10000/udp"
ok "https://10.8.0.1:10000, solo por la VPN"
