# Watchtower Vault: crear el primer administrador

## Cuándo usar esta guía

Cuando el instalador avisa que la **etapa 16 queda pendiente** porque la cuenta inicial sigue abierta. Para llegar ahí: confirmar la etapa 12 y, cuando el instalador lo pida, reiniciar el servidor (`sudo reboot`) y ejecutar otra vez `sudo wv-install`. En ese momento el servidor aún no tiene administradores: solo puede entrar por la red la **cuenta inicial** (la creada al instalar Ubuntu).

Al terminar habrá una persona de TI con su cuenta de administrador `adm-USUARIO`, y la cuenta inicial dejará de entrar por la red.

| En esta guía | Reemplazar por |
|---|---|
| `IP_SERVIDOR` | dirección del servidor, por ejemplo `192.168.1.10` |
| `CUENTA_INICIAL` | cuenta creada al instalar Ubuntu |
| `USUARIO` | nombre de la persona de TI: inicial y apellido, en minúsculas y sin tildes (`mperez`) |

Se necesita:

- El PC de quien va a administrar, conectado a la **red local** del servidor. SSH no está disponible a través de la VPN.
- Un teléfono con una aplicación de códigos temporales (autenticador), para la VPN.

## Dónde queda cada cosa

El paquete de instalación se puede copiar a cualquier carpeta del servidor. Se ejecuta una primera vez así, desde la carpeta del paquete:

```bash
sudo bash install/install.sh
```

Lo primero que hace es copiarse a su lugar definitivo. Desde entonces se usa `sudo wv-install` desde cualquier carpeta, y el paquete copiado al principio se puede borrar.

| Carpeta | Qué contiene | ¿Respaldar? |
|---|---|---|
| `/opt/watchtower/programas` | menú y herramientas propias | no, se reinstalan |
| `/opt/watchtower/app` | la app de administración y su entorno de Python | no, se reinstala |
| `/opt/watchtower/instalador` | copia oficial del instalador | no |
| `/etc/wv-vpn` | ajustes de este servidor | **sí** |
| `/var/lib/wv-vpn` | registro de usuarios | **sí** |
| `/var/lib/wv-install`, `/var/backups/wv-install` | etapas hechas y copias de la configuración anterior | recomendable |
| `/var/log` (`wv-*.log`) | historial | según la empresa |
| `/srv/samba` | archivos de las personas, y en `_archivo` los de las áreas eliminadas | **sí** |

En `/usr/local` solo hay accesos directos a los programas: permiten escribir `sudo wv-app` sin indicar la carpeta. Los ajustes de SSH, Samba, VPN y firewall están donde cada servicio los busca.

## Qué cuentas se crean

| Cuenta | Para qué sirve |
|---|---|
| `USUARIO` | Uso diario: VPN y carpetas compartidas. No entra por SSH |
| `adm-USUARIO` | Administrar: SSH con llave, `sudo` y el panel web (Webmin). No tiene VPN ni carpetas propias |

## 1. Crear la llave en el PC del administrador

La llave son dos archivos. El **privado** identifica a la persona y nunca sale de su PC. El **público** (termina en `.pub`) se copia al servidor.

En Linux o macOS, en una terminal del PC:

```bash
ssh-keygen -t ed25519 -C adm-USUARIO -f ~/.ssh/wv_admin
cat ~/.ssh/wv_admin.pub
```

- El primer comando crea la llave. Pedirá una **frase de protección**: escribir una. Sin ella, cualquiera que copie el archivo puede entrar.
- El segundo muestra la llave pública. Copiar la línea completa, que empieza con `ssh-ed25519`.

Si `ssh-keygen` avisa que el archivo ya existe, no sobrescribirlo: elegir otro nombre después de `-f`.

## 2. Abrir la app de administración

```bash
ssh -t CUENTA_INICIAL@IP_SERVIDOR sudo wv-app
```

Pedirá la contraseña de la cuenta inicial para entrar y otra vez para `sudo`. También se puede hacer en la consola del servidor, escribiendo `sudo wv-app`. La terminal debe medir al menos 80 columnas por 24 filas (ver `GUIA-APP.md`).

## 3. Crear la persona de TI

En **Personas**, pulsar **Nueva persona** (o la tecla `n`) y completar:

1. Nombre de usuario (`USUARIO`).
2. Área: `sistemas`. Solo las personas de esta área pueden tener cuenta de administración.
3. Nombre completo y correo institucional.
4. Aceptar.

La app muestra una sola vez las claves de la persona y el código QR. Antes de continuar:

- Anotar las claves y entregarlas solo a su dueño.
- Escanear el código QR con el autenticador del teléfono.

