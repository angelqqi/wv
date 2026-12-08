#!/usr/bin/env bash
# APT date check + HTTPS repositories, persistent compressed journal. Safe to run again.
# Usage (root, from the folder holding the 3 files): bash system-extra-setup.sh
set -euo pipefail
cd "$(dirname "$0")"
[ "$(id -u)" = 0 ] || { echo "Ejecutar con sudo."; exit 1; }
SRC=/etc/apt/sources.list.d/ubuntu.sources
BAK=/root/ubuntu.sources.bak

install -m 644 -o root -g root 60-wv-apt /etc/apt/apt.conf.d/60-wv-apt

if grep -q '^URIs: http://' "$SRC"; then
  cp -p "$SRC" "$BAK"
  sed -i 's|^URIs: http://|URIs: https://|' "$SRC"
fi
# apt-get update returns 0 on download errors unless Error-Mode=any
if ! apt-get -o APT::Update::Error-Mode=any update; then
  [ -f "$BAK" ] && cp -p "$BAK" "$SRC"
  echo "ERROR: apt-get update falló; se restauraron los repositorios anteriores."
  exit 1
fi

install -d -m 755 -o root -g root /etc/systemd/journald.conf.d
install -m 644 -o root -g root 60-wv-journald.conf /etc/systemd/journald.conf.d/60-wv.conf
systemctl restart systemd-journald
systemctl is-active systemd-journald rsyslog
echo "OK"
