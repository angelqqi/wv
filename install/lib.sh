# Watchtower Vault - funciones comunes del instalador. Se carga con "source".
set -euo pipefail

INSTALL_DIR=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
REPO_DIR=$(dirname "$INSTALL_DIR")
ROOT=${WV_ROOT:-}                     # solo para pruebas: prefijo de las rutas del sistema
CONFIG=$ROOT/etc/wv-vpn/install.json
STATE=$ROOT/var/lib/wv-install
BACKUPS=$ROOT/var/backups/wv-install
LOGFILE=$ROOT/var/log/wv-install.log
REBOOT_CODE=10                        # la etapa termino y hay que reiniciar
CONFIRM_CODE=11                       # la etapa aplico un cambio que hay que confirmar
WAIT_CODE=12                          # la etapa espera algo que debe hacer la persona
PENDING=$STATE/pendiente
OPT=$ROOT/opt/watchtower               # todo lo propio: programas y copia del instalador
PROGRAMS=$OPT/programas
OFFICIAL=$OPT/instalador

paso()  { printf '\n>> %s\n' "$*"; }
ok()    { printf '   OK: %s\n' "$*"; }
aviso() { printf '   AVISO: %s\n' "$*"; }
fallo() { printf '\nERROR: %s\n' "$*" >&2; exit 1; }

cfg()    { python3 "$INSTALL_DIR/config.py" "$CONFIG" get "$1"; }
subred() { python3 "$INSTALL_DIR/config.py" "$CONFIG" subred; }

# apt sin preguntas, conservando los archivos de configuracion y esperando si otro proceso lo usa
apt_wv() {
  DEBIAN_FRONTEND=noninteractive NEEDRESTART_SUSPEND=1 apt-get -y \
    -o DPkg::Lock::Timeout=600 -o Dpkg::Options::=--force-confdef -o Dpkg::Options::=--force-confold "$@"
}
# "apt-get update" devuelve exito aunque falle una descarga, salvo con Error-Mode=any
apt_actualizar_listas() { apt_wv -o APT::Update::Error-Mode=any update; }

# instala un programa propio en /opt/watchtower/programas y deja un acceso directo donde se busca
instalar_programa() { # $1 permisos  $2 origen  $3 ruta del acceso directo
  local dest=$PROGRAMS/${3##*/}
  install -d -m 755 "$OPT" "$PROGRAMS"
  install -m "$1" "$2" "$dest"
  install -d "$(dirname "$ROOT$3")"
  ln -sfn "$dest" "$ROOT$3"
}
# la cuenta inicial sigue entrando por SSH despues de la etapa 12
cuenta_abierta() {
  [ -e "$STATE/12.hecha" ] && ! grep -qE '^AllowGroups wv-admin$' "$ROOT/etc/ssh/sshd_config.d/10-hardening.conf" 2>/dev/null
}

auditoria_en_arranque() { grep -qw audit=1 "$ROOT/proc/cmdline"; }

hay_wv_instalado() { [ -e "$ROOT/usr/local/sbin/wv-vpn" ]; }

# con el servidor ya configurado la etapa 02 no cambia la red: no se tocan reglas ni perfiles
# con una direccion que el equipo no tiene
exigir_ip_actual() {
  hay_wv_instalado || return 0
  ip -4 -o addr show | grep -qF "inet $(cfg address) " ||
    fallo "los datos dicen $(cfg address) pero el servidor no tiene esa direccion: cambiela con 'sudo wv-setip' y luego 'sudo wv-install --datos'"
}

# --- instalacion remota
# datos de la conexion SSH desde la que se lanzo el instalador: "IPcliente puerto IPservidor puerto"
es_remoto() { [ -n "${WV_SSH_CONN:-}" ]; }

exigir_cliente_en_red() {
  local client=${WV_SSH_CONN%% *}
  python3 "$INSTALL_DIR/config.py" "$CONFIG" en-red "$client" ||
    fallo "su equipo ($client) no esta en la red $(subred): despues del cambio no podria entrar. No se cambia nada."
}

# programa la reversion automatica de la etapa $1 con el script $2
armar_reversion() {
  systemd-run --quiet --collect --unit="wv-revertir-$1" --on-active="${WV_PLAZO:-300}s" bash "$2"
}
quitar_reversion() { systemctl stop "wv-revertir-$1.timer" 2>/dev/null || true; }

# deja la etapa $1 esperando confirmacion; $2 = IP por la que debe entrar la conexion nueva (o -)
pedir_confirmacion() {
  printf '%s %s %s\n' "$1" "$2" "${WV_SSH_CONN// /,}" > "$PENDING"
}
instrucciones_confirmacion() { # $1 = IP del servidor
  printf '\n   IMPORTANTE: tiene %s segundos para confirmar este cambio.\n' "${WV_PLAZO:-300}"
  printf '   Abra una conexion NUEVA y ejecute:\n'
  printf '       ssh %s@%s\n' "$(cfg initial_account)" "$1"
  printf '       sudo wv-install --confirmar\n'
  printf '   Si no confirma, el cambio se deshace solo.\n'
}

# permite un puerto solo desde la red local; si la red cambio, quita la regla anterior
regla_lan() { # $1 puerto  $2 tcp|udp  $3 comentario
  local net old
  net=$(subred)
  ufw allow from "$net" to any port "$1" proto "$2" comment "$3"
  old=$(cat "$STATE/red-$1" 2>/dev/null || true)
  if [ -n "$old" ] && [ "$old" != "$net" ]; then
    ufw delete allow from "$old" to any port "$1" proto "$2" || true
  fi
  echo "$net" > "$STATE/red-$1"
}
# copia la primera vez el archivo original antes de reemplazarlo
respaldar() {
  if [ -e "$1" ] && [ ! -e "$BACKUPS/$(basename "$1").original" ]; then
    cp -a "$1" "$BACKUPS/$(basename "$1").original"
  fi
}
