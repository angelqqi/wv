#!/usr/bin/env bash
# wv-setip: cambiar la direccion del servidor (IP, router, DNS, PC de administracion).
#   sudo wv-setip                preguntar y aplicar
#   sudo wv-setip --confirmar    confirmar desde una conexion NUEVA (si no, se deshace solo)
# Usado por wv-app: --actual | --comprobar IP/MASCARA ROUTER DNS PC | --aplicar IP/MASCARA ROUTER DNS PC
#   (PC = IP del PC de administracion o - ; DNS separados por coma, o - para dejar el actual)
#   --actual y --comprobar aceptan --json al final (un solo objeto JSON para la app)
# Actualiza: red (netplan), reglas de la red local (SSH, carpetas, VPN), fail2ban, perfil VPN modelo
# y los datos de la instalacion. La red interna de la VPN (10.8.0.0/24) no cambia.
set -euo pipefail

ROOT=${WV_ROOT:-}                       # solo para pruebas: prefijo de las rutas del sistema
SELF=/usr/local/sbin/wv-setip
CONFIG=$ROOT/etc/wv-vpn/install.json
CONFIGPY=${WV_CONFIGPY:-$ROOT/opt/watchtower/instalador/install/config.py}
STATE=$ROOT/var/lib/wv-setip
INSTALLED=$ROOT/var/lib/wv-install
PENDING=$STATE/pendiente
NETPLAN=$ROOT/etc/netplan
NEWYAML=$NETPLAN/00-installer-config.yaml
TEMPLATE=$ROOT/etc/openvpn/client-template.ovpn
PROFILES=$ROOT/root/wv-vpn-out
JAIL=$ROOT/etc/fail2ban/jail.local
LOGF=$ROOT/var/log/wv-vpn.log
TIMER=wv-setip-revertir
WAIT=${WV_PLAZO:-300}
# puerto protocolo comentario archivo-donde-el-instalador-recuerda-la-red
RULES=("22 tcp 'ssh lan' red-ssh" "445 tcp 'samba smb3' red-445" "1194 udp 'openvpn lan' red-1194")

fail() { echo "ERROR: $*" >&2; exit 1; }
note() { [ ! -e "$LOGF" ] || echo "$(date '+%F %T') ${SUDO_USER:-root} wv-setip $*" >> "$LOGF"; }

# --json: la misma orden, un solo objeto JSON (lo arma wv_common.py)
if [ "${*: -1}" = --json ]; then
  set -- "${@:1:$#-1}"
  case ${1:-} in --actual) kind=kv ;; --comprobar) kind=ninguno ;; *) fail "--json solo con --actual o --comprobar" ;; esac
  rc=0; out=$(bash "$0" "$@" 2>&1) || rc=$?
  exec python3 -B "$(dirname "$(readlink -f "$0")")/wv_common.py" envelope "$kind" "$rc" <<<"$out"
fi

[ -n "${WV_TEST:-}" ] || [ "$(id -u)" -eq 0 ] || fail "ejecute con sudo: sudo wv-setip"
[ -e "$CONFIG" ] || fail "no existe $CONFIG (el servidor no fue instalado con el instalador)"

# un solo bloqueo para todas las herramientas wv que cambian algo; quien llama a otra se lo deja ya tomado (WV_LOCK_HELD)
bloquear() { # $1 = segundos de espera (sin $1: avisa si hay otra en ejecucion)
  [ -z "${WV_LOCK_HELD:-}" ] || return 0
  exec 9>"$ROOT/run/lock/wv-vpn.lock"
  if [ -n "${1:-}" ]; then flock -w "$1" 9; else flock -n 9; fi || fail "hay otra herramienta wv en ejecución"
  export WV_LOCK_HELD=1
}

get() { # $1 archivo  $2 clave
  python3 -c 'import json,sys
v=json.load(open(sys.argv[1])).get(sys.argv[2],"")
print(",".join(v) if isinstance(v,list) else v)' "$1" "$2"
}
net_of() { python3 -c 'import ipaddress,sys; print(ipaddress.ip_interface(sys.argv[1]).network)' "$1"; }
in_net() { python3 -c 'import ipaddress,sys; sys.exit(ipaddress.ip_address(sys.argv[1]) not in ipaddress.ip_network(sys.argv[2]))' "$1" "$2"; }

