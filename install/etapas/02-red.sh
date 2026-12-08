#!/usr/bin/env bash
# Red: IP fija. Si la puerta de enlace no responde, vuelve a la configuracion anterior
# datos: interface address gateway dns
source "$(dirname "${BASH_SOURCE[0]}")/../lib.sh"

if hay_wv_instalado; then
  aviso "el servidor ya esta configurado: para cambiar la red use 'sudo wv-setip'. No se cambia nada."
  exit 0
fi

dev=$(cfg interface); addr=$(cfg address); gw=$(cfg gateway); ip=${addr%/*}
NP=$ROOT/etc/netplan
NEW=$NP/00-installer-config.yaml
CLOUD=$ROOT/etc/cloud/cloud.cfg.d/99-wv-red.cfg
tmp=$(mktemp)
trap 'rm -f "$tmp"' EXIT
python3 "$INSTALL_DIR/config.py" "$CONFIG" red > "$tmp"

responde_gateway() {
  local i
  for i in 1 2 3 4 5 6 7 8 9 10; do
    ping -c1 -W2 "$gw" >/dev/null 2>&1 && return 0
    # algunos routers no responden ping: basta con que se vean en la red local
    ip neigh show "$gw" dev "$dev" 2>/dev/null | grep -qE 'REACHABLE|DELAY' && return 0
    sleep 1
  done
  return 1
}
tiene_ip() { ip -4 -o addr show dev "$dev" | grep -qF "inet $addr "; }

if es_remoto; then exigir_cliente_en_red; fi

paso "Red: $dev con $addr, puerta de enlace $gw"
if cmp -s "$tmp" "$NEW" && tiene_ip && responde_gateway; then
  ok "ya estaba configurada"
  exit 0
fi

if ! ip -4 -o addr show | grep -qF "inet $ip/"; then
  paso "Comprobar que nadie mas usa $ip"
  if ping -c2 -W1 "$ip" >/dev/null 2>&1; then
    fallo "otro equipo ya responde en $ip: elija otra direccion (install.sh --datos)"
  fi
  ok "no responde nadie"
fi

copy=$BACKUPS/netplan-$(date +%Y%m%d-%H%M%S)
install -d -m 700 "$copy"
cp -a "${NP:?}"/*.yaml "$copy"/ 2>/dev/null || true
had_cloud=no; [ -e "$CLOUD" ] && had_cloud=yes
ok "copia de la red anterior en $copy"

restaurar() {
  aviso "volviendo a la red anterior"
  rm -f "${NP:?}"/*.yaml
  cp -a "${copy:?}"/*.yaml "${NP:?}"/ 2>/dev/null || true
  [ "$had_cloud" = yes ] || rm -f "${CLOUD:?}"
  netplan apply || true
}
# el mismo "restaurar", como script aparte, para que lo ejecute el sistema si nadie confirma
revert=$STATE/revertir-02.sh
{
  printf 'rm -f %q/*.yaml\n' "${NP:?}"
  printf 'cp -a %q/*.yaml %q/\n' "${copy:?}" "${NP:?}"
  [ "$had_cloud" = yes ] || printf 'rm -f %q\n' "${CLOUD:?}"
  printf 'netplan apply\nrm -f %q\n' "${PENDING:?}"
  printf 'echo "$(date -Is) etapa 02: sin confirmacion, red anterior restaurada" >> %q\n' "$LOGFILE"
} > "$revert"
# si algo falla o se corta a la mitad, se restaura; no se detiene si se pierde la terminal
trap '' HUP
trap 'rc=$?; rm -f "$tmp"; case $rc in 0|"$CONFIRM_CODE") ;; *) quitar_reversion 02; rm -f "${PENDING:?}"; restaurar ;; esac' EXIT
trap 'exit 1' INT TERM

paso "Aplicar la red nueva"
if es_remoto; then
  armar_reversion 02 "$revert"
  pedir_confirmacion 02 "$ip"
  instrucciones_confirmacion "$ip"
  printf '   La conexion actual puede cortarse ahora.\n'
  sleep 8     # para que el mensaje alcance a verse
fi
rm -f "${NP:?}"/*.yaml
install -m 600 "$tmp" "$NEW"
install -d -m 755 "$(dirname "$CLOUD")"
printf 'network: {config: disabled}\n' > "$CLOUD"     # que cloud-init no reescriba la red al arrancar
netplan generate
netplan apply

tiene_ip || { sleep 3; tiene_ip; } || fallo "la interfaz $dev no tomo la direccion $addr"
responde_gateway || fallo "la puerta de enlace $gw no responde"
ok "la red responde"
if es_remoto; then exit "$CONFIRM_CODE"; fi
