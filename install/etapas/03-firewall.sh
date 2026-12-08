#!/usr/bin/env bash
# Firewall: todo cerrado salvo lo permitido. Samba y la VPN agregan sus reglas en sus etapas
# datos: address
source "$(dirname "${BASH_SOURCE[0]}")/../lib.sh"

exigir_ip_actual
net=$(subred)
was_active=no
if ufw status | grep -q '^Status: active'; then was_active=yes; fi

deshacer() {
  if [ "$was_active" = no ]; then
    aviso "desactivando el firewall para no dejar el equipo sin red"
    ufw disable || true
  fi
}
trap 'rc=$?; case $rc in 0|"$CONFIRM_CODE") ;; *) quitar_reversion 03; rm -f "${PENDING:?}"; deshacer ;; esac' EXIT
trap 'exit 1' INT TERM

if es_remoto; then
  exigir_cliente_en_red
  if [ "$was_active" = no ]; then
    revert=$STATE/revertir-03.sh
    {
      printf 'ufw disable\nrm -f %q\n' "${PENDING:?}"
      printf 'echo "$(date -Is) etapa 03: sin confirmacion, firewall desactivado" >> %q\n' "$LOGFILE"
    } > "$revert"
  fi
fi

paso "Politica por defecto: negar entrada, salida y reenvio"
ufw default deny incoming >/dev/null
ufw default deny outgoing >/dev/null
ufw default deny routed >/dev/null

paso "Reglas permitidas"
ufw allow from "$net" to any port 22 proto tcp comment 'ssh lan'
# si la red cambio desde la vez anterior, se quita la regla de SSH vieja
old=$(cat "$STATE/red-ssh" 2>/dev/null || true)
if [ -n "$old" ] && [ "$old" != "$net" ]; then
  ufw delete allow from "$old" to any port 22 proto tcp || true
fi
echo "$net" > "$STATE/red-ssh"
ufw allow in on lo comment 'loopback in'
ufw allow out on lo comment 'loopback out'
ufw allow out 53 comment 'DNS'
ufw allow out 123/udp comment 'NTP'
ufw allow out 4460/tcp comment 'NTS'
ufw allow out 80/tcp comment 'HTTP apt'
ufw allow out 443/tcp comment 'HTTPS'

paso "Activar"
if es_remoto && [ "$was_active" = no ]; then
  armar_reversion 03 "$revert"
  pedir_confirmacion 03 -
fi
ufw --force enable
state=$(ufw status verbose)
grep -q '^Status: active' <<<"$state" || fallo "el firewall no quedo activo"
grep -q 'deny (incoming), deny (outgoing)' <<<"$state" || fallo "la politica por defecto no quedo en negar"
ok "firewall activo"

paso "Comprobar que el servidor sigue saliendo a Internet"
apt_actualizar_listas >/dev/null || fallo "con el firewall activo no se pueden descargar paquetes"
ok "descargas funcionan"

systemctl restart chrony
chronyc waitsync 60 0 0 1 >/dev/null || fallo "la hora no se sincroniza (la VPN con OTP la necesita)"
ok "hora sincronizada"

if es_remoto && [ "$was_active" = no ]; then
  instrucciones_confirmacion "$(cfg address | cut -d/ -f1)"
  printf '   La sesion actual puede quedar congelada: es normal.\n'
  exit "$CONFIRM_CODE"
fi