# conexion SSH actual (sudo borra la variable, se busca en los procesos que nos lanzaron)
ssh_conn() {
  if [ -n "${WV_TEST:-}" ]; then echo "${FAKE_CONN:-}"; return; fi
  local p=$$ v
  while [ "$p" -gt 1 ]; do
    v=$(tr '\0' '\n' < "/proc/$p/environ" 2>/dev/null | sed -n 's/^SSH_CONNECTION=//p')
    if [ -n "$v" ]; then echo "$v"; return; fi
    p=$(awk '/^PPid:/ {print $2}' "/proc/$p/status")
  done
}

has_ip() { ip -4 -o addr show dev "$1" | grep -qF "inet $2 "; }

pending_get() { sed -n "s/^$1=//p" "$PENDING" | head -1; }

# escribe en $1 una copia de los datos de instalacion con los valores nuevos, y la valida
candidate() { # $1 destino  $2 IP/mascara  $3 router  $4 dns  $5 pc|-
  python3 -c 'import json,sys
c=json.load(open(sys.argv[1]))
c["address"],c["gateway"]=sys.argv[3],sys.argv[4]
if sys.argv[5]!="-": c["dns"]=[x.strip() for x in sys.argv[5].split(",") if x.strip()]   # "-" = dejar el DNS actual
c["admin_pc"]="" if sys.argv[6]=="-" else sys.argv[6]
json.dump(c,open(sys.argv[2],"w"),indent=2)' "$CONFIG" "$1" "$2" "$3" "$4" "$5"
  python3 "$CONFIGPY" "$1" validar || fail "datos no validos: no se cambio nada"
}

