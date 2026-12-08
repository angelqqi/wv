#!/bin/bash
# D20: password expiry (CIS 5.4.1.1, 5.4.1.2, 5.4.1.3, 5.4.1.5) and default umask (CIS 5.4.3.3).
# Installed as /usr/local/sbin/wv-pw-aging. Run as root. Idempotent: re-run if `wv-vpn check` reports it.
#  1) /etc/login.defs: defaults for new accounts + UMASK (used by pam_umask)
#  2) useradd -D -f: default inactivity lock for new accounts
#  3) chage: same values on every account that already has a password (locked ones included)
# Changes nothing if any account would be expired at once: renew that password first.
# Values: /etc/wv-vpn/passwords.json, read and validated by wv-pw-policy (see configs/passwords/README.md).
set -eu
MASK=027
POLICY="${WV_PW_POLICY:-/usr/local/sbin/wv-pw-policy}"
values=$(python3 "$POLICY") || { echo "ERROR: nothing changed (password expiry settings)" >&2; exit 1; }
read -r MAX MIN WARN INACTIVE <<<"$values"
DEFS="${WV_LOGIN_DEFS:-/etc/login.defs}"
SHADOW="${WV_SHADOW:-/etc/shadow}"
BAK="${WV_BAK:-/root/pw-aging-bak}"
[ -r "$DEFS" ] && [ -r "$SHADOW" ] || { echo "ERROR: cannot read $DEFS or $SHADOW (run as root)" >&2; exit 1; }
today=$(( $(date +%s) / 86400 ))

# accounts with a password hash, also if locked with "!"
users=$(awk -F: '$2 ~ /^!*\$/ {print $1}' "$SHADOW")
unsafe=$(awk -F: -v t="$today" -v max="$MAX" \
  '$2 ~ /^\$/ && ($3 !~ /^[0-9]+$/ || $3 == 0 || $3 > t || $3 + max < t) {print $1}' "$SHADOW")
if [ -n "$unsafe" ]; then
  echo "ERROR: nothing changed. Last password change missing, forced, in the future or older than $MAX days:" >&2
  echo "$unsafe" >&2
  exit 1
fi

# copy of the original files, only the first time
if [ ! -d "$BAK" ]; then
  install -d -m 700 "$BAK"
  cp -p "$DEFS" "$SHADOW" "$BAK/"
  useradd -D > "$BAK/useradd-D.txt"
fi

for kv in "PASS_MAX_DAYS $MAX" "PASS_MIN_DAYS $MIN" "PASS_WARN_AGE $WARN" "UMASK $MASK"; do
  k=${kv% *}; v=${kv#* }
  if grep -qE "^[[:space:]]*$k[[:space:]]" "$DEFS"; then
    sed -i -E "s/^[[:space:]]*$k[[:space:]].*/$k\t$v/" "$DEFS"
  else
    printf '%s\t%s\n' "$k" "$v" >> "$DEFS"
  fi
done

useradd -D -f "$INACTIVE"

for u in $users; do
  chage --maxdays "$MAX" --mindays "$MIN" --warndays "$WARN" --inactive "$INACTIVE" "$u"
  echo "aging set: $u"
done
echo "pw-aging applied (umask is used by new sessions)"
