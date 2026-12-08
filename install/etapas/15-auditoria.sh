#!/usr/bin/env bash
# Auditoria del sistema (auditd y sus reglas). Pide reiniciar
# datos:
source "$(dirname "${BASH_SOURCE[0]}")/../lib.sh"

C=$REPO_DIR/configs

paso "Paquetes"
apt_wv install auditd
# AIDE se instala aqui y se configura en la etapa 16: las reglas vigilan /etc/aide y deben
# conocer todos los programas antes de generarse. Sin recomendados: evita correo y cron
apt_wv install --no-install-recommends aide aide-common
# la instalacion de AIDE intenta una revision sin base y deja el servicio marcado como fallido
systemctl reset-failed dailyaidecheck.service dailyaidecheck-buildcache.service 2>/dev/null || true
ok "auditd y AIDE"

paso "Reglas de auditoria"
bash "$C/audit/audit-setup.sh" "$C/audit/60-wv.rules" || fallo "no se pudieron cargar las reglas de auditoria"
systemctl start auditd
ok "cargadas"

if ! auditoria_en_arranque; then
  aviso "hay que reiniciar para que se audite desde el arranque"
  exit "$REBOOT_CODE"
fi