check_new() { # comprueba y describe; deja el candidato en $TMP
  [ $# -eq 4 ] || fail "se esperan 4 datos: IP/mascara router dns-o-guion pc-o-guion"
  [ ! -e "$PENDING" ] || fail "ya hay un cambio sin confirmar: sudo wv-setip --confirmar (o espere a que se deshaga)"
  candidate "$TMP" "$@"
  local old new ip conn changed=no k
  old=$(get "$CONFIG" address); new=$(get "$TMP" address); ip=${new%/*}
  for k in address gateway dns admin_pc; do [ "$(get "$CONFIG" $k)" = "$(get "$TMP" $k)" ] || changed=yes; done
  [ "$changed" = yes ] || fail "no hay nada que cambiar"
  conn=$(ssh_conn)
  if [ -n "$conn" ]; then
    in_net "${conn%% *}" "$(net_of "$new")" ||
      fail "su equipo (${conn%% *}) no esta en la red $(net_of "$new"): despues del cambio no podria entrar. Hagalo desde la consola del servidor."
  fi
  if [ "$ip" != "${old%/*}" ] && ping -c2 -W1 "$ip" >/dev/null 2>&1; then
    fail "otro equipo ya responde en $ip: elija otra direccion"
  fi
}

describe() {
  local k label
  for k in address:Direccion gateway:Router dns:DNS admin_pc:'PC de administracion'; do
    label=${k#*:}; k=${k%%:*}
    printf '%s: %s -> %s\n' "$label" "$(get "$CONFIG" "$k")" "$(get "$TMP" "$k")"
  done
  printf 'Se podra entrar (SSH, carpetas, VPN) solo desde la red %s\n' "$(net_of "$(get "$TMP" address)")"
  if [ "$(get "$CONFIG" address)" != "$(get "$TMP" address)" ]; then
    echo "Los perfiles VPN ya entregados apuntan a la direccion anterior: habra que regenerarlos."
  fi
  echo "Samba se reinicia: los archivos abiertos en este momento se desconectan (tambien si el cambio se deshace)."
}

lan_rules() { # $1 allow|delete  $2 red
  local action=$1 net=$2 r port proto comment rest
  for r in "${RULES[@]}"; do
    read -r port proto rest <<<"$r"
    comment=${rest#\'}; comment=${comment%\'*}
    if [ "$action" = allow ]; then ufw allow from "$net" to any port "$port" proto "$proto" comment "$comment" >/dev/null
    else ufw delete allow from "$net" to any port "$port" proto "$proto" >/dev/null 2>&1 || true; fi
  done
}

apply_change() {
  check_new "$@"
  local old new iface copy ip
  old=$(get "$CONFIG" address); new=$(get "$TMP" address); ip=${new%/*}
  iface=$(get "$TMP" interface)
  install -d -m 700 "$STATE"
  copy=$STATE/netplan-anterior
  rm -rf "${copy:?}"; install -d -m 700 "$copy"
  cp -a "${NETPLAN:?}"/*.yaml "$copy"/ || fail "no se pudo respaldar la red actual"
  python3 "$CONFIGPY" "$TMP" red > "$STATE/netplan-nuevo.yaml"
  install -m 600 "$TMP" "$STATE/datos-nuevos.json"
  { echo "ip=$ip"; echo "iface=$iface"; echo "oldnet=$(net_of "$old")"; echo "newnet=$(net_of "$new")"
    echo "oldip=${old%/*}"; echo "conn=$(ssh_conn)"; } > "$PENDING"
  # desde aqui el cambio se deshace solo si nadie lo confirma
  systemctl stop "$TIMER.timer" 2>/dev/null || true
  systemd-run --quiet --collect --unit="$TIMER" --on-active="${WAIT}s" "$SELF" --revertir ||
    { rm -f "$PENDING"; fail "no se pudo programar la vuelta atras: no se cambio nada"; }
  [ "$(net_of "$new")" = "$(net_of "$old")" ] || lan_rules allow "$(net_of "$new")"
  # aparte y con unos segundos de espera: termina aunque se corte esta conexion
  systemd-run --quiet --collect --unit=wv-setip-aplicar --on-active=5s "$SELF" --activar ||
    { revert; fail "no se pudo aplicar"; }
  note "aplicar $old -> $new (por confirmar)"
  cat <<EOF

La direccion cambia en unos segundos. Esta conexion puede cortarse.
IMPORTANTE: tiene $WAIT segundos para confirmar. Abra una conexion NUEVA a $ip y ejecute:
    sudo wv-setip --confirmar
(o en el menu de administracion: Servidor > Red del servidor > Confirmar el cambio)
Si no confirma, vuelve sola la configuracion anterior.
EOF
}

restart_samba() { systemctl try-restart smbd; }   # sigue escuchando en la direccion vieja hasta reiniciar

activate() {
  [ -e "$PENDING" ] || return 0
  install -m 600 "$STATE/netplan-nuevo.yaml" "$NEWYAML.nuevo"
  rm -f "${NETPLAN:?}"/*.yaml
  mv "$NEWYAML.nuevo" "$NEWYAML"
  netplan generate && netplan apply || { revert; return 1; }
  sleep 4
  restart_samba
}

revert() {
  [ -e "$PENDING" ] || return 0
  rm -f "${NETPLAN:?}"/*.yaml
  cp -a "$STATE"/netplan-anterior/*.yaml "${NETPLAN:?}"/
  netplan apply || true
  sleep 4
  restart_samba || true
  [ "$(pending_get newnet)" = "$(pending_get oldnet)" ] || lan_rules delete "$(pending_get newnet)"
  rm -f "$PENDING"
  systemctl stop "$TIMER.timer" 2>/dev/null || true
  note "sin confirmacion: red anterior restaurada"
}

confirm() {
  [ -e "$PENDING" ] || fail "no hay ningun cambio esperando confirmacion"
  local ip iface conn before server oldnet newnet r file k value stale='' remote
  ip=$(pending_get ip); iface=$(pending_get iface); before=$(pending_get conn)
  oldnet=$(pending_get oldnet); newnet=$(pending_get newnet)
  has_ip "$iface" "$(get "$STATE/datos-nuevos.json" address)" ||
    fail "el servidor todavia no tiene la direccion nueva; espere unos segundos"
  conn=$(ssh_conn)
  if [ -n "$conn" ]; then
    server=$(awk '{print $3}' <<<"$conn")
    [ "$conn" != "$before" ] && [ "$server" = "$ip" ] ||
      fail "confirme desde una conexion NUEVA a $ip (esta es la anterior o llega a otra direccion)"
  fi
  systemctl stop "$TIMER.timer" 2>/dev/null || true

  [ "$newnet" = "$oldnet" ] || lan_rules delete "$oldnet"
  for r in "${RULES[@]}"; do
    file=${r##* }
    [ ! -e "$INSTALLED/$file" ] || echo "$newnet" > "$INSTALLED/$file"
  done
  # datos de la instalacion, y la "foto" que guarda cada etapa hecha para saber si hay que repetirla
  install -m 640 "$STATE/datos-nuevos.json" "$CONFIG"
  for file in "$INSTALLED"/[0-9][0-9].hecha; do
    [ -f "$file" ] || continue
    for k in address gateway dns admin_pc; do
      value=$(get "$CONFIG" "$k"); value=${value//,/ }
      sed -i "s|^$k=.*|$k=$value|" "$file"
    done
  done

  if [ -f "$JAIL" ]; then
    value=$(get "$CONFIG" admin_pc)
    sed -i -E "s|^ignoreip *=.*|ignoreip = 127.0.0.1/8 ::1${value:+ $value}|" "$JAIL"
    systemctl restart fail2ban || echo "AVISO: fail2ban no se pudo reiniciar (journalctl -u fail2ban)"
  fi

  # direccion a la que apuntan los perfiles VPN nuevos; si es un nombre (dominio) se conserva
  if [ -f "$TEMPLATE" ]; then
    sed -i -E "s/^(remote[[:space:]]+)([0-9]{1,3}\.){3}[0-9]{1,3}([[:space:]]|$)/\1$ip\3/" "$TEMPLATE"
    [ -n "${WV_TEST:-}" ] || ! command -v wv-internet >/dev/null || wv-internet plantilla
    remote=$(awk '$1=="remote" {print $2; exit}' "$TEMPLATE")
    [ "$remote" = "$ip" ] || echo "AVISO: los perfiles usan el nombre $remote: debe resolver a $ip"
    for file in "$PROFILES"/*.ovpn; do
      [ -f "$file" ] || continue
      [ "$(awk '$1=="remote" {print $2; exit}' "$file")" = "$remote" ] || { value=${file##*/}; stale="$stale ${value%.ovpn}"; }
    done
  fi
  rm -f "$PENDING"
  note "confirmado $(get "$CONFIG" address)"
  echo "Cambio confirmado: el servidor queda en $(get "$CONFIG" address)."
  if [ -n "$stale" ]; then
    echo "Perfiles VPN con la direccion anterior:$stale"
    echo "Regenerelos (menu de administracion: Servidor > Red del servidor) y entreguelos de nuevo a cada persona."
  fi
  echo "La revision de integridad mostrara estos cambios: revisela y aceptela (Servidor > Integridad)."
}