Un nombre de usuario no se puede volver a usar, aunque la persona se elimine.

### Entrega de claves, QR y perfil

TI genera las claves y las entrega. La persona no las cambia.

- **Preferido, en persona:** la persona escanea el QR frente a TI, recibe sus claves y se copia el perfil a su equipo.
- **A distancia, por canales separados:** el perfil por el correo de la empresa, las claves por teléfono y el QR mostrado en una videollamada.
- **No enviar todo junto** en un mismo correo o mensaje: con el perfil, la clave y el QR se obtiene el acceso completo.

El perfil (`.ovpn`) y la imagen del QR quedan en el servidor, en `/root/wv-vpn-out`, accesibles solo para administradores.

**El primer perfil no se baja por Webmin:** Webmin solo escucha dentro de la VPN, así que quien aún no tiene perfil no puede llegar a él. Para sacar el perfil del servidor, en la pantalla de entrega pulsar **Copiar perfil** y pegarlo en un archivo `USUARIO.ovpn` (si la terminal no acepta pegar, **Mostrar en consola** lo imprime para seleccionarlo con el ratón). Más tarde, desde la ficha: **Perfil VPN**. Sin la app, `sudo wv-vpn profile USUARIO --print` imprime el mismo perfil. Sin ninguna herramienta, como root en la consola del servidor: `{ cat /etc/openvpn/client-template.ovpn; echo '<tls-crypt-v2>'; cat /etc/openvpn/client-keys/USUARIO.key; echo '</tls-crypt-v2>'; } > USUARIO.ovpn`.

La clave de la VPN vence al año. Antes de esa fecha TI genera una nueva (**Personas → la persona → Nueva clave VPN**) y la entrega del mismo modo. La fecha aparece en la ficha de cada persona.

Si alguien olvida una clave o sospecha que otra persona la conoce, TI genera una nueva desde la misma ficha.

## 4. Crear la cuenta de administrador

1. En **Personas**, abrir la ficha de `USUARIO`.
2. Pulsar **Crear cuenta de administración**.
3. Pegar la llave pública del paso 1, en una sola línea (empieza con `ssh-ed25519`).
4. Aceptar.

La app muestra una sola vez la clave de `adm-USUARIO`. Anotarla: se usa para `sudo` y para el panel web. La entrada por SSH usa la llave, no esta clave.

## 5. Probar el acceso nuevo

Desde el PC del administrador, en una terminal nueva:

```bash
ssh -i ~/.ssh/wv_admin adm-USUARIO@IP_SERVIDOR
```

Debe entrar pidiendo, como mucho, la frase de la llave. Luego, dentro del servidor:

```bash
sudo wv-install --estado
```

Pide la clave de `adm-USUARIO` y debe mostrar la lista de etapas de instalación.

**Si alguna de las dos pruebas falla, no seguir al paso 6.** La cuenta inicial sigue funcionando y desde ella se puede corregir.

## 6. Cerrar la cuenta inicial

Mientras la cuenta inicial siga entrando por la red, la revisión lo marca como **problema**, la app muestra un aviso y la instalación no puede terminar. Se cierra apenas el paso 5 funcione.

Hay que estar conectado **por SSH como `adm-USUARIO`**. Así queda demostrado que el acceso nuevo funciona.

**Desde la app (`sudo wv-app`):** en **Inicio** o en **Servidor > Instalación**, **Cerrar la cuenta de instalación**; pide escribir `CERRAR`.

**Con el comando:**

```bash
sudo wv-install --cerrar-cuenta-inicial
```

Antes de preguntar avisa que el panel web (Webmin) se recarga y no responde unos segundos.

