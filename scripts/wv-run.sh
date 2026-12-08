#!/usr/bin/env bash
# wv-run.sh "<remote cmd>"   run on VM (use s <cmd> for sudo), show output, append to COMMANDS.log
# wv-run.sh --put <local> <remote>   scp file to VM
# env: WV_PW (sudo pw of WV_USER), WV_HOST (default 192.168.1.15), WV_USER (default vault), WV_KEY (its SSH key), WV_KNOWN_HOSTS (other known_hosts file)
H="${WV_HOST:-192.168.1.15}"; U="${WV_USER:-vault}"; LOG="$(dirname "$0")/../COMMANDS.log"
K=(-i "${WV_KEY:-$HOME/.ssh/wv_ed25519}" -o IdentitiesOnly=yes -o StrictHostKeyChecking=accept-new -o ConnectTimeout=8)
[ -z "${WV_KNOWN_HOSTS:-}" ] || K+=(-o UserKnownHostsFile="$WV_KNOWN_HOSTS")
ts(){ date '+%Y-%m-%d %H:%M:%S %Z'; }
if [ "$1" = "--put" ]; then
  echo "[$(ts)] PUT $2 -> $3" | tee -a "$LOG"; scp "${K[@]}" "$2" "$U@$H:$3" 2>&1 | tee -a "$LOG"; exit "${PIPESTATUS[0]}"
fi
CMD="$1"
{ echo; echo "[$(ts)] $U \$ $CMD"; } | tee -a "$LOG"
remote(){ printf '%s\n' "s(){ echo '$WV_PW' | sudo -S -p '' \"\$@\"; }" "$CMD" | ssh "${K[@]}" "$U@$H" 'bash -s' 2>&1; }
remote | tee -a "$LOG"; rc=${PIPESTATUS[0]}
echo "[exit $rc]" | tee -a "$LOG"; exit $rc
