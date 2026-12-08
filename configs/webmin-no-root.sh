#!/bin/bash
# G8: nobody logs in to Webmin as root. Idempotent: re-run after a Webmin update if `wv-vpn check` reports it.
#  1) PAM refuses user root for the webmin service, before the common-* stack (faillock is never reached)
#  2) miniserv sudo=0
#  3) Webmin keeps using PAM: its start test runs as pam_test_user and by default that is root, which rule 1
#     rejects before the password prompt, so Webmin silently stopped using PAM (no faillock). The test user must
#     NOT exist (a real account gets locked by the repeated tests). pam_only=1: without PAM, Webmin does not start.
# Needs a Webmin reload afterwards (this script does not do it).
# Installed as /usr/local/sbin/wv-webmin-no-root. Run as root. Paths can be overridden for tests (WV_PAM, WV_CONF).
set -eu
PAM="${WV_PAM:-/etc/pam.d/webmin}"
CONF="${WV_CONF:-/etc/webmin/miniserv.conf}"
RULE='auth requisite pam_succeed_if.so user != root'
TESTUSER=wv-pamtest
! getent passwd "$TESTUSER" >/dev/null || { echo "ERROR: account $TESTUSER must not exist" >&2; exit 1; }
# stop instead of guessing if the file no longer looks as expected
grep -q '^@include common-auth' "$PAM" || { echo "ERROR: $PAM changed (no '@include common-auth'): review by hand" >&2; exit 1; }
[ -f "$CONF" ] || { echo "ERROR: $CONF not found" >&2; exit 1; }
grep -qxF "$RULE" "$PAM" || sed -i "0,/^@include common-auth/s//$RULE\n&/" "$PAM"
setkv(){ if grep -q "^$1=" "$CONF"; then sed -i "s/^$1=.*/$1=$2/" "$CONF"; else echo "$1=$2" >> "$CONF"; fi; }
setkv sudo 0
setkv pam_test_user "$TESTUSER"
setkv pam_only 1
echo "webmin-no-root applied"
