#!/usr/bin/env bash
# Sistema base: actualizaciones, zona horaria, APT con HTTPS y registro persistente
# datos: timezone
source "$(dirname "${BASH_SOURCE[0]}")/../lib.sh"

paso "Descargar la lista de paquetes"
apt_actualizar_listas || fallo "no se pudo descargar la lista de paquetes"
ok "lista al dia"

paso "Instalar las actualizaciones pendientes (puede tardar varios minutos)"
pending=$(apt-get -s upgrade | grep -c '^Inst' || true)
apt_wv upgrade
ok "sistema actualizado ($pending paquetes)"

paso "Zona horaria"
tz=$(cfg timezone)
timedatectl set-timezone "$tz"
[ "$(timedatectl show -p Timezone --value)" = "$tz" ] || fallo "no se aplico la zona horaria $tz"
ok "$tz"

paso "Repositorios con HTTPS y registro del sistema persistente"
bash "$REPO_DIR/configs/system/system-extra-setup.sh" || fallo "fallaron los ajustes de APT y journal"
ok "aplicados"

paso "Hora"
if chronyc waitsync 30 0 0 1 >/dev/null 2>&1; then
  ok "sincronizada"
else
  aviso "la hora aun no esta sincronizada; se revisa de nuevo despues del firewall"
fi

if [ "$pending" -gt 0 ] || [ -e "$ROOT/var/run/reboot-required" ]; then
  aviso "hay que reiniciar para usar las actualizaciones"
  exit "$REBOOT_CODE"
fi
