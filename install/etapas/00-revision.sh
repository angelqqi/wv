#!/usr/bin/env bash
# Revision previa del equipo (no cambia nada)
# datos: initial_account
source "$(dirname "${BASH_SOURCE[0]}")/../lib.sh"

paso "Sistema operativo"
. "$ROOT/etc/os-release"
[ "${ID:-}" = ubuntu ] && [ "${VERSION_ID:-}" = 26.04 ] ||
  fallo "se necesita Ubuntu Server 26.04 (este equipo: ${PRETTY_NAME:-desconocido})"
[ "$(dpkg --print-architecture)" = amd64 ] || fallo "se necesita un equipo de 64 bits (amd64)"
ok "$PRETTY_NAME"

paso "Programas que usa el instalador"
for p in python3 netplan ip ping apt-get systemctl timedatectl ufw chronyc; do
  command -v "$p" >/dev/null || fallo "falta el programa $p"
done
ok "presentes"

paso "Cuenta inicial"
u=$(cfg initial_account)
id -nG "$u" | tr ' ' '\n' | grep -qx sudo || fallo "la cuenta $u no puede usar sudo"
ok "$u tiene permisos de administracion"

paso "Espacio en disco"
free_gb=$(df -BG --output=avail "${ROOT:-/}" | tail -1 | tr -dc 0-9)
[ "$free_gb" -ge 10 ] || fallo "quedan $free_gb GB libres y se necesitan al menos 10"
ok "$free_gb GB libres"
if command -v vgs >/dev/null; then
  unused=$(vgs --noheadings --units g --nosuffix -o vg_free 2>/dev/null | awk '{s+=$1} END {printf "%d", s}')
  [ "${unused:-0}" -lt 1 ] ||
    aviso "hay $unused GB sin asignar en el disco (Ubuntu lo deja asi por defecto). El instalador no lo cambia."
fi

paso "Internet"
getent hosts archive.ubuntu.com >/dev/null || fallo "no se resuelven nombres: revise el cable, la red y el DNS"
ok "nombres resueltos"
