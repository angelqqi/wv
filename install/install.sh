#!/usr/bin/env bash
# Watchtower Vault - instalador. Funciona en la consola del servidor o por SSH.
#   sudo bash install.sh        desde el paquete: se copia a /opt/watchtower/instalador y sigue desde ahi
# Despues, desde cualquier carpeta:
#   sudo wv-install             ejecuta las etapas pendientes
#   sudo wv-install --estado    muestra que etapas estan hechas
#   sudo wv-install --confirmar confirma un cambio de red o firewall hecho por SSH
#   sudo wv-install --datos     vuelve a preguntar los datos
#   sudo wv-install --etapa 02  repite una sola etapa
#   sudo wv-install --cerrar-cuenta-inicial   (desde un administrador, tras la etapa 12; --yes: sin preguntar, lo usa la app)
#   sudo wv-install --estado --json           lo mismo que --estado, en un objeto JSON (lo lee la app)
# Las etapas corren como servicio del sistema (wv-instalador): si se corta la conexion, siguen.
source "$(dirname "$(readlink -f "$0")")/lib.sh"

UNIT=wv-instalador
RESULT=$STATE/resultado

stages=("$INSTALL_DIR"/etapas/[0-9][0-9]-*.sh)
number()      { basename "$1" | cut -c1-2; }
description() { sed -n '2s/^# *//p' "$1"; }
# "foto" de los datos que usa una etapa: si cambian, hay que repetirla
signature() {
  local k
  for k in $(sed -n '3s/^# datos: *//p' "$1"); do printf '%s=%s\n' "$k" "$(cfg "$k")"; done
}
mark_done() { signature "$1" > "$STATE/$(number "$1").hecha"; }
state_of() {
  local f
  f=$STATE/$(number "$1").hecha
  if [ -e "$PENDING" ] && [ "$(cut -d' ' -f1 "$PENDING")" = "$(number "$1")" ]; then echo 'por confirmar'
  elif [ ! -e "$f" ]; then echo pendiente
  elif [ -e "$CONFIG" ] && [ "$(signature "$1" 2>/dev/null)" != "$(cat "$f")" ]; then echo 'repetir (cambiaron los datos)'
  else echo hecha
  fi
}
stage_file() {
  local f=("$INSTALL_DIR"/etapas/"$1"-*.sh)
  [ -f "${f[0]}" ] || fallo "no existe la etapa $1"
  echo "${f[0]}"
}

# ---------------------------------------------------------------- ejecucion dentro del servicio
run_stages() {
  local s n rc
  for s in "$@"; do
    s=$(stage_file "$s"); n=$(number "$s")
    printf '\n===== %s  Etapa %s: %s =====\n' "$(date '+%F %T')" "$n" "$(description "$s")"
    rm -f "${STATE:?}/$n.hecha"
    rc=0
    bash "$s" </dev/null 2>&1 || rc=$?
    case $rc in
      0) mark_done "$s" ;;
      "$REBOOT_CODE") mark_done "$s"; echo "$REBOOT_CODE $n" > "$RESULT"; return 0 ;;
      "$CONFIRM_CODE") echo "$CONFIRM_CODE $n" > "$RESULT"; return 0 ;;
      "$WAIT_CODE") echo "$WAIT_CODE $n" > "$RESULT"; return 0 ;;
      *) echo "1 $n" > "$RESULT"; return 0 ;;
    esac
  done
  echo "0 -" > "$RESULT"
}
if [ "${1:-}" = --interno ]; then
  shift
  run_stages "$@" >> "$LOGFILE" 2>&1
  exit 0
fi

# ---------------------------------------------------------------- parte que ve la persona
# --json (solo con --estado): la misma orden, un solo objeto JSON (lo arma wv_common.py)
if [ "${*: -1}" = --json ]; then
  set -- "${@:1:$#-1}"
  [ "$*" = --estado ] || fallo "--json solo con --estado"
  rc=0; out=$(WV_MAQUINA=1 bash "$0" "$@" 2>&1) || rc=$?
  exec python3 -B "$REPO_DIR/scripts/wv_common.py" envelope etapas "$rc" <<<"$out"
