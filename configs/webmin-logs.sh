#!/bin/bash
# G8: keep Webmin logs 13 weeks instead of Webmin deleting them every 168 h.
# Installed as /usr/local/sbin/wv-webmin-logs. Run as root. Idempotent: re-run if `wv-vpn check` reports it.
#  1) logclear=0 in miniserv.conf (web access log) and in webmin config (actions log)
#  2) /etc/logrotate.d/wv-webmin
# Does NOT set Webmin's own "logrotate=1" mode: it deletes diffs/annotations when it finds the log emptied.
# After running: systemctl reload-or-restart webmin
set -eu
CONF="${WV_CONF:-/etc/webmin/miniserv.conf}"
GCONF="${WV_GCONF:-/etc/webmin/config}"
ROT="${WV_ROTATE:-/etc/logrotate.d/wv-webmin}"
[ -f "$CONF" ] && [ -f "$GCONF" ] || { echo "ERROR: Webmin config not found: review by hand" >&2; exit 1; }
[ -d "$(dirname "$ROT")" ] || { echo "ERROR: logrotate is not installed" >&2; exit 1; }
for f in "$CONF" "$GCONF"; do
  if grep -q '^logclear=' "$f"; then sed -i 's/^logclear=.*/logclear=0/' "$f"; else echo 'logclear=0' >> "$f"; fi
done
# copytruncate: works even if Webmin keeps the file open (a line written during the copy can be lost)
cat > "$ROT" <<'ROTATE'
# managed by wv-webmin-logs - weekly, 13 old files kept (about 3 months)
/var/webmin/webmin.log /var/webmin/miniserv.log /var/webmin/miniserv.error {
    weekly
    rotate 13
    copytruncate
    compress
    missingok
    notifempty
}
ROTATE
chmod 644 "$ROT"
echo "webmin-logs applied (reload webmin)"
