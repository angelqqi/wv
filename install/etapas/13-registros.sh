#!/usr/bin/env bash
# Registros: conservacion de 13 semanas y auditoria de Samba en su propio archivo
# datos:
source "$(dirname "${BASH_SOURCE[0]}")/../lib.sh"

C=$REPO_DIR/configs

paso "Conservacion de los registros"
instalar_programa 750 "$C/log-retention.sh" /usr/local/sbin/wv-log-retention
WV_ROTD=$ROOT/etc/logrotate.d WV_SYSD=$ROOT/etc/rsyslog.d bash "$ROOT/usr/local/sbin/wv-log-retention" ||
  fallo "no se pudo configurar la conservacion de los registros"
ok "13 semanas"

paso "Servicio de registros"
rsyslogd -N1 >/dev/null 2>&1 || fallo "la configuracion de rsyslog tiene errores (rsyslogd -N1)"
systemctl restart rsyslog
systemctl is-active --quiet rsyslog || fallo "rsyslog no quedo activo (journalctl -u rsyslog)"
ok "activo"