Responder `si`. Por qué es importante cerrarla y qué hacer si falla: [Cerrar la cuenta de instalación](GUIA-INSTALACION.md#cerrar-la-cuenta-de-instalación-no-se-puede-omitir).

Si `sudo` responde `PAM error: Permission denied`, la clave escrita no es la correcta. Hay que usar la clave de `adm-USUARIO`, no la de `USUARIO`, respetando mayúsculas. Al tercer intento fallido la cuenta se bloquea 15 minutos, así que conviene revisar antes de repetir.

Desde ese momento la cuenta inicial no entra por SSH ni por el panel web. Sigue entrando en la **consola del servidor**, para emergencias: conservar su contraseña en un lugar seguro.

Antes de salir, abrir otra conexión como `adm-USUARIO` y comprobar que entra.

## 7. Terminar la instalación

En la sesión de `adm-USUARIO`:

```bash
sudo wv-install --etapa 16
sudo wv-install --etapa 17
```

Son las dos etapas que faltan:

- **16, integridad:** toma una "foto" de los archivos del sistema ya terminado. Desde entonces, cualquier cambio se informa para que alguien lo revise. Puede tardar varios minutos.
- **17, revisión completa:** el resultado correcto es **0 problemas**. Las líneas `note:` son avisos y no cuentan.

Si aparece algún `PROBLEM`, la instalación no está terminada. Cada línea indica qué falta. Después de corregirlo, ejecutar de nuevo la etapa que falló (`sudo wv-install --etapa 16` o `--etapa 17`).

## 8. Comprobación final

1. Reiniciar el servidor: `sudo reboot`.
2. Esperar unos minutos, entrar como `adm-USUARIO` y abrir `sudo wv-app`.
3. En **Inicio** no debe haber avisos. También se puede ejecutar `sudo wv-vpn check`.
4. Comprobar que se puede entrar a la consola del servidor con la cuenta inicial.

El correo de avisos queda desactivado. Se configura y se prueba en `sudo wv-app` > **Servidor** > **Correo de avisos**.

Después de un cambio hecho a propósito (por ejemplo, crear una persona o actualizar paquetes), la revisión informará diferencias de integridad. Se revisan y aceptan en **Vigilancia** > **Revisar y aprobar** (ver `GUIA-AIDE.md`).

## Qué puede hacer `adm-USUARIO` y qué hacer si necesita más permisos

`adm-USUARIO` sirve para mantener y revisar el servidor, no para administrarlo sin límites. Con `sudo` puede:

- Usar las herramientas del proyecto: `wv-app`, `wv-vpn`, `wv-aide`, `wv-access`, `wv-setip`, `wv-internet`, `wv-cert-policy`, `wv-restaurar` y `wv-install` (solo `--estado`, `--confirmar`, `--cerrar-cuenta-inicial` y `--etapa 16` o `--etapa 17`).
- Reiniciar o apagar el servidor (`sudo reboot`, `sudo poweroff`) y reiniciar los servicios del proyecto (`smbd`, `openvpn-server@server`, `webmin`, `wv-access.timer`, `chrony`).
- Actualizar paquetes: `sudo apt-get update` y después `sudo apt-get -y -o Dpkg::Options::=--force-confold upgrade`. Instalar o quitar paquetes no está permitido. Si después de actualizar quedan paquetes «retenidos» (casi siempre los del kernel: `linux-generic`, `linux-image-generic`), se actualizan por la consola del servidor, frente al equipo, con `sudo apt-get dist-upgrade` y luego `sudo reboot`: un kernel nuevo exige reiniciar y, si el arranque falla, solo se recupera desde la consola. Después se revisan y aceptan los cambios en **Vigilancia** (`GUIA-AIDE.md`).
- Revisar el estado y los registros: `systemctl status`, `journalctl`, `ausearch`, `aureport`, `auditctl -l`, `sshd -t`, `ufw status verbose`, `ss`, `testparm -s`, `smbstatus`, `pdbedit -L`, `chronyc`, `timedatectl status`, `findmnt`, `aa-status`, `visudo -c`.

Todo lo demás (abrir un intérprete de comandos, editar archivos del sistema, instalar paquetes, ejecutar `lynis`) se hace desde la **consola del servidor** con la cuenta inicial, que es la única vía de emergencia. Si alguien necesita un permiso que no está en la lista, se pide a quien tenga acceso a esa consola; no se agrega a la lista sin revisarlo.

La clave de la cuenta inicial se guarda en un sobre cerrado, en un lugar físico seguro de la oficina, y no en el mismo computador desde el que se administra.

## Quién puede entrar por SSH

El servidor controla el acceso por **grupos** (`AllowGroups`). Después del paso 6 solo entran los miembros de `wv-admin`, es decir, las cuentas `adm-`, y únicamente con llave. El usuario `root` no puede entrar. Para dar o quitar acceso basta con crear o eliminar la cuenta de administrador en el menú, sin editar la configuración de SSH.

## Qué sigue

Crear las áreas de la empresa, dar de alta al resto de las personas y, si hace falta, cambiar la dirección del servidor: ver `GUIA-AREAS-Y-CARPETAS.md`.

Si alguien va a trabajar desde su casa, encender el acceso a la VPN desde internet (viene apagado): ver `GUIA-ACCESO-INTERNET.md`.

El certificado del servidor VPN vence (unos 825 días después de la instalación) y hay que renovarlo antes, sin cortar a nadie: ver `GUIA-RENOVAR-CERTIFICADO-VPN.md`. `wv-vpn check` avisa con 90 días de anticipación.
