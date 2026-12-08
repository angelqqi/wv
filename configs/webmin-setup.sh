#!/bin/bash
# G4 webmin hardening: bind tun0 IP, TLS, 15min timeout, one web user (root web login removed)
# Usage (as root): webmin-setup.sh <initial-account>   (same name as `breakglass` in /etc/wv-vpn/wv.conf)
# Only for a NEW installation. Then: wv-webmin-no-root, wv-webmin-logs, create admins, close the initial account.
set -e
U="${1:?usage: webmin-setup.sh <initial-account>}"
echo "$U" | grep -qE '^[a-z_][a-z0-9_-]{0,31}$' && [ "$U" != root ] || { echo "ERROR: bad account name: $U" >&2; exit 1; }
id "$U" >/dev/null 2>&1 || { echo "ERROR: account $U does not exist" >&2; exit 1; }
cd "${WV_WEBMIN_DIR:-/etc/webmin}"
# it rewrites miniserv.users: never run it again once admin accounts exist
if grep -q '^adm-' miniserv.users; then echo "ERROR: admin accounts exist, refusing (would remove their web access)" >&2; exit 1; fi
cp -a --update=none miniserv.conf miniserv.conf.bak; cp -a --update=none miniserv.users miniserv.users.bak; cp -a --update=none webmin.acl webmin.acl.bak
setkv(){ if grep -q "^$1=" miniserv.conf; then sed -i "s|^$1=.*|$1=$2|" miniserv.conf; else echo "$1=$2" >> miniserv.conf; fi; }
setkv bind 10.8.0.1
setkv ipv6 0
setkv ssl 1
setkv logouttime 15
setkv blockhost_failures 3
setkv blockhost_time 300
setkv blockuser_failures 3
setkv blockuser_time 300
# web user = clone of root ACLs, auth via PAM (unix pw), root web login removed
for f in */root.acl; do if [ -f "$f" ]; then cp --update=none "$f" "${f%root.acl}$U.acl"; fi; done
if [ -f root.acl ]; then cp --update=none root.acl "$U.acl"; fi
sed -n "s/^root:/$U:/p" webmin.acl.bak > /tmp/user.line
grep -v "^\(root\|$U\):" webmin.acl > /tmp/acl.new || true; cat /tmp/user.line >> /tmp/acl.new
install -m 600 -o root -g root /tmp/acl.new webmin.acl
printf '%s:x:0\n' "$U" > miniserv.users; chmod 600 miniserv.users
rm -f /tmp/acl.new /tmp/user.line
