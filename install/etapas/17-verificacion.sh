#!/usr/bin/env bash
# Revision completa del servidor (wv-vpn check). No cambia nada
# datos:
source "$(dirname "${BASH_SOURCE[0]}")/../lib.sh"

paso "Revision completa"
"$ROOT/usr/local/sbin/wv-vpn" check ||
  fallo "la revision encontro problemas (arriba). Corrijalos y ejecute: sudo wv-install"
ok "sin problemas"
printf '\n   Reinicie una vez mas (sudo reboot) y repita la revision con: sudo wv-vpn check\n'
