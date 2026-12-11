#!/usr/bin/env bash
# wv-internet: acceso a la VPN desde internet (teletrabajo). Es opcional: apagado, el servidor solo acepta la VPN desde la red local.
#   sudo wv-internet estado
#   sudo wv-internet activar DIRECCION [URL-de-actualizacion | -]   (- = la URL por la entrada estandar) DIRECCION = nombre de dominio o IP publica fija
#   sudo wv-internet desactivar
#   sudo wv-internet aplicar      deja el sistema como dice /etc/wv-vpn/internet.json (se puede editar a mano)
#   sudo wv-internet actualizar   un aviso de IP al DNS (lo llama el temporizador; con tipo "url")
#   sudo wv-internet verificar    problemas (lo usa "wv-vpn check")
#   estado y verificar aceptan --json al final (un solo objeto JSON para la app)
# Hace: regla UFW 1194/udp desde cualquier origen, direccion "remote" de los perfiles y temporizador de actualizacion.
# NO toca SSH, Webmin ni Samba: siguen cerrados a internet. Con tipo "ninguno" el usuario puede usar su propio script
# (cron o temporizador): la revision de integridad y la auditoria lo avisan como cualquier cambio.
set -euo pipefail

ROOT=${WV_ROOT:-}                       # solo para pruebas: prefijo de las rutas del sistema
CFG=$ROOT/etc/wv-vpn/internet.json
INSTALL=$ROOT/etc/wv-vpn/install.json
STATE=$ROOT/var/lib/wv-internet
TEMPLATE=$ROOT/etc/openvpn/client-template.ovpn
PROFILES=$ROOT/root/wv-vpn-out
LOGF=$ROOT/var/log/wv-vpn.log
TIMER=wv-internet-ddns.timer

fail() { echo "ERROR: $*" >&2; exit 1; }
note() { [ ! -e "$LOGF" ] || echo "$(date '+%F %T') ${SUDO_USER:-root} wv-internet $*" >> "$LOGF"; }
# --json: la misma orden, un solo objeto JSON (lo arma wv_common.py)
if [ "${*: -1}" = --json ]; then
  set -- "${@:1:$#-1}"
  case ${1:-} in estado) kind=kv ;; verificar) kind=check ;; *) fail "--json solo con estado o verificar" ;; esac
  rc=0; out=$(bash "$0" "$@" 2>&1) || rc=$?
  exec python3 -B "$(dirname "$(readlink -f "$0")")/wv_common.py" envelope "$kind" "$rc" <<<"$out"
fi

[ -n "${WV_TEST:-}" ] || [ "$(id -u)" -eq 0 ] || fail "ejecute con sudo: sudo wv-internet"

# un solo bloqueo para todas las herramientas wv que cambian algo; quien llama a otra se lo deja ya tomado (WV_LOCK_HELD)
bloquear() { # $1 = segundos de espera (sin $1: avisa si hay otra en ejecucion)
  [ -z "${WV_LOCK_HELD:-}" ] || return 0
  exec 9>"$ROOT/run/lock/wv-vpn.lock"
  if [ -n "${1:-}" ]; then flock -w "$1" 9; else flock -n 9; fi || fail "hay otra herramienta wv en ejecución"
  export WV_LOCK_HELD=1
}

# lee, valida y escribe el archivo de ajustes (python: no se arma JSON a mano)
pyjson() { python3 - "$CFG" "$@" <<'PY'
import ipaddress, json, os, re, sys, tempfile
path, op, *args = sys.argv[1:]
DEFAULT = {"activo": False, "direccion": "", "actualizador": {"tipo": "ninguno", "url": ""}}
HOST = re.compile(r'^([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}$')
URL = re.compile(r'^https://([a-z0-9]([a-z0-9-]*[a-z0-9])?\.)+[a-z]{2,63}(:443)?/[\x21\x23-\x5b\x5d-\x7e]*$')   # sin comillas ni barra invertida: la URL va entre comillas en la entrada de curl

def load():
    try:
        d = json.load(open(path))
    except FileNotFoundError:
        return json.loads(json.dumps(DEFAULT))
    except ValueError as e:
        sys.exit(f'{path}: no es JSON valido ({e})')
    if not isinstance(d, dict):
        sys.exit(f'{path}: debe ser un objeto JSON')
    return d

def problems(d):
    bad = []
    extra = set(d) - set(DEFAULT)
    if extra: bad.append('claves desconocidas: ' + ', '.join(sorted(extra)))
    if not isinstance(d.get('activo'), bool): bad.append('"activo" debe ser true o false')
    dire = d.get('direccion', '')
    if not isinstance(dire, str): bad.append('"direccion" debe ser texto'); dire = ''
    act = d.get('actualizador', {})
    if not isinstance(act, dict): bad.append('"actualizador" debe ser un objeto'); act = {}
    tipo, url = act.get('tipo', 'ninguno'), act.get('url', '')
    if tipo not in ('ninguno', 'url'): bad.append('actualizador.tipo debe ser "ninguno" o "url"')
    if not isinstance(url, str): bad.append('actualizador.url debe ser texto'); url = ''
    if dire:
        try:
            ip = ipaddress.IPv4Address(dire)
            if ip.is_loopback or ip.is_link_local or ip.is_multicast or ip.is_unspecified or ip.is_reserved:
                bad.append(f'{dire} no sirve como direccion de acceso')
        except ValueError:
            if not HOST.match(dire) or len(dire) > 253:
                bad.append(f'"{dire}" no es un nombre de dominio ni una IPv4 valida (en minusculas, sin espacios)')
    if d.get('activo') is True and not dire: bad.append('para activar el acceso falta "direccion"')
    if tipo == 'url':
        if not url: bad.append('actualizador.tipo "url" necesita actualizador.url')
        elif not URL.match(url): bad.append('actualizador.url debe ser https://dominio/ruta, sin espacios y por el puerto 443')
        if d.get('activo') is True and dire and re.fullmatch(r'[0-9.]+', dire):
            bad.append('el actualizador de DNS no tiene sentido con una IP fija: use tipo "ninguno"')
    return bad

def save(d):
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path))
    with os.fdopen(fd, 'w') as f:
        json.dump(d, f, indent=2, ensure_ascii=False); f.write('\n')
    os.chmod(tmp, 0o600)
    os.replace(tmp, path)

