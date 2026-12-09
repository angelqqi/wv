# Cierra la cuenta inicial: deja de entrar por SSH y por Webmin. La llama install.sh.
# Solo funciona desde una sesion SSH de un administrador: asi queda probado que el acceso nuevo sirve.
source "$(dirname "${BASH_SOURCE[0]}")/lib.sh"

C=$REPO_DIR/configs
SSHD=$ROOT/etc/ssh/sshd_config.d/10-hardening.conf
USERS=$ROOT/etc/webmin/miniserv.users

account=$(cfg initial_account)
admin=${SUDO_USER:-}
if grep -qE '^AllowGroups wv-admin$' "$SSHD" 2>/dev/null; then
  echo "La cuenta inicial ya esta cerrada. No se cambio nada."
  exit 0
fi
[ -e "$STATE/12.hecha" ] || fallo "antes hay que completar la etapa 12"
[[ $admin == adm-* ]] && id -nG "$admin" | tr ' ' '\n' | grep -qx wv-admin ||
  fallo "ejecutelo desde una cuenta de administrador (adm-...), no desde ${admin:-esta cuenta}"
[ -n "${WV_SSH_CONN:-}" ] ||
  fallo "ejecutelo conectado por SSH como $admin: asi se comprueba que su llave funciona"
grep -q "^$admin:" "$USERS" || fallo "$admin no tiene usuario en Webmin: revise con sudo wv-vpn check"

# un solo bloqueo para todas las herramientas wv que cambian algo (quien llama a otra se lo deja tomado: WV_LOCK_HELD)
if [ -z "${WV_LOCK_HELD:-}" ]; then
  exec 9>"$ROOT/run/lock/wv-vpn.lock"
  flock -n 9 || fallo "hay otra herramienta wv en ejecucion"
  export WV_LOCK_HELD=1
fi

echo "Despues de esto $account no podra entrar por SSH ni por Webmin."
echo "Seguira entrando en la consola del servidor (para emergencias)."
echo "Webmin se recarga: el panel web no responde unos segundos y una terminal abierta en el puede cortarse."
if [ -z "${WV_SI:-}" ]; then
  read -r -p "Cerrar $account? (si/no): " answer
  [ "$answer" = si ] || { echo "No se cambio nada."; exit 0; }
fi

copy=$BACKUPS/cierre-$(date +%Y%m%d-%H%M%S)
install -d -m 700 "$copy"
cp -a "$SSHD" "$USERS" "$copy/"
deshacer() {
  aviso "volviendo a la configuracion anterior"
  cp -a "$copy/${SSHD##*/}" "$SSHD"
  cp -a "$copy/${USERS##*/}" "$USERS"
  if systemctl is-active --quiet ssh; then systemctl reload ssh; fi
  systemctl reload-or-restart webmin || true
}
trap 'rc=$?; [ $rc = 0 ] || deshacer' EXIT
trap 'exit 1' INT TERM HUP

paso "SSH"
install -m 600 "$C/10-hardening.conf" "$SSHD"
sshd -t || fallo "la configuracion de SSH tiene errores"
general=$(sshd -T -C "user=$admin,host=localhost,addr=127.0.0.1")
grep -qx 'allowgroups wv-admin' <<<"$general" && ! grep -qx "allowgroups $account" <<<"$general" ||
  fallo "SSH no queda limitado a los administradores"
if systemctl is-active --quiet ssh; then systemctl reload ssh; fi
ok "solo administradores"

paso "Webmin"
# se quita solo el usuario web; su linea en webmin.acl se conserva como plantilla de permisos
sed -i "/^$account:/d" "$USERS"
systemctl reload-or-restart webmin || fallo "Webmin no volvio a arrancar"
ok "$account sin acceso al panel"

echo "$(date -Is) cuenta inicial $account cerrada por $admin" >> "$LOGFILE"
# registro comun de las herramientas wv (quien, cuando, que), sin claves
[ ! -e "$ROOT/var/log/wv-vpn.log" ] || echo "$(date '+%F %T') $admin wv-install cerrar-cuenta-inicial $account" >> "$ROOT/var/log/wv-vpn.log"
printf '\nListo. Antes de salir, abra otra conexion como %s y compruebe que entra.\n' "$admin"
