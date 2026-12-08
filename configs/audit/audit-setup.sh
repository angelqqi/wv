#!/usr/bin/env bash
# Watchtower Vault - configura auditd (repetible). Uso (como root): audit-setup.sh <60-wv.rules>
# Requiere el paquete auditd instalado. Reiniciar despues (parametros de arranque).
set -eu
rules="$1"
conf=/etc/audit/auditd.conf
install -o root -g root -m 640 "$rules" /etc/audit/rules.d/60-wv.rules

# CIS 6.2.3.10: una regla por cada programa con setuid/setgid
tmp=$(mktemp)
echo "# Generado por audit-setup.sh; repetir si se instalan programas nuevos" > "$tmp"
find / -xdev -perm /6000 -type f | sort | while read -r p; do
  echo "-a always,exit -F arch=b64 -F path=$p -F perm=x -F auid>=1000 -F auid!=unset -k privileged"
done >> "$tmp"
install -o root -g root -m 640 "$tmp" /etc/audit/rules.d/61-wv-privileged.rules
rm -f "$tmp"

[ -e "$conf.pre-wv" ] || cp -p "$conf" "$conf.pre-wv"
set_conf() {
  if grep -qE "^[[:space:]]*$1[[:space:]]*=" "$conf"; then
    sed -i -E "s|^[[:space:]]*$1[[:space:]]*=.*|$1 = $2|" "$conf"
  else
    echo "$1 = $2" >> "$conf"
  fi
}
set_conf max_log_file 32
set_conf num_logs 20
set_conf max_log_file_action ROTATE
set_conf space_left_action SYSLOG
set_conf admin_space_left_action SUSPEND
set_conf disk_full_action SUSPEND
set_conf disk_error_action SYSLOG

cat > /etc/default/grub.d/60-wv-audit.cfg <<'G'
# CIS 6.2.1.3 y 6.2.1.4
GRUB_CMDLINE_LINUX="$GRUB_CMDLINE_LINUX audit=1 audit_backlog_limit=8192"
G
chmod 644 /etc/default/grub.d/60-wv-audit.cfg
# /run/faillock solo nace con el primer uso: sin esto su regla no carga al arrancar
echo "d /run/faillock 0755 root root -" > /etc/tmpfiles.d/wv-faillock.conf
chmod 644 /etc/tmpfiles.d/wv-faillock.conf
systemd-tmpfiles --create /etc/tmpfiles.d/wv-faillock.conf
systemctl enable auditd
augenrules --load
update-grub
