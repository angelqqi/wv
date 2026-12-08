#!/usr/bin/env bash
# Quitar servicios que sobran y endurecer el nucleo, modulos y tareas programadas
# datos:
source "$(dirname "${BASH_SOURCE[0]}")/../lib.sh"

C=$REPO_DIR/configs
SYSCTL=$ROOT/etc/sysctl.d/60-wv-hardening.conf
ESSENTIAL='python3 netplan.io openssh-server ufw sudo sudo-rs chrony open-vm-tools apparmor rsyslog whiptail cloud-init
unattended-upgrades systemd apt dpkg libpam-modules linux-generic'

installed() { dpkg-query -W -f='${db:Status-Abbrev}' "$1" 2>/dev/null | grep -q '^ii'; }
# simula la orden y se detiene si arrastraria algun paquete esencial
revisar_borrado() {
  local out p
  out=$(apt-get -s "$@") || fallo "no se pudo simular: apt-get $*"
  for p in $ESSENTIAL; do
    if grep -qE "^(Remv|Purg) $p( |:|$)" <<<"$out"; then fallo "quitar estos paquetes tambien quitaria $p: no se cambia nada"; fi
  done
  grep -E '^(Remv|Purg) ' <<<"$out" | awk '{print "   se quitara: " $2}' || true
}

paso "Paquetes que un servidor de archivos no usa"
keep=()
if command -v multipath >/dev/null && [ -n "$(multipath -ll 2>/dev/null)" ]; then
  keep+=(multipath-tools); aviso "hay discos con varias rutas en uso: se conserva multipath-tools"
fi
if command -v iscsiadm >/dev/null && iscsiadm -m session >/dev/null 2>&1; then
  keep+=(open-iscsi); aviso "hay discos de red iSCSI conectados: se conserva open-iscsi"
fi
if command -v snap >/dev/null && snap list 2>/dev/null | awk 'NR>1 {print $1}' | grep -qvE '^(core[0-9]*|snapd|hwctl|bare)$'; then
  keep+=(snapd); aviso "hay programas snap instalados por alguien: se conserva snapd"
fi
remove=()
for p in modemmanager multipath-tools open-iscsi udisks2 apport snapd lxd-installer fwupd telnet inetutils-telnet ftp tnftp; do
  if installed "$p" && [[ " ${keep[*]-} " != *" $p "* ]]; then remove+=("$p"); fi
done
changed=no
if [ ${#remove[@]} -gt 0 ]; then
  for p in secureboot-db sbsigntool; do if installed "$p"; then apt-mark manual "$p" >/dev/null; fi; done
  extra=()
  if [[ " ${remove[*]} " == *" ftp "* ]]; then extra=(ftp-ssl-); fi   # que apt no instale otro "ftp" en su lugar
  revisar_borrado purge "${remove[@]}" "${extra[@]}"
  apt_wv purge "${remove[@]}" "${extra[@]}"
  changed=yes
fi
revisar_borrado autoremove --purge
apt_wv autoremove --purge
ok "sin paquetes sobrantes"

paso "Mensajes publicitarios de inicio y teclas de emergencia"
systemctl disable --now motd-news.timer update-notifier-motd.timer 2>/dev/null || true
systemctl mask motd-news.service motd-news.timer update-notifier-motd.service update-notifier-motd.timer \
  ctrl-alt-del.target debug-shell.service
systemctl reset-failed || true
ok "desactivados"

paso "Parametros del nucleo y modulos"
cmp -s "$C/60-wv-sysctl.conf" "$SYSCTL" || changed=yes
install -D -m 644 "$C/60-wv-sysctl.conf" "$SYSCTL"
install -D -m 644 "$C/60-wv-core.conf" "$ROOT/etc/security/limits.d/60-wv-core.conf"
install -D -m 644 "$C/wv-modules.conf" "$ROOT/etc/modprobe.d/wv-modules.conf"
# UFW aplica su propio archivo al arrancar y desactivaria el registro de paquetes imposibles
sed -i -E 's#^(net/ipv4/conf/(all|default)/log_martians)=0#\1=1#' "$ROOT/etc/ufw/sysctl.conf"
systemctl restart systemd-sysctl
ufw reload >/dev/null
for kv in net.ipv4.ip_forward=0 kernel.kptr_restrict=2 fs.suid_dumpable=0 net.ipv4.conf.all.log_martians=1; do
  got=$(sysctl -n "${kv%=*}")
  [ "$got" = "${kv#*=}" ] || fallo "el parametro ${kv%=*} quedo en $got y debia ser ${kv#*=}"
done
ok "aplicados"

paso "Tareas programadas solo para root"
chmod 600 "$ROOT/etc/crontab"
chmod 700 "$ROOT"/etc/cron.{hourly,daily,weekly,monthly,yearly,d}
echo root > "$ROOT/etc/cron.allow"
chown root:crontab "$ROOT/etc/cron.allow"
chmod 640 "$ROOT/etc/cron.allow"
ok "permisos ajustados"

if [ "$changed" = yes ]; then
  aviso "hay que reiniciar para completar estos cambios"
  exit "$REBOOT_CODE"
fi
