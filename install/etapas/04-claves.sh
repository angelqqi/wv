#!/usr/bin/env bash
# Contrasenas y bloqueo de cuenta (PAM). Se prueba un inicio de sesion antes de darlo por bueno
# datos:
source "$(dirname "${BASH_SOURCE[0]}")/../lib.sh"

C=$REPO_DIR/configs
PAMD=$ROOT/etc/pam.d
PROF=$ROOT/usr/share/pam-configs
SEC=$ROOT/etc/security
LIBPAM=$ROOT/var/lib/pam
DIVERT=$ROOT/usr/local/share/wv-pam/unix.distrib
PROFILES=(faillock faillock_notify pwhistory unix)
CONFS=(pwquality.conf.d/50-wv.conf faillock.conf pwhistory.conf)
source_of() { case $1 in pwquality.conf.d/*) echo "$C/pwquality/50-wv.conf" ;; *) echo "$C/$1" ;; esac; }

# escribe lo primero que falta (nada si todo esta puesto)
falta() {
  local f
  for f in "${CONFS[@]}"; do cmp -s "$(source_of "$f")" "$SEC/$f" || { echo "archivo $SEC/$f"; return; }; done
  for f in "${PROFILES[@]}"; do cmp -s "$C/pam/$f" "$PROF/$f" || { echo "perfil $PROF/$f"; return; }; done
  grep -q pam_faillock "$PAMD/common-auth" 2>/dev/null || { echo "pam_faillock en common-auth"; return; }
  grep -q pam_pwhistory "$PAMD/common-password" || { echo "pam_pwhistory en common-password"; return; }
  grep -q pam_pwquality "$PAMD/common-password" || { echo "pam_pwquality en common-password"; return; }
  # solo los archivos en uso: pam-auth-update deja copias "*.pam-old" con el texto anterior
  local used=("$PAMD"/common-{auth,account,password,session,session-noninteractive}) bad
  bad=$(grep -ls '^[^#]*nullok' "${used[@]}" | tr '\n' ' ' || true)
  [ -z "$bad" ] || echo "claves vacias aun admitidas (nullok) en: $bad"
}
aplicado() { [ -z "$(falta)" ]; }

TEST_USER=wvpruebapam
TEST_SERVICE=wv-instalador-prueba
limpiar_prueba() {
  rm -f "${PAMD:?}/$TEST_SERVICE"
  if id "$TEST_USER" >/dev/null 2>&1; then
    userdel "$TEST_USER" || true
    faillock --user "$TEST_USER" --reset >/dev/null 2>&1 || true
    sed -i "/^$TEST_USER:/d" "$SEC"/opasswd* 2>/dev/null || true
  fi
}
# con una cuenta temporal: la clave correcta entra, la incorrecta no y una debil se rechaza
probar_login() {
  local pw i set=no
  limpiar_prueba
  printf '@include common-auth\n@include common-account\n' > "$PAMD/$TEST_SERVICE"
  useradd -M -s /usr/sbin/nologin "$TEST_USER"
  if printf '%s:abc\n' "$TEST_USER" | chpasswd >/dev/null 2>&1; then return 1; fi
  for i in 1 2 3 4 5; do
    pw="Wv#$(openssl rand -base64 18)q7"
    if printf '%s:%s\n' "$TEST_USER" "$pw" | chpasswd >/dev/null 2>&1; then set=yes; break; fi
  done
  [ "$set" = yes ] || return 1
  python3 "$INSTALL_DIR/pamtest.py" "$TEST_SERVICE" "$TEST_USER" <<<"$pw" || return 1
  if python3 "$INSTALL_DIR/pamtest.py" "$TEST_SERVICE" "$TEST_USER" <<<"no-es-$pw"; then return 1; fi
  limpiar_prueba
}

caducidad() {
  paso "Caducidad de claves y permisos por defecto"
  instalar_programa 750 "$C/pw-aging.sh" /usr/local/sbin/wv-pw-aging
  instalar_programa 750 "$C/pw-policy.py" /usr/local/sbin/wv-pw-policy
  # si ya existe, lo cambio la persona que administra: no se pisa
  [ -e "$ROOT/etc/wv-vpn/passwords.json" ] || install -D -m 640 "$C/passwords/passwords.json" "$ROOT/etc/wv-vpn/passwords.json"
  WV_PW_POLICY=$ROOT/usr/local/sbin/wv-pw-policy WV_PW_JSON=$ROOT/etc/wv-vpn/passwords.json \
    bash "$ROOT/usr/local/sbin/wv-pw-aging" || fallo "no se aplico la caducidad de claves (ver el mensaje anterior)"
  ok "aplicados"
}

paso "Paquetes"
apt_wv install libpam-pwquality cracklib-runtime
ok "instalados"

if aplicado; then
  trap limpiar_prueba EXIT
  probar_login || fallo "las reglas estan puestas pero la prueba de inicio de sesion fallo"
  ok "las reglas de claves ya estaban aplicadas y el inicio de sesion funciona"
  caducidad
  exit 0
fi

copy=$BACKUPS/pam-$(date +%Y%m%d-%H%M%S)
install -d -m 700 "$copy" "$copy/common" "$copy/libpam" "$copy/security"
cp -a "${PAMD:?}"/common-* "$copy/common/"
cp -a "${LIBPAM:?}"/. "$copy/libpam/" 2>/dev/null || true
for f in "${CONFS[@]}"; do
  if [ -e "$SEC/$f" ]; then cp -a "$SEC/$f" "$copy/security/${f##*/}"; fi