fi
action=run; only=''
orig_args=("$@")
while [ $# -gt 0 ]; do
  case $1 in
    --estado) action=status ;;
    --datos) action=data ;;
    --confirmar) action=confirm ;;
    --cerrar-cuenta-inicial) action=close ;;
    --yes) export WV_SI=1 ;;   # la confirmacion ya la pidio quien llama (la app); sin esto se pregunta
    --etapa) only=${2:?falta el numero de etapa}; shift ;;
    --plazo) export WV_PLAZO=${2:?faltan los segundos}; shift ;;   # tiempo para confirmar
    *) fallo "opcion desconocida: $1" ;;
  esac
  shift
done
[ "$(id -u)" = 0 ] || [ -n "${WV_TEST:-}" ] || fallo "ejecute con sudo: sudo bash install.sh"

running() { systemctl is-active --quiet "$UNIT"; }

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
WV_SSH_CONN=$(ssh_conn)
export WV_SSH_CONN

# La cuenta inicial es la unica que entra por SSH con contraseña (las de administracion solo con llave) y la unica
# con acceso al panel web fuera de las de administracion: dejarla abierta anula parte del endurecimiento.
recordar_cierre() {
  cuenta_abierta || return 0
  printf '\n   PENDIENTE IMPORTANTE: falta cerrar la cuenta de instalacion (%s). El servidor NO esta terminado hasta hacerlo.\n' "$(cfg initial_account)"
  printf '   Mientras siga abierta entra por SSH con contraseña y al panel web, fuera del control de los administradores.\n'
  printf '   1. Conectese como administrador (adm-...) y compruebe que entra al servidor y al panel web.\n'
  printf '   2. Cierrela desde la app (Servidor > Instalacion) o con "sudo wv-install --cerrar-cuenta-inicial".\n'
  printf '   Si algo falla: docs/GUIA-INSTALACION.md, "Cerrar la cuenta de instalacion".\n'
}

# el paquete se copia a su lugar fijo (solo root lo puede cambiar) y todo sigue desde la copia
copiar_paquete() {
  local new=$OFFICIAL.nuevo
  rm -rf "${new:?}"
  install -d -m 755 "$OPT" "$new" "$new/scripts"
  cp -r "$REPO_DIR/install" "$REPO_DIR/configs" "$REPO_DIR/app" "$new/"
  rm -rf "${new:?}/app/pruebas"
  rm -rf "${new:?}/configs/autoinstall"
  find "$REPO_DIR/scripts" -maxdepth 1 -type f ! -name wv-run.sh -exec cp {} "$new/scripts/" \;
  find "$new" -name __pycache__ -prune -exec rm -rf {} +
  chmod -R u+rwX,go+rX,go-w "$new"
  chmod 755 "$new/install/install.sh"
  [ -n "${WV_TEST:-}" ] || chown -R root:root "$new"
  rm -rf "${OFFICIAL:?}"
  mv "$new" "$OFFICIAL"
  install -d "$ROOT/usr/local/sbin"
  ln -sfn "$OFFICIAL/install/install.sh" "$ROOT/usr/local/sbin/wv-install"
}

