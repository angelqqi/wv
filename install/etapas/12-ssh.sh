#!/usr/bin/env bash
# SSH y administradores: grupos, sudo, su restringido y SSH con llave. La cuenta inicial sigue entrando
# datos: initial_account
source "$(dirname "${BASH_SOURCE[0]}")/../lib.sh"

C=$REPO_DIR/configs
SSHD=$ROOT/etc/ssh/sshd_config.d/10-hardening.conf
BANNER=$ROOT/etc/ssh/banner-aviso
SUDOERS=$ROOT/etc/sudoers.d/wv-admin
PAM_SU=$ROOT/etc/pam.d/su
SU_RULE='auth required pam_wheel.so use_uid group=sugroup'
SU_RX='^[[:space:]]*auth[[:space:]]+required[[:space:]]+pam_wheel\.so[[:space:]]+use_uid[[:space:]]+group=sugroup[[:space:]]*$'

account=$(cfg initial_account)
[ "$(id -gn "$account")" = "$account" ] ||
  fallo "el grupo principal de $account no se llama igual que la cuenta: no se puede limitar SSH con seguridad"

tmp=$(mktemp -d)
trap 'rm -rf "${tmp:?}"' EXIT
# con la cuenta inicial ya cerrada se mantiene la configuracion final: repetir la etapa no la reabre
closed=no
if grep -qE '^AllowGroups wv-admin$' "$SSHD" 2>/dev/null; then closed=yes; fi
if [ "$closed" = yes ]; then
  cp "$C/10-hardening.conf" "$tmp/sshd.conf"
else
  # transicion: la cuenta inicial sigue entrando, y solo ella puede hacerlo con clave
  sed -E "s/^AllowGroups .*/AllowGroups wv-admin $account/" "$C/10-hardening.conf" > "$tmp/sshd.conf"
  printf '\n# Transicion: se quita con "install.sh --cerrar-cuenta-inicial"\nMatch User %s\n    PasswordAuthentication yes\n' \
    "$account" >> "$tmp/sshd.conf"
fi

aplicado() {
  getent group wv-admin >/dev/null && getent group sugroup >/dev/null &&
    cmp -s "$C/sudoers-wv-admin" "$SUDOERS" && cmp -s "$C/banner-aviso" "$BANNER" &&
    cmp -s "$tmp/sshd.conf" "$SSHD" && grep -qE "$SU_RX" "$PAM_SU"
}
# lo que de verdad aplicara sshd, para una cuenta cualquiera
efectivo() { sshd -T -C "user=$1,host=localhost,addr=127.0.0.1"; }
comprobar_ssh() {
  local general
  general=$(efectivo wvnadie) || return 1
  grep -qx 'passwordauthentication no' <<<"$general" || { aviso "SSH aun admite claves de cualquier cuenta"; return 1; }
  grep -qx 'permitrootlogin no' <<<"$general" || { aviso "SSH aun admite a root"; return 1; }
  grep -qx 'allowgroups wv-admin' <<<"$general" || { aviso "SSH no limita el acceso a wv-admin"; return 1; }
  if [ "$closed" = no ]; then
    grep -qx "allowgroups $account" <<<"$general" || { aviso "la cuenta inicial quedaria sin SSH"; return 1; }
    efectivo "$account" | grep -qx 'passwordauthentication yes' ||
      { aviso "la cuenta inicial no podria entrar con su clave"; return 1; }
  fi
}
recargar_ssh() { # sin servicio activo (arranque por socket) cada conexion nueva ya lee los archivos
  if systemctl is-active --quiet ssh; then systemctl reload ssh; fi
}