done
ok "copia de la configuracion anterior en $copy"

revert=$STATE/revertir-04.sh
{
  printf 'cp -a %q/common-* %q/\n' "${copy:?}/common" "${PAMD:?}"
  printf 'cp -a %q/. %q/\n' "${copy:?}/libpam" "${LIBPAM:?}"
  for f in "${PROFILES[@]}"; do printf 'rm -f %q\n' "${PROF:?}/$f"; done
  printf 'dpkg-divert --local --rename --remove %q\n' "${PROF:?}/unix"
  for f in "${CONFS[@]}"; do
    if [ -e "$copy/security/${f##*/}" ]; then printf 'cp -a %q %q\n' "$copy/security/${f##*/}" "$SEC/$f"
    else printf 'rm -f %q\n' "${SEC:?}/$f"; fi
  done
  printf 'rm -f %q\n' "${PENDING:?}"
  printf 'echo "$(date -Is) etapa 04: reglas de claves anteriores restauradas" >> %q\n' "$LOGFILE"
} > "$revert"

trap 'rc=$?; limpiar_prueba; case $rc in 0|"$CONFIRM_CODE") ;; *) quitar_reversion 04; aviso "volviendo a las reglas anteriores"; bash "$revert" || true ;; esac' EXIT
trap 'exit 1' INT TERM
if es_remoto; then armar_reversion 04 "$revert"; fi

paso "Reglas de claves y bloqueo tras 3 intentos"
for f in "${CONFS[@]}"; do install -D -m 644 "$(source_of "$f")" "$SEC/$f"; done
# el perfil "unix" del paquete admite claves vacias (nullok): se aparta para que una actualizacion no lo reponga
if ! dpkg-divert --list "$PROF/unix" | grep -q .; then
  install -d -m 755 "$(dirname "$DIVERT")"
  dpkg-divert --local --rename --divert "$DIVERT" --add "$PROF/unix"
fi
for f in "${PROFILES[@]}"; do install -m 644 "$C/pam/$f" "$PROF/$f"; done
DEBIAN_FRONTEND=noninteractive pam-auth-update --enable "${PROFILES[@]}" --force
aplicado || fallo "la configuracion de PAM no quedo como se esperaba: falta $(falta)"
ok "aplicadas"

paso "Probar un inicio de sesion"
probar_login || fallo "la prueba de inicio de sesion fallo"
ok "la clave correcta entra, la incorrecta no y una debil se rechaza"

caducidad

if es_remoto; then
  pedir_confirmacion 04 -
  instrucciones_confirmacion "$(cfg address | cut -d/ -f1)"
  exit "$CONFIRM_CODE"
fi