# muestra lo que va escribiendo el servicio hasta que termina y explica el resultado
# El final lo marca el archivo de resultado. Que systemctl diga "no activo" no basta: mientras se
# actualiza systemd deja de responder unos segundos; solo 30 seguidos cuentan como detenido.
follow() {
  local shown=$1 total alive code stage down=0
  while :; do
    if [ -s "$RESULT" ]; then alive=no
    else
      if running; then down=0; else down=$((down + 1)); fi
      if [ "$down" -lt 30 ]; then alive=yes; else alive=no; fi
    fi
    total=$(wc -l < "$LOGFILE")
    if [ "$total" -gt "$shown" ]; then sed -n "$((shown + 1)),${total}p" "$LOGFILE"; shown=$total; fi
    [ "$alive" = yes ] || break
    sleep 1
  done
  read -r code stage < "$RESULT" 2>/dev/null || fallo "el instalador se detuvo sin terminar. Revise $LOGFILE y vuelva a ejecutarlo."
  case $code in
    0) printf '\nEtapas completadas.\n'; recordar_cierre ;;
    "$WAIT_CODE") printf '\nLa etapa %s queda pendiente (ver arriba).\n' "$stage" ;;
    "$REBOOT_CODE") printf '\nReinicie el servidor (sudo reboot) y vuelva a ejecutar el instalador. Continuara donde quedo.\n' ;;
    "$CONFIRM_CODE") printf '\nLa etapa %s espera su confirmacion (ver arriba): sudo wv-install --confirmar\n' "$stage" ;;
    *) fallo "la etapa $stage fallo. Revise el mensaje anterior y $LOGFILE. Al volver a ejecutar se reintenta." ;;
  esac
}

if [ "$action" = status ] && [ -n "${WV_MAQUINA:-}" ]; then   # para wv_common.py envelope etapas
  for s in "${stages[@]}"; do printf '%s\t%s\t%s\n' "$(number "$s")" "$(state_of "$s")" "$(description "$s")"; done
  printf 'cuenta_inicial=%s\n' "$(if cuenta_abierta; then cfg initial_account; fi)"
  exit 0
fi
if [ "$action" = status ]; then
  for s in "${stages[@]}"; do
    printf '%s  %-30s %s\n' "$(number "$s")" "$(state_of "$s")" "$(description "$s")"
  done
  if running; then echo "El instalador esta trabajando ahora: sudo wv-install para verlo."; fi
  recordar_cierre
  exit 0
fi

if running; then
  echo "El instalador ya esta trabajando. Se muestra su avance:"
  follow "$(wc -l < "$LOGFILE")"
  exit 0
fi

if [ "$action" = close ]; then
  [ ! -e "$PENDING" ] || fallo "hay un cambio esperando confirmacion: sudo wv-install --confirmar"
  exec bash "$INSTALL_DIR/cerrar.sh"
fi

if [[ ($action = run || $action = data) && ! -e $PENDING && ! $REPO_DIR -ef $OFFICIAL ]]; then
  copiar_paquete
  echo "Instalador copiado a /opt/watchtower/instalador. Desde ahora: sudo wv-install"
  exec bash "$OFFICIAL/install/install.sh" "${orig_args[@]}"
fi

if [ "$action" = confirm ]; then
  [ -e "$PENDING" ] || fallo "no hay ningun cambio por confirmar (si paso el plazo, ya se deshizo). Ejecute el instalador de nuevo."
  read -r n ip old_conn < "$PENDING"
  if [ -n "$WV_SSH_CONN" ]; then
    read -r _ port server_ip _ <<<"$WV_SSH_CONN"
    [ "$port" != "$(cut -d, -f2 <<<"$old_conn")" ] ||
      fallo "esta es la misma conexion de antes: abra una conexion NUEVA y confirme desde ella."
    [ "$ip" = - ] || [ "$server_ip" = "$ip" ] || fallo "conectese por la direccion nueva: $ip"
  fi
  quitar_reversion "$n"
  mark_done "$(stage_file "$n")"
  rm -f "${PENDING:?}" "${STATE:?}/revertir-$n.sh"
  echo "$(date -Is) etapa $n confirmada" >> "$LOGFILE"
  ok "etapa $n confirmada"
  action=run
fi

[ ! -e "$PENDING" ] || fallo "hay un cambio esperando confirmacion: sudo wv-install --confirmar"

if [ "$action" = data ] || [ ! -e "$CONFIG" ]; then
  python3 "$INSTALL_DIR/config.py" "$CONFIG" preguntar
  if [ "$action" = data ]; then
    echo "Las etapas afectadas quedan marcadas para repetir: vea --estado."
    exit 0
  fi
fi
python3 "$INSTALL_DIR/config.py" "$CONFIG" validar

