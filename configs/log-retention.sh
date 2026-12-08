#!/bin/bash
# LOGS: keep system logs 13 weeks (like Webmin) and write the Samba audit to its own file.
# Installed as /usr/local/sbin/wv-log-retention. Run as root. Idempotent: re-run if `wv-vpn check` reports it.
#  1) rotate 13 in /etc/logrotate.d/rsyslog and /etc/logrotate.d/ufw (package files)
#  2) /etc/rsyslog.d/30-wv-samba-audit.conf (read before 50-default.conf)
#  3) /etc/logrotate.d/wv-samba-audit
#  4) /etc/logrotate.d/wv-samba-auth (logins and rejected accesses; needs `log level` in smb.conf)
# After running: rsyslogd -N1 && systemctl restart rsyslog
set -eu
ROTD="${WV_ROTD:-/etc/logrotate.d}"
SYSD="${WV_SYSD:-/etc/rsyslog.d}"
for f in "$ROTD/rsyslog" "$ROTD/ufw"; do
  [ -f "$f" ] && grep -qE '^[[:space:]]*rotate [0-9]+' "$f" || { echo "ERROR: $f missing or without 'rotate': review by hand" >&2; exit 1; }
done
[ -d "$SYSD" ] || { echo "ERROR: rsyslog is not installed" >&2; exit 1; }
sed -i -E 's/^([[:space:]]*rotate) [0-9]+/\1 13/' "$ROTD/rsyslog" "$ROTD/ufw"
# not /var/log/samba/: rsyslog runs as syslog and cannot create files there
cat > "$SYSD/30-wv-samba-audit.conf" <<'CONF'
# managed by wv-log-retention - Samba audit (vfs_full_audit) in its own file, not repeated in syslog
:programname, isequal, "smbd_audit" /var/log/samba-audit.log
& stop
CONF
cat > "$ROTD/wv-samba-audit" <<'ROTATE'
# managed by wv-log-retention - weekly, 13 old files kept (about 3 months)
/var/log/samba-audit.log {
    weekly
    rotate 13
    compress
    delaycompress
    missingok
    notifempty
    create 0640 syslog adm
    postrotate
        /usr/lib/rsyslog/rsyslog-rotate
    endscript
}
ROTATE
# copytruncate: smbd keeps the file open (a line written during the copy can be lost)
cat > "$ROTD/wv-samba-auth" <<'ROTATE'
# managed by wv-log-retention - weekly, 13 old files kept (about 3 months)
/var/log/samba/log.smbd {
    weekly
    rotate 13
    copytruncate
    compress
    missingok
    notifempty
}
ROTATE
chmod 644 "$SYSD/30-wv-samba-audit.conf" "$ROTD/wv-samba-audit" "$ROTD/wv-samba-auth"
echo "log-retention applied (restart rsyslog)"