d = load()
if op == 'validar':
    bad = problems(d)
    for b in bad: print(b)
    sys.exit(1 if bad else 0)
if op == 'get':
    a = d.get('actualizador', {}) if isinstance(d.get('actualizador'), dict) else {}
    k = args[0]
    v = {'activo': 'si' if d.get('activo') is True else 'no', 'direccion': d.get('direccion', ''),
         'tipo': a.get('tipo', 'ninguno'), 'url': a.get('url', '')}[k]
    print(v)
if op == 'set':                       # set ACTIVO DIRECCION TIPO, URL en WV_URL (valida antes de guardar)
    activo, dire, tipo = args
    url = os.environ.get('WV_URL', '')   # la URL lleva una clave: por el entorno, nunca como argumento
    # al pegar desde otro programa suelen venir espacios o saltos de linea (Windows: \r) en los extremos
    d = {'activo': activo == 'si', 'direccion': dire.strip().lower(), 'actualizador': {'tipo': tipo, 'url': url.strip()}}
    bad = problems(d)
    if bad: sys.exit('\n'.join(bad))
    save(d)
PY
}

get() { pyjson get "$1"; }
lan_ip() { python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["address"].split("/")[0])' "$INSTALL"; }
tpl_remote() { awk '$1=="remote" {print $2; exit}' "$TEMPLATE" 2>/dev/null || true; }
rule_open() { ufw status | grep -Eq '^1194/udp[[:space:]]+ALLOW[[:space:]]+Anywhere'; }

# direccion que deben llevar los perfiles segun los ajustes
expected_remote() { if [ "$(get activo)" = si ]; then get direccion; else lan_ip; fi; }

set_template() { # deja "remote" de la plantilla como corresponde
  [ -f "$TEMPLATE" ] || return 0
  local want cur prev
  cur=$(tpl_remote); prev=$(cat "$STATE/anterior" 2>/dev/null || true)
  if [ "$(get activo)" = si ]; then
    want=$(get direccion)
    install -d -m 700 "$STATE"; echo "$want" > "$STATE/anterior"
  else
    # apagado: solo se devuelve la IP si el nombre lo puso esta herramienta (otro nombre elegido a mano se respeta)
    [ -n "$prev" ] && [ "$cur" = "$prev" ] || return 0
    want=$(lan_ip); rm -f "$STATE/anterior"
  fi
  sed -i -E "s/^(remote[[:space:]]+)[^[:space:]]+/\1$want/" "$TEMPLATE"
}

regen_profiles() { # perfiles ya creados con otra direccion se regeneran (mismas llaves); hay que volver a entregarlos
  local want f n stale=''
  want=$(expected_remote)
  for f in "$PROFILES"/*.ovpn; do
    [ -f "$f" ] || continue
    [ "$(awk '$1=="remote" {print $2; exit}' "$f")" = "$want" ] && continue
    n=${f##*/}; n=${n%.ovpn}
    if wv-vpn profile "$n" >/dev/null 2>&1; then stale="$stale $n"; else echo "AVISO: no se pudo regenerar el perfil de $n (wv-vpn profile $n)"; fi
  done
  [ -z "$stale" ] || echo "Perfiles regenerados con $want:$stale. Entreguelos de nuevo a cada usuario."
}