selected=()
if [ -n "$only" ]; then
  stage_file "$only" >/dev/null
  for s in "${stages[@]}"; do
    n=$(number "$s")
    if [[ $n < $only ]] && [ "$(state_of "$s")" != hecha ]; then
      fallo "antes de la etapa $only hay que completar la $n"
    fi
  done
  selected=("$only")
else
  for s in "${stages[@]}"; do
    [ "$(state_of "$s")" = hecha ] || selected+=("$(number "$s")")
  done
fi
if [ ${#selected[@]} = 0 ]; then
  echo "Todas las etapas disponibles estan hechas. Para repetir una: --etapa NN"
  recordar_cierre
  exit 0
fi

echo
echo "Datos de la instalacion ($CONFIG):"
cat "$CONFIG"
echo
echo "Se ejecutaran estas etapas:"
for n in "${selected[@]}"; do echo "  $n  $(description "$(stage_file "$n")")"; done
# el aviso solo si alguna de las etapas elegidas puede pedir confirmacion
confirmables=no
for n in "${selected[@]}"; do
  if grep -q pedir_confirmacion "$(stage_file "$n")"; then confirmables=yes; fi
done
if [ -n "$WV_SSH_CONN" ] && [ "$confirmables" = yes ]; then
  echo
  echo "Instalacion REMOTA (desde ${WV_SSH_CONN%% *}): los cambios que podrian cortar el acceso le pediran confirmacion"
  echo "desde una conexion nueva, y se deshacen solos si no llega."
fi
# en un servidor ya en uso, repetir etapas corta a quien este trabajando: se dice antes de preguntar
reinicios=$(for n in "${selected[@]}"; do sed -nE 's/^ *systemctl restart (smbd|openvpn-server@server|webmin)\b.*/\1/p' "$(stage_file "$n")"; done | sort -u | tr '\n' ' ')
reinicios=${reinicios% }
aviso_reinicios=
if [ -n "$reinicios" ]; then
  aviso_reinicios="Se reiniciaran: $reinicios. Si el servidor ya esta en uso, se cortan los archivos abiertos, la VPN o el panel web."
  printf '\n%s\n' "$aviso_reinicios"
fi
if [ -z "${WV_SI:-}" ]; then
  if [ -t 0 ] && [ -t 1 ] && [ -z "${WV_TEXTO:-}" ] && command -v whiptail >/dev/null; then
    # mismo aviso con cuadro; las etapas y los datos ya se muestran arriba
    whiptail --title "Watchtower Vault - instalacion" --yes-button Continuar --no-button Cancelar \
      --yesno "Se ejecutaran ${#selected[@]} etapa(s): ${selected[*]}.\n\n$aviso_reinicios\n\nLos datos y la lista de etapas estan en pantalla, arriba.\n\nContinuar?" 15 70 \
      || { echo "No se cambio nada."; exit 0; }
  else
    read -r -p "Continuar? (si/no): " answer
    [ "$answer" = si ] || { echo "No se cambio nada."; exit 0; }
  fi
fi

install -d -m 700 "$STATE" "$BACKUPS"
install -d "$(dirname "$LOGFILE")"
touch "$LOGFILE"
chmod 640 "$LOGFILE"
rm -f "${RESULT:?}"
start=$(wc -l < "$LOGFILE")
env_args=(--setenv=WV_SSH_CONN="$WV_SSH_CONN" --setenv=WV_PLAZO="${WV_PLAZO:-300}" --setenv=LANG=C.UTF-8)
if [ -n "${WV_TEST:-}" ]; then env_args+=(--setenv=WV_ROOT="$ROOT"); fi
# el nombre fijo del servicio impide dos instaladores a la vez
systemd-run --quiet --collect --unit="$UNIT" "${env_args[@]}" bash "$INSTALL_DIR/install.sh" --interno "${selected[@]}" ||
  fallo "no se pudo iniciar el servicio $UNIT (hay otro instalador en marcha?)"
follow "$start"