siguientes_pasos() {
  [ "$closed" = no ] || return 0
  local ip
  ip=$(cfg address | cut -d/ -f1)
  printf '\n   FALTA, y lo hace usted:\n'
  printf '   1. En el PC de quien administrara, crear su llave:  ssh-keygen -t ed25519\n'
  printf '   2. En el servidor:  sudo wv-app\n'
  printf '      Usuarios > Nuevo usuario (area sistemas, con VPN); abrir su ficha y\n'
  printf '      "Crear cuenta de administracion", pegando la llave publica (archivo .pub).\n'
  printf '   3. Desde ese PC, en la red local:  ssh adm-USUARIO@%s\n' "$ip"
  printf '   4. En esa sesion, cierre la cuenta inicial:  sudo wv-app  (Servidor > Instalacion)\n'
  printf '      o bien:  sudo wv-install --cerrar-cuenta-inicial\n'
  printf '      La revision final (etapas 16 y 17) espera este cierre.\n'
  printf '   Hasta entonces %s sigue entrando por SSH y la revision lo marca como problema.\n' "$account"
}

if aplicado; then
  sshd -t && comprobar_ssh || fallo "los archivos estan puestos pero SSH no queda como se esperaba"
  ok "SSH y administradores ya estaban configurados"
  siguientes_pasos
  exit 0
fi

copy=$BACKUPS/ssh-$(date +%Y%m%d-%H%M%S)
install -d -m 700 "$copy"
revert=$STATE/revertir-12.sh
: > "$revert"
for f in "$SSHD" "$BANNER" "$SUDOERS" "$PAM_SU"; do
  if [ -e "$f" ]; then
    cp -a "$f" "$copy/"
    printf 'cp -a %q %q\n' "$copy/${f##*/}" "$f" >> "$revert"
  else
    printf 'rm -f %q\n' "$f" >> "$revert"
  fi
done
{
  printf 'if systemctl is-active --quiet ssh; then systemctl reload ssh; fi\n'
  printf 'rm -f %q\n' "${PENDING:?}"
  printf 'echo "$(date -Is) etapa 12: configuracion anterior de SSH y sudo restaurada" >> %q\n' "$LOGFILE"
} >> "$revert"
ok "copia de la configuracion anterior en $copy"

trap 'rc=$?; rm -rf "${tmp:?}"; case $rc in 0|"$CONFIRM_CODE") ;; *) quitar_reversion 12; aviso "volviendo a la configuracion anterior"; bash "$revert" || true ;; esac' EXIT
trap 'exit 1' INT TERM
if es_remoto; then armar_reversion 12 "$revert"; fi

paso "Grupos de administracion"
getent group wv-admin >/dev/null || groupadd wv-admin
getent group sugroup >/dev/null || groupadd sugroup
[ -z "$(getent group sugroup | cut -d: -f4)" ] || fallo "el grupo sugroup debe estar vacio"
ok "wv-admin y sugroup"

paso "Permisos de sudo de los administradores"
visudo -cf "$C/sudoers-wv-admin" >/dev/null || fallo "la regla de sudo tiene errores: no se instala"
install -D -m 440 "$C/sudoers-wv-admin" "$SUDOERS"
visudo -c >/dev/null || fallo "con la regla nueva sudo queda con errores"
ok "instalados"

paso "Restringir su"
if ! grep -qE "$SU_RX" "$PAM_SU"; then
  sed -i "/^auth[[:space:]]*sufficient[[:space:]]*pam_rootok\.so/a $SU_RULE" "$PAM_SU"
fi
grep -qE "$SU_RX" "$PAM_SU" || fallo "$PAM_SU no tiene el formato esperado: no se pudo restringir su"
ok "nadie puede usar su; se usa sudo"

paso "SSH"
install -D -m 644 "$C/banner-aviso" "$BANNER"
install -D -m 600 "$tmp/sshd.conf" "$SSHD"
install -d -m 755 "$ROOT/run/sshd"
sshd -t || fallo "la configuracion de SSH tiene errores"
comprobar_ssh || fallo "SSH no queda como se esperaba"
recargar_ssh
ok "solo con llave; root sin acceso"

siguientes_pasos

if es_remoto; then
  pedir_confirmacion 12 -
  instrucciones_confirmacion "$(cfg address | cut -d/ -f1)"
  exit "$CONFIRM_CODE"
fi