aplicar() {
  local bad
  bad=$(pyjson validar) || { echo "$bad" >&2; fail "ajustes no validos en $CFG"; }
  install -d -m 700 "$STATE"
  if [ "$(get activo)" = si ]; then
    rule_open || ufw allow 1194/udp comment 'openvpn internet' >/dev/null
    if [ "$(get tipo)" = url ]; then
      systemctl enable --now "$TIMER" >/dev/null
    else
      systemctl disable --now "$TIMER" >/dev/null 2>&1 || true
    fi
  else
    if rule_open; then ufw delete allow 1194/udp >/dev/null; fi
    systemctl disable --now "$TIMER" >/dev/null 2>&1 || true
  fi
  set_template
  regen_profiles
  note "aplicado activo=$(get activo) direccion=$(get direccion) actualizador=$(get tipo)"
}

actualizar() {
  [ "$(get activo)" = si ] && [ "$(get tipo)" = url ] || { echo "nada que actualizar (acceso apagado o sin actualizador)"; return 0; }
  install -d -m 700 "$STATE"
  local url resp rc=0 res=ok
  url=$(get url)
  # la URL lleva una clave: va por la entrada de curl, no por la linea de comandos
  resp=$(printf 'url = "%s"\n' "$url" | curl -K - --silent --show-error --fail --max-time 30 --proto '=https' --max-redirs 0 2>&1) || rc=$?
  if [ "$rc" -ne 0 ]; then res=fallo
  elif grep -q '^ERROR' <<<"$resp" && ! grep -qi 'has not changed' <<<"$resp"; then res=fallo; fi
  printf '%s|%s|%s\n' "$(date '+%F %T')" "$res" "$(head -c 160 <<<"$resp" | tr -d '\n\r|')" > "$STATE/ultimo"
  note "actualizar $res"
  [ "$res" = ok ]
}

verificar() {
  local bad want cur last when
  bad=$(pyjson validar 2>&1) || { echo "internet: /etc/wv-vpn/internet.json no es válido: $(tr '\n' ' ' <<<"$bad")"; return 0; }
  if [ "$(get activo)" = si ]; then
    rule_open || echo "internet: el acceso está activado pero falta la regla UFW 1194/udp desde cualquier origen (wv-internet aplicar)"
    want=$(get direccion); cur=$(tpl_remote)
    [ "$cur" = "$want" ] || echo "internet: la plantilla de perfil apunta a ${cur:-nada}, no a $want (wv-internet aplicar)"
    if [ "$(get tipo)" = url ]; then
      systemctl is-enabled --quiet "$TIMER" 2>/dev/null || echo "internet: el temporizador de actualización del DNS no está activado (wv-internet aplicar)"
      last=$(cat "$STATE/ultimo" 2>/dev/null || true)
      if [ -z "$last" ]; then echo "note: internet: el DNS aún no se ha actualizado"
      else
        when=$(date -d "${last%%|*}" +%s 2>/dev/null || echo 0)
        [[ $last == *"|ok|"* ]] || echo "note: internet: la última actualización del DNS falló (${last#*|})"
        [ $(( $(date +%s) - when )) -lt 1800 ] || echo "note: internet: la última actualización del DNS tiene más de 30 minutos (${last%%|*})"
      fi
    fi
  else
    ! rule_open || echo "internet: el puerto UDP 1194 está abierto a cualquier origen con el acceso desde internet apagado (wv-internet aplicar)"
  fi
}

estado() {
  echo "acceso_internet=$(get activo)"
  echo "direccion=$(get direccion)"
  echo "actualizador=$(get tipo)"
  if rule_open; then echo "puerto_1194_desde_internet=abierto"; else echo "puerto_1194_desde_internet=cerrado"; fi
  echo "perfiles_apuntan_a=$(tpl_remote)"
  [ ! -e "$STATE/ultimo" ] || echo "ultima_actualizacion=$(cat "$STATE/ultimo")"
}

case ${1:-} in
  estado) estado ;;
  validar) pyjson validar ;;
  aplicar) bloquear; aplicar ;;
  actualizar) bloquear 300; actualizar ;;
  verificar) verificar ;;
  plantilla) bloquear; set_template ;;
  activar)
    bloquear
    [ -n "${2:-}" ] || fail "uso: wv-internet activar DIRECCION [URL-de-actualizacion | -]"
    url=${3:-}; [ "$url" != "-" ] || IFS= read -r url || url=     # "-": la URL (lleva una clave) llega por la entrada estandar
    if [ -n "$url" ]; then t=url; else t=ninguno; fi
    WV_URL=$url pyjson set si "$2" "$t" || fail "no se activo nada: corrija lo anterior"
    aplicar; echo "Acceso desde internet ACTIVADO para ${2,,}. Falta el reenvio del puerto UDP 1194 en el router." ;;
  desactivar)
    bloquear
    WV_URL=$(get url) pyjson set no "$(get direccion)" "$(get tipo)" || fail "ajustes no validos"
    aplicar; echo "Acceso desde internet APAGADO: la VPN vuelve a aceptar solo la red local." ;;
  *) sed -n '2,10p' "$0" | sed 's/^# \{0,1\}//'; exit 1 ;;
esac