show_current() {
  local k
  for k in address gateway dns admin_pc; do echo "$k=$(get "$CONFIG" "$k")"; done
  [ ! -e "$PENDING" ] || echo "pending=nueva direccion $(pending_get ip)"
}

TMP=$(mktemp)
trap 'rm -f "$TMP"' EXIT

case ${1:-} in
  --actual) show_current ;;
  --comprobar) shift; check_new "$@"; describe ;;
  --aplicar) shift; bloquear; apply_change "$@" ;;
  --confirmar) bloquear; confirm ;;
  --activar) bloquear 300; activate ;;      # los lanza un temporizador del sistema: espera su turno
  --revertir) bloquear 300; revert ;;
  '')
    ask() { local a; read -rp "$1 [$2]: " a || exit 1; echo "${a:-$2}"; }
    a=$(ask "IP fija con mascara" "$(get "$CONFIG" address)")
    g=$(ask "Puerta de enlace (router)" "$(get "$CONFIG" gateway)")
    d=$(ask "DNS separados por coma" "$(get "$CONFIG" dns)")
    p=$(get "$CONFIG" admin_pc)
    p=$(ask "IP del PC de administracion, que nunca se bloquea (- = ninguna)" "${p:--}")
    d=${d// /}
    check_new "$a" "$g" "$d" "$p"
    describe
    read -rp "Aplicar? (si/no): " ok || exit 1
    [ "$ok" = si ] || { echo "Cancelado"; exit 0; }
    bloquear
    apply_change "$a" "$g" "$d" "$p" ;;
  *) fail "uso: sudo wv-setip [--confirmar]" ;;
esac
