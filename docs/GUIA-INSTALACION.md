# Watchtower Vault: instalación y configuración del servidor

Esta guía lleva un Ubuntu Server 26.04 recién instalado hasta un servidor terminado: instalado, con su primer administrador y con la cuenta de instalación cerrada. Se sigue **en orden**, de arriba abajo. Se hace desde otro PC de la red, por SSH, y dura entre 30 y 45 minutos.

El uso diario del servidor está en [la guía de la app](GUIA-APP.md).

1. [Antes de empezar](#antes-de-empezar)
2. [Orden de las etapas y por qué](#orden-de-las-etapas-y-por-qué)
3. [Paso 1: disco para los archivos compartidos](#paso-1-disco-para-los-archivos-compartidos-recomendado)
4. [Paso 2: descargar y ejecutar el instalador](#paso-2-descargar-y-ejecutar-el-instalador)
5. [Paso 3: responder las preguntas](#paso-3-responder-las-preguntas)
6. [Paso 4: avanzar por las etapas](#paso-4-avanzar-por-las-etapas)
7. [Paso 5: crear el primer administrador](#paso-5-crear-el-primer-administrador)
8. [Paso 6: cerrar la cuenta de instalación](#cerrar-la-cuenta-de-instalación-no-se-puede-omitir)
9. [Paso 7: terminar y comprobar](#paso-7-terminar-y-comprobar)
10. [Referencia](#referencia) y [si algo falla](#si-algo-falla)
11. [Comandos de las herramientas](#comandos-de-las-herramientas): todo lo que hace la app también se hace desde la terminal

## Antes de empezar

| Se necesita | Detalle |
|---|---|
| Servidor | Ubuntu Server 26.04.1 recién instalado, con **OpenSSH** marcado durante la instalación |
| Cuenta inicial | La creada al instalar Ubuntu, con su contraseña |
| Internet | El servidor descarga programas |
| IP fija | Una dirección libre de la red local, fuera del rango que reparte el router |
| IP del PC | La del PC desde el que se administra; nunca quedará bloqueada |
| PC de administración | Conectado a la **red local** del servidor (SSH no está disponible por la VPN) |
| Teléfono | Con una aplicación de códigos temporales (autenticador), para la VPN |

| En esta guía | Reemplazar por |
|---|---|
| `IP_ACTUAL` | dirección que tiene el servidor al empezar (en el servidor: `ip -4 -br addr`) |
| `IP_SERVIDOR` | la IP fija elegida, por ejemplo `192.168.1.10` |
| `CUENTA_INICIAL` | cuenta creada al instalar Ubuntu |
| `USUARIO` | nombre del primer usuario administrador: inicial y apellido, en minúsculas y sin tildes (`mperez`) |

### PC de administración

Puede ser Linux, macOS o Windows 10/11. En el PC solo se ejecutan `ssh` y `ssh-keygen`; todo lo demás se hace dentro del servidor.

| Programa en el PC | Para qué | Cómo comprobarlo |
|---|---|---|
| Cliente **OpenSSH** (`ssh`, `ssh-keygen`) | Entrar al servidor y crear la llave del administrador | `ssh -V`. Viene incluido en Windows 10 y 11 recientes, en macOS y en Linux |
| Cliente **OpenVPN 2.6 o superior** | Conectarse a la VPN con el perfil `.ovpn` de cada usuario | `openvpn --version`. En Windows, **OpenVPN Community** (el programa «OpenVPN GUI»): `https://openvpn.net/community-downloads/` |

El perfil de la VPN fija la huella del certificado del servidor (`peer-fingerprint`), que los clientes OpenVPN anteriores a 2.6 no entienden. La versión 2.6 o superior vale para **cada equipo o celular** que use la VPN, no solo para el del administrador.

En Windows, use **PowerShell** (o Windows Terminal); `cmd` no sirve para los comandos de esta guía.

## Orden de las etapas y por qué

El instalador trabaja por etapas numeradas. Cada una deja el servidor listo para la siguiente.

| N.º | Nombre | Se detiene por | Motivo del orden |
|---|---|---|---|
| 00 | Revisión previa | — | No cambiar nada si el equipo no sirve |
| 01 | Base | reinicio | Actualizar antes de configurar |
| 02 | Red | confirmar | IP fija antes del firewall, que fija la red local |
| 03 | Firewall | confirmar | Las reglas de salida deben existir antes de descargar más paquetes |
| 04 | Contraseñas (PAM) | confirmar | Antes de crear cuentas, para que nazcan bajo la política |
| 05 | Servicios y núcleo | reinicio | Quita lo que sobra antes de instalar lo propio |
| 06 | Samba | — | Carpetas de los roles fijos |
| 07 | OpenVPN | — | Samba y Webmin arrancan después de la VPN |
| 08 | Herramientas y app | — | `wv-vpn` y la app necesitan Samba y OpenVPN |
| 09 | AppArmor | — | Después de que Samba y las carpetas existan |
| 10 | Webmin | — | Escucha en la dirección de la VPN |
| 11 | Fail2ban | — | Después de los servicios que vigila |
| 12 | SSH y administradores | confirmar | Último cambio de acceso; deja la cuenta inicial como respaldo |
| 13 | Registros | — | Rotación y auditoría de Samba |
| 14 | Accesos y avisos | — | Usa los registros anteriores |
| 15 | Auditoría | reinicio | Instala auditd y AIDE, todavía sin la base |
| 16 | Integridad (AIDE) | **espera el cierre de la cuenta inicial** | La base de AIDE es la foto del sistema terminado |
| 17 | Revisión final | — | `wv-vpn check`, sin cambios |

Las reglas de auditoría vigilan la configuración de AIDE, así que AIDE se instala antes de generarlas. Su base se crea al final porque crear administradores y cerrar la cuenta inicial cambia el sistema.

## Paso 1: disco para los archivos compartidos (recomendado)

Las carpetas compartidas están en **`/srv/samba`**. Conviene que sea un **disco aparte**: si los archivos lo llenan, el servidor sigue funcionando. Si no hay un segundo disco, pase al paso 2; el instalador avisa y usa el disco del sistema.

Se configura **antes de ejecutar el instalador**, entrando al servidor con `ssh CUENTA_INICIAL@IP_ACTUAL`. En los comandos, `sdb` es un ejemplo: use el nombre de **su** segundo disco.

> **Se borra todo lo que haya en ese disco.** Compruebe el nombre con `lsblk` (el disco correcto no tiene particiones montadas y su tamaño coincide). Este procedimiento aún no se ha probado con un segundo disco real.

```bash
lsblk                                                          # identificar el disco vacío
sudo parted /dev/sdb --script mklabel gpt mkpart samba ext4 0% 100%
sudo mkfs.ext4 -L samba /dev/sdb1                              # dar formato
sudo mkdir -p /srv/samba
UUID=$(sudo blkid -s UUID -o value /dev/sdb1)
echo "UUID=$UUID /srv/samba ext4 defaults,nodev,nosuid,noexec,nofail 0 2" | sudo tee -a /etc/fstab
sudo systemctl daemon-reload
sudo mount -a                                                  # montar sin reiniciar
findmnt /srv/samba                                             # debe mostrar el disco
```

| Opción de `/etc/fstab` | Para qué |
|---|---|
| `nodev`, `nosuid`, `noexec` | Desde las carpetas compartidas no se ejecutan programas ni se crean dispositivos |
| `nofail` | El servidor arranca aunque el disco falte; Samba **no** arranca sin él, para no escribir en el disco del sistema |

`sudo wv-vpn check` avisa si el disco falta, si le faltan esas opciones o si queda menos del 10 % libre. No monte un disco sobre un `/srv/samba` que ya tenga archivos: quedarían ocultos. Un disco aparte no reemplaza un respaldo.

## Paso 2: descargar y ejecutar el instalador

Desde el PC, entre al servidor:

```bash
ssh CUENTA_INICIAL@IP_ACTUAL
```

Ya dentro del servidor:

```bash
git clone https://github.com/angelqqi/wv.git
cd wv
chmod +x install/install.sh
sudo bash install/install.sh
```

Si responde que `git` no existe: `sudo apt-get update && sudo apt-get install -y git`.

Lo primero que hace el instalador es copiarse a `/opt/watchtower/instalador`. Desde entonces se usa `sudo wv-install` desde cualquier carpeta, y la carpeta `wv` descargada se puede borrar.

## Paso 3: responder las preguntas

Las preguntas salen una por una. **Enter** acepta el valor que aparece; si un dato no es válido, el cuadro explica por qué y vuelve a preguntar. **Cancelar** (o Esc) sale sin guardar nada. Los valores de las imágenes son de ejemplo.

| Pregunta | Qué responder |
|---|---|
| Interfaz de red | Enter |
| Dirección IP fija, con máscara | `IP_SERVIDOR/24` |
| Puerta de enlace | Enter, si muestra la IP del router |
| Servidores DNS | Enter |
| Zona horaria | Enter para Chile continental (`America/Santiago`) |
| Cuenta creada al instalar Ubuntu | Enter |
| IP del PC de administración | la IP de su PC |

**Otra zona horaria.** Escriba su nombre completo en lugar de `America/Santiago`, por ejemplo `America/Punta_Arenas` (Magallanes) o `Pacific/Easter` (Isla de Pascua). Acepta cualquier zona válida, pero la pregunta no autocompleta ni muestra la lista: para verla, en otra terminal del servidor, `timedatectl list-timezones` (con `| grep Chile` para filtrar). Si el nombre no existe, el cuadro lo avisa y vuelve a preguntar.

![Pregunta: interfaz de red](img/instalacion/pregunta-interfaz.png)

![Pregunta: dirección IP fija](img/instalacion/pregunta-ip.png)

![Pregunta: puerta de enlace](img/instalacion/pregunta-puerta.png)

![Pregunta: servidores DNS](img/instalacion/pregunta-dns.png)

![Pregunta: zona horaria](img/instalacion/pregunta-zona.png)

![Pregunta: cuenta inicial](img/instalacion/pregunta-cuenta.png)

![Pregunta: IP del PC de administración](img/instalacion/pregunta-pc.png)

Al final muestra un resumen. Revíselo y elija **Guardar** (o **Corregir**):

![Resumen de los datos](img/instalacion/resumen.png)

Después lista las etapas que va a ejecutar y pide permiso para empezar:

![Confirmación para empezar las etapas](img/instalacion/continuar.png)

Si el terminal no admite cuadros, las mismas preguntas salen como texto. Para forzar el texto: `sudo WV_TEXTO=1 bash install/install.sh`.

## Paso 4: avanzar por las etapas

El instalador avanza solo y se detiene para dos cosas:

- **Reiniciar:** ejecutar `sudo reboot`, esperar un minuto, volver a entrar y ejecutar `sudo wv-install`.
- **Confirmar:** abrir una **terminal nueva**, entrar al servidor y ejecutar `sudo wv-install --confirmar`. Hay **5 minutos**; si no se confirma, el cambio se deshace solo. Así se comprueba que el cambio no dejó a nadie fuera.

Cada vez que continúa, muestra las etapas que faltan y vuelve a preguntar si seguir.

| Orden | Etapas | Qué hacer al detenerse |
|---|---|---|
| A | 00 y 01 | Reiniciar |
| B | 02 (cambia la IP) | Terminal nueva a la IP nueva y confirmar |
| C | 03 (firewall) | Terminal nueva y confirmar |
| D | 04 (contraseñas) | Terminal nueva y confirmar |
| E | 05 | Reiniciar |
| F | 06 a 12 | Terminal nueva y confirmar la 12 |
| G | 13 a 15 | Reiniciar |
| H | 16 | Queda en espera: pasos 5 y 6 |

### A. Revisión y actualizaciones (00 y 01)

Tarda varios minutos. Termina así:

```text
Reinicie el servidor (sudo reboot) y vuelva a ejecutar el instalador. Continuara donde quedo.
```

```bash
sudo reboot
# esperar un minuto y, desde el PC:
ssh CUENTA_INICIAL@IP_ACTUAL
sudo wv-install
```

### B. Dirección fija (02)

Antes de cambiar la IP muestra:

```text
   IMPORTANTE: tiene 300 segundos para confirmar este cambio.
   Abra una conexion NUEVA y ejecute:
       ssh CUENTA_INICIAL@IP_SERVIDOR
       sudo wv-install --confirmar
   Si no confirma, el cambio se deshace solo.
   La conexion actual puede cortarse ahora.
```

La terminal queda **congelada**: es normal, ciérrela. Abra otra:

```bash
ssh CUENTA_INICIAL@IP_SERVIDOR
sudo wv-install --confirmar
```

La primera vez que entra a la dirección nueva, SSH pregunta si confía en el equipo (`Are you sure you want to continue connecting`): responda `yes`.

### C y D. Firewall y contraseñas (03 y 04)

Cada una pide confirmación con el mismo mensaje. En una terminal nueva:

```bash
ssh CUENTA_INICIAL@IP_SERVIDOR
sudo wv-install --confirmar
```

Al confirmar responde, por ejemplo, `OK: etapa 03 confirmada` y sigue con las siguientes. Haga las órdenes que continúen en esa terminal nueva.

### E. Servicios y núcleo (05)

Quita lo que sobra y pide reiniciar:

```text
   AVISO: hay que reiniciar para completar estos cambios
Reinicie el servidor (sudo reboot) y vuelva a ejecutar el instalador. Continuara donde quedo.
```

```bash
sudo reboot
# esperar, entrar a IP_SERVIDOR y continuar:
sudo wv-install
```

### F. Carpetas, VPN, panel web y SSH (06 a 12)

Es el tramo más largo. La etapa 12 pide confirmar desde una terminal nueva, igual que antes. Desde ese momento los administradores pueden entrar solo con llave, y la cuenta inicial sigue entrando con contraseña hasta que usted la cierre (paso 6).

### G. Registros y auditoría (13 a 15)

La etapa 15 pide reiniciar:

```text
   AVISO: hay que reiniciar para que se audite desde el arranque
```

```bash
sudo reboot
# esperar, entrar y continuar:
sudo wv-install
```

### H. La etapa 16 queda en espera

```text
   Todavia no se crea la base de integridad: la cuenta inicial sigue abierta.
```

Es lo esperado. Siga con los pasos 5 y 6.

## Paso 5: crear el primer administrador

En este momento solo entra por la red la **cuenta inicial**. Se van a crear el primer usuario administrador, del área de TI (`sistemas`), y su cuenta de administración.

| Cuenta | Para qué sirve |
|---|---|
| `USUARIO` | Uso diario: VPN y carpetas compartidas. No entra por SSH |
| `adm-USUARIO` | Administrar: SSH con llave, `sudo` y el panel web (Webmin). No tiene VPN ni carpetas propias |

### 5.1 Crear la llave en el PC del administrador

La llave son dos archivos. El **privado** identifica al usuario y nunca sale de su PC. El **público** (termina en `.pub`) se copia al servidor. En una terminal del PC:

**Linux o macOS:**

```bash
mkdir -p ~/.ssh
ssh-keygen -t ed25519 -C adm-USUARIO -f ~/.ssh/wv_admin
cat ~/.ssh/wv_admin.pub
```

**Windows** (en PowerShell):

```powershell
New-Item -ItemType Directory -Force "$HOME\.ssh"
ssh-keygen -t ed25519 -C adm-USUARIO -f "$HOME\.ssh\wv_admin"
Get-Content "$HOME\.ssh\wv_admin.pub"
```

En Windows escriba la ruta con `$HOME`: PowerShell no convierte `~` en la carpeta personal cuando se lo pasa a `ssh-keygen`, y la llave no se crea.

`ssh-keygen` pide una **frase de protección**: escriba una, o cualquiera que copie el archivo podrá entrar. Copie la línea completa que muestra el último comando; empieza con `ssh-ed25519`. Si avisa que el archivo ya existe, no lo sobrescriba: use otro nombre después de `-f`.

### 5.2 Abrir la app

Desde el PC:

```bash
ssh -t CUENTA_INICIAL@IP_SERVIDOR sudo wv-app
```

Pide la contraseña de la cuenta inicial para entrar y otra vez para `sudo`. Se usa con las flechas y Enter; `Esc` vuelve un paso.

![Inicio de la app](img/app/inicio.png)

### 5.3 Crear el primer usuario administrador

1. Elija **Nuevo usuario**.
2. Escriba el usuario (`USUARIO`), el nombre completo y el correo (opcional).
3. Como área elija **`sistemas`**: solo estos usuarios pueden tener cuenta de administración.
4. Revise el resumen y elija **Crear**.

![Elegir el área del usuario nuevo](img/app/usuario-nuevo-area.png)

La app muestra **una sola vez** las claves y el código QR:

![Entrega de claves](img/app/entrega-claves.png)

Anote las claves, entregue solo a su dueño y escanee el QR (**Ver código QR**) con el autenticador. Para guardar el perfil de VPN use **Copiar perfil VPN** y péguelo en un archivo `USUARIO.ovpn`. Los detalles de la entrega están en [la guía de la app](GUIA-APP.md#entrega-de-claves-qr-y-perfil). Un nombre de usuario no se puede volver a usar, aunque se elimine.

### 5.4 Crear la cuenta de administración

Al aceptar la entrega queda abierta la ficha del usuario. Elija **Crear cuenta de administración**.

![Ficha de un usuario de sistemas](img/app/ficha-sistemas.png)

Pegue la llave pública del paso 5.1, en una sola línea:

![Pegar la llave pública](img/app/admin-llave.png)

Elija **Crear la cuenta**. Muestra una sola vez la clave de `adm-USUARIO`:

![Clave de administración](img/app/admin-clave.png)

Anótela: se usa para `sudo` y para el panel web. La entrada por SSH usa la llave, no esta clave.

### 5.5 Probar el acceso nuevo

En una terminal **nueva** del PC, sin cerrar la anterior:

```bash
ssh -i ~/.ssh/wv_admin adm-USUARIO@IP_SERVIDOR
```

Debe entrar pidiendo, como mucho, la frase de la llave. Dentro del servidor:

```bash
sudo wv-install --estado
```

Pide la clave de `adm-USUARIO` y muestra las etapas. El panel web se abre en `https://10.8.0.1:10000` con la VPN conectada.

**Si alguna prueba falla, no siga al paso 6.** La cuenta inicial sigue funcionando y desde ella se puede corregir.

## Cerrar la cuenta de instalación (no se puede omitir)

Este es el **paso 6**. Mientras la cuenta inicial siga abierta, el servidor no está terminado:

- entra por SSH con **contraseña**, no con llave, y quien la adivine o la vea escrita puede entrar a distancia;
- entra al **panel web**, fuera del grupo de las cuentas de administración;
- sus acciones no quedan asociadas a un usuario concreto.

Por eso la etapa 16 y la revisión final no avanzan mientras esté abierta.

**Cómo se cierra.** Conectado **por SSH como `adm-USUARIO`** (así queda demostrado que el acceso nuevo funciona), abra `sudo wv-app` y elija **Cerrar la cuenta de instalación**, desde **Inicio** o desde **Servidor > Instalación**:

![Estado de la instalación](img/app/instalacion.png)

Escriba `CERRAR` para aceptar:

![Confirmación del cierre](img/app/cerrar-cuenta.png)

Con comandos: `sudo wv-install --cerrar-cuenta-inicial`.

Antes de salir, abra **otra** conexión como `adm-USUARIO` y compruebe que entra. La cuenta inicial sigue entrando en la **consola del servidor** (pantalla y teclado, o la consola de la máquina virtual): es el camino de emergencia. Guarde su contraseña en un sobre cerrado, en un lugar seguro, y no en el PC desde el que se administra.

**Si falla el cierre,** el instalador restaura la configuración anterior y la cuenta sigue abierta. El mensaje dice qué pasó:

| Mensaje | Qué pasó | Qué hacer |
|---|---|---|
| `antes hay que completar la etapa 12` | La etapa de SSH no se hizo | `sudo wv-install` hasta terminarla y confirmarla |
| `ejecutelo desde una cuenta de administrador (adm-...)` | Se intentó desde la cuenta inicial | Entrar como `adm-USUARIO` y repetir |
| `ejecutelo conectado por SSH como adm-...` | Se intentó desde la consola | Conectarse por SSH como `adm-USUARIO` |
| `adm-... no tiene usuario en Webmin` | La cuenta no tiene acceso al panel | `sudo wv-vpn check`, corregir y repetir |
| `la configuracion de SSH tiene errores` o `SSH no queda limitado a los administradores` | La configuración nueva no pasó la validación | No cambió nada. Ver `/var/log/wv-install.log` y repetir |
| `Webmin no volvio a arrancar` | El panel no reinició | Se restauró sola; revisar con `sudo systemctl status webmin` |
| `hay un cambio esperando confirmacion` | Una etapa anterior espera confirmación | `sudo wv-install --confirmar` desde una conexión nueva |
| `hay otra herramienta wv en ejecucion` | Otra orden está haciendo cambios | Esperar un minuto y repetir |

Si `sudo` responde `PAM error: Permission denied`, la clave no es la de `adm-USUARIO`. Al tercer intento fallido la cuenta se bloquea 15 minutos.

**Si después de cerrar no se puede entrar como administrador,** entre a la consola del servidor con la cuenta inicial y restaure la copia hecha antes del cierre:

```bash
copia=$(ls -d /var/backups/wv-install/cierre-* | tail -1)
sudo cp -a "$copia/10-hardening.conf" /etc/ssh/sshd_config.d/
sudo cp -a "$copia/miniserv.users" /etc/webmin/
sudo sshd -t && sudo systemctl reload ssh
sudo systemctl reload-or-restart webmin
```

La cuenta inicial vuelve a entrar por SSH. Corrija la causa con `sudo wv-vpn check` y repita el cierre.

## Paso 7: terminar y comprobar

En la sesión de `adm-USUARIO`, ejecute las dos etapas que faltan:

```bash
sudo wv-install --etapa 16
sudo wv-install --etapa 17
```

- **16, integridad:** toma una «foto» de los archivos del sistema terminado. Desde entonces cualquier cambio se informa. Puede tardar varios minutos.
- **17, revisión completa:** el resultado correcto es **0 problemas**. Las líneas `note:` son avisos y no cuentan.

Si aparece algún `PROBLEM`, la línea dice qué falta; corríjalo y repita la etapa.

Comprobación final:

1. `sudo reboot`, esperar unos minutos, entrar como `adm-USUARIO` y abrir `sudo wv-app`.
2. En **Inicio** no debe haber avisos (o ejecutar `sudo wv-vpn check`).
3. Comprobar que la cuenta inicial entra en la consola del servidor.

**La instalación está terminada.** Siga con [la guía de la app](GUIA-APP.md) para crear áreas, dar de alta usuarios y configurar el correo de avisos. Para teletrabajo desde internet, ver [acceso desde internet](GUIA-ACCESO-INTERNET.md) (viene apagado).

## Referencia

### Dónde queda cada cosa

| Carpeta | Qué contiene | ¿Respaldar? |
|---|---|---|
| `/opt/watchtower` | programas, app y copia del instalador | no, se reinstala |
| `/etc/wv-vpn` | ajustes de este servidor | **sí** |
| `/var/lib/wv-vpn` | registro de usuarios | **sí** |
| `/var/lib/wv-install`, `/var/backups/wv-install` | etapas hechas y copias de la configuración anterior | recomendable |
| `/var/log` (`wv-*.log`) | historial | según la empresa |
| `/srv/samba` | archivos de los usuarios; en `_archivo`, los de áreas eliminadas | **sí** |

### Qué puede hacer `adm-USUARIO` con `sudo`

Sirve para mantener y revisar el servidor, no para administrarlo sin límites:

- Las herramientas del proyecto: `wv-app`, `wv-vpn`, `wv-aide`, `wv-access`, `wv-setip`, `wv-internet`, `wv-cert-policy`, `wv-restaurar` y `wv-install` (solo `--estado`, `--confirmar`, `--cerrar-cuenta-inicial`, `--etapa 16` y `--etapa 17`).
- Reiniciar o apagar el servidor, y reiniciar `smbd`, `openvpn-server@server`, `webmin`, `wv-access.timer` y `chrony`.
- Actualizar paquetes: `sudo apt-get update` y `sudo apt-get -y -o Dpkg::Options::=--force-confold upgrade`. No permite instalar ni quitar. Si quedan paquetes retenidos (casi siempre el kernel), se actualizan desde la consola con `sudo apt-get dist-upgrade` y `sudo reboot`.
- Revisar estado y registros: `systemctl status`, `journalctl`, `ausearch`, `aureport`, `auditctl -l`, `sshd -t`, `ufw status verbose`, `ss`, `testparm -s`, `smbstatus`, `pdbedit -L`, `chronyc`, `timedatectl status`, `findmnt`, `aa-status`, `visudo -c`.

Todo lo demás se hace desde la **consola del servidor** con la cuenta inicial.

## Si algo falla

- Un mensaje `ERROR` explica la causa. Corríjala y vuelva a ejecutar el instalador: continúa donde quedó.
- Si se corta la conexión, el instalador sigue trabajando. Al volver, `sudo wv-install` muestra su avance.
- `sudo wv-install --estado` muestra las etapas hechas.
- El registro completo está en `/var/log/wv-install.log`.
- Si una confirmación llegó tarde, el cambio ya se deshizo: repita la etapa. En la etapa 02, entre por `IP_ACTUAL`.
- Antes de repetir etapas en un servidor en uso, el instalador nombra los servicios que reiniciará: hágalo en un horario tranquilo.

## Comandos de las herramientas

**Todo lo que hace la app también se puede hacer desde la terminal.** La app no tiene poderes propios: cada pantalla lee los datos con la opción `--json` y cada cambio lo hace el mismo comando que se describe aquí. Sirve para trabajar sin la app (por ejemplo si no abre), para repetir una tarea o para automatizarla.

Los comandos se ejecutan **en el servidor**, conectado por SSH como `adm-USUARIO`, con `sudo`. En los ejemplos, `USUARIO` es el usuario registrado (sin el prefijo `adm-`) y `NOMBRE` es el nombre de un área. Cada herramienta pide confirmación antes de cambiar algo, registra qué cuenta lo hizo y se deshace completa si una parte falla. Solo una herramienta modifica el sistema a la vez: si hay otra en curso, la segunda espera o avisa.

### Opciones que se repiten

| Opción | Dónde | Efecto |
|---|---|---|
| `--yes` | `wv-vpn`, `wv-restaurar`, `wv-install --cerrar-cuenta-inicial` | No pregunta antes de aplicar |
| `--json` | `wv-vpn`, `wv-aide`, `wv-access`, `wv-restaurar`, `wv-install --estado`, `wv-setip --actual` y `--comprobar` | Entrega un solo objeto JSON (`ok`, `datos`, `salida`): lo lee la app y sirve para scripts propios |
| `--force` | `wv-vpn` | Permite operaciones protegidas, como cambiar a un usuario que tiene cuenta de administración |
| `--plan` | `wv-vpn` (áreas) | Muestra qué cambiaría y termina sin modificar nada |
| `--help` | las herramientas en Python | Lista las opciones del comando |

### Qué comando hace cada cosa de la app

| En la app | Comando |
|---|---|
| Usuarios: Nuevo usuario | `wv-vpn add` |
| Ficha: Editar datos | `wv-vpn edit` |
| Ficha: Cambiar de área | `wv-vpn setrole` |
| Ficha: Nueva clave VPN, Nueva clave (carpetas) | `wv-vpn passwd`, `wv-vpn smb-passwd` |
| Ficha: Perfil VPN | `wv-vpn profile` |
| Ficha: Nuevo QR | `wv-vpn otp-reset` |
| Ficha: Dar o quitar acceso remoto | `wv-vpn vpn-add`, `wv-vpn vpn-del` |
| Ficha: Crear cuenta de administración, nueva clave | `wv-vpn admin-add`, `wv-vpn admin-passwd` |
| Ficha: Quitar o devolver acceso | `wv-vpn disable`, `wv-vpn enable` |
| Ficha: Eliminar la cuenta | `wv-vpn del` |
| Áreas y carpetas | `wv-vpn area-add`, `area-set`, `area-del`, `shares-sync` |
| Vigilancia: Revisar y aprobar, Comparar ahora | `wv-aide review` y `accept`, `wv-aide check` |
| Vigilancia: reportes de accesos | `wv-access report` |
| Servidor: Acceso desde internet | `wv-internet` |
| Servidor: Correo de avisos, Horario y feriados | `wv-access set mail`, `wv-access set access`, `wv-access holiday` |
| Servidor: Certificado de la VPN | `wv-vpn cert` |
| Servidor: Red del servidor | `wv-setip` |
| Servidor: Plazos de vencimiento | `wv-vpn plazos` |
| Servidor: Bloqueos | `wv-vpn bloqueos`, `wv-vpn desbloquear` |
| Servidor: Integridad de archivos | `wv-aide` |
| Servidor: Puntos de restauración | `wv-restaurar` |
| Servidor: Instalación | `wv-install` |
| Inicio: avisos | `wv-vpn check` |

### `wv-app`

`sudo wv-app` abre la app. Solo puede haber una abierta: si hay otra, lo dice y no abre.

`sudo wv-app --forzar` cierra la que esté abierta y abre una nueva. Muestra quién la tiene y pide confirmar. Si esa app está aplicando un cambio o mostrando claves que no se pueden volver a ver, espera a que termine; Ctrl+C cancela la espera sin cerrar nada.

### `wv-vpn`: usuarios, VPN, áreas y administradores

Forma general: `sudo wv-vpn SUBCOMANDO [argumentos] [--yes] [--force] [--json]`.

**Consultar (no cambia nada)**

| Subcomando | Qué muestra |
|---|---|
| `list` | Tabla: usuario, rol, IP de VPN, estado, estado de Samba, vencimiento de clave |
| `show USUARIO` | Ficha completa del usuario |
| `roles`, `rolenames` | Los roles con su grupo, bloque de IP y puertos; solo los nombres |
| `names`, `used-names` | Los usuarios registrados; todos los nombres alguna vez usados (incluidos los eliminados, que no se pueden reutilizar) |
| `areas` | Las áreas, cuántos usuarios tienen y qué grupos entran (`grupo:ro` o `grupo:rw`) |
| `claves [--todas]` | Contraseñas próximas a vencer; con `--todas`, todas las que vencen |
| `bloqueos` | Direcciones bloqueadas por Fail2ban y cuentas `adm-` bloqueadas, con los minutos que faltan |
| `check [--quick]` | Revisión completa del servidor. Cada línea `PROBLEM:` es una falla y `note:` un aviso; termina con `check: N problem(s)` y sale con error si N no es 0. Con `--quick` no compara los archivos ahora: muestra la última comparación de integridad |

**Usuarios**

| Subcomando | Qué hace |
|---|---|
| `add USUARIO --role ROL [--ip IP] [--vpn yes\|no]` | Da de alta al usuario: cuenta de uso diario, clave de carpetas y, si corresponde, VPN. `ROL` es su área (o `sistemas`, `direccion`). Pregunta el nombre completo y el correo. `--vpn` da o no acceso remoto a quien está en un área; `sistemas` y `direccion` siempre lo tienen. `--ip` pide una IP del bloque del rol. Muestra **una sola vez** las claves y el QR |
| `edit USUARIO` | Cambia el nombre y el correo |
| `setrole USUARIO ROL [--vpn yes\|no]` | Cambia de área. Si deja `sistemas` o `direccion`, hay que indicar `--vpn` |
| `disable USUARIO`, `enable USUARIO` | Suspende o reactiva al usuario (bloquea su clave, carpetas y VPN) |
| `del USUARIO` | Baja definitiva. El nombre queda reservado |
| `passwd USUARIO` | Clave nueva de la VPN, mostrada una vez |
| `smb-passwd USUARIO` | Clave nueva de las carpetas compartidas, mostrada una vez |
| `smb-disable USUARIO` | Quita las carpetas sin tocar la VPN (`enable` lo revierte) |
| `otp-reset USUARIO` | Nuevo secreto del código de 6 dígitos y nuevo QR |
| `key-rotate USUARIO` | Nueva llave de la VPN y nuevo perfil; el perfil anterior deja de funcionar |
| `profile USUARIO [--print]` | Regenera el archivo `.ovpn`. Con `--print` lo escribe solo por pantalla, para guardarlo con `> USUARIO.ovpn` |

**VPN y reglas de firewall por usuario**

| Subcomando | Qué hace |
|---|---|
| `vpn-add USUARIO [--ip IP]` | Da acceso remoto: IP del bloque del rol, llave, clave, segundo factor y perfil |
| `vpn-del USUARIO` | Quita el acceso remoto. No se permite en los roles que siempre lo tienen |
| `setip USUARIO IP` | Cambia la IP de VPN dentro del bloque; se aplica en la siguiente conexión |
| `fw add\|del USUARIO PUERTO` | Agrega o quita una excepción de firewall para la IP del usuario (por ejemplo `22/tcp`) |
| `fw-sync`, `webmin-sync` | Reconstruyen las reglas de firewall y los permisos de Webmin desde la configuración |

**Cuentas de administración**

| Subcomando | Qué hace |
|---|---|
| `admin-add USUARIO --pubkey ARCHIVO` | Crea `adm-USUARIO`. `ARCHIVO` es un archivo del servidor que contiene la llave pública (una línea `ssh-ed25519 ...`); la app, en cambio, la recibe pegada en pantalla |
| `admin-passwd USUARIO` | Clave nueva para `sudo` y el panel web |
| `admin-del USUARIO` | Elimina la cuenta de administración |
| `desbloquear IP\|CUENTA` | Levanta el bloqueo de una IP o de una cuenta `adm-` (ver `bloqueos`) |

**Áreas y carpetas.** Estos comandos reinician Samba: los archivos abiertos en ese momento se desconectan, y el comando lo avisa antes.

| Subcomando | Qué hace |
|---|---|
| `area-add NOMBRE [--grupo G --nivel ro\|rw]...` | Crea el área: grupo, carpeta, permisos y recurso compartido. Cada `--grupo` lleva su `--nivel`; sin ellos, solo entra el área |
| `area-set NOMBRE --grupo G --nivel none\|ro\|rw ...` | Cambia quién entra a la carpeta (`none` quita el acceso). Varios cambios en un solo reinicio |
| `area-del NOMBRE` | Retira el área; sus archivos quedan guardados en `/srv/samba/_archivo` |
| `shares-sync` | Reaplica carpetas, permisos y recursos desde la configuración, sin borrar nada |

Todos aceptan `--plan` (muestra el cambio y termina) y `--yes`. Ejemplo: `sudo wv-vpn area-add finanzas --grupo direccion --nivel ro --plan`.

**Plazos y certificado**

| Subcomando | Qué hace |
|---|---|
| `plazos [grupo.dato=días ...]` | Sin valores, muestra los plazos vigentes de vencimiento de claves; con valores, los cambia dentro de los límites permitidos |
| `cert estado` | Vigencia, huella y fase de la renovación del certificado de la VPN |
| `cert preparar` | Crea el certificado nuevo; el servidor acepta las dos huellas |
| `cert entregado USUARIO...` | Marca los perfiles ya entregados con la huella nueva |
| `cert cambiar` | El servidor pasa al certificado nuevo |
| `cert deshacer` | Vuelve al certificado anterior |
| `cert cerrar` | Cierra la renovación y retira la huella antigua |
| `cert descartar` | Cancela una renovación preparada |
| `cert plantilla` | Muestra la plantilla de perfil |

El procedimiento completo, con los plazos, está en [renovar el certificado de la VPN](GUIA-RENOVAR-CERTIFICADO-VPN.md).

### `wv-aide`: integridad de archivos

| Subcomando | Qué hace |
|---|---|
| `init` | Crea la base de referencia inicial (la etapa 16 la ejecuta) |
| `check [--summary]` | Compara el sistema con la base; no cambia nada. `--summary`: solo el resumen |
| `review` | Compara y muestra los cambios pendientes de aprobar |
| `accept` | Aprueba los cambios revisados y actualiza la base |
| `history` | Quién creó o actualizó la base |
| `show-config` | Qué se vigila: grupos, rutas y exclusiones |
| `health [--cached]` | Problemas de integridad (los usa `wv-vpn check`); `--cached` usa la última comparación |
| `set CLAVE=VALOR ...` | Cambia valores del archivo de ajustes |
| `group NOMBRE on\|off` | Activa o desactiva un grupo de reglas |
| `path add\|del GRUPO RUTA` | Agrega o quita una ruta vigilada de un grupo |
| `exclude add\|del RUTA` | Agrega o quita una exclusión |
| `apply` | Aplica los ajustes a las reglas de AIDE |

`set`, `group`, `path` y `exclude` solo preparan el cambio; con `--apply` se aplica enseguida.

### `wv-access`: accesos, horario y avisos

| Subcomando | Qué hace |
|---|---|
| `report [--days N] [--user USUARIO] [--off-hours] [--save]` | Informe de accesos (por defecto, el último día; `N` de 1 a 99). `--off-hours`: solo fuera de horario. `--save`: guarda una copia |
| `show-config` | Horario, umbrales, correo y feriados vigentes |
| `set access CLAVE=VALOR ... [--apply]` | Cambia el horario y los umbrales |
| `set mail CLAVE=VALOR ... [--apply]` | Cambia los ajustes del correo de avisos |
| `set-password` | Guarda la clave de la cuenta de correo (se escribe sin que se vea) |
| `test-mail` | Envía un correo de prueba |
| `holiday list\|add\|del FECHA [NOMBRE]` | Feriados que se tratan como fuera de horario |
| `scan`, `apply`, `health` | Revisar accesos nuevos (lo hace el temporizador), aplicar la configuración, y problemas para `wv-vpn check` |

### `wv-restaurar`: puntos de restauración

| Subcomando | Qué hace |
|---|---|
| `crear [--nota TEXTO]` | Guarda una copia de la configuración (la nota admite hasta 120 caracteres) |
| `listar`, `historial` | Los puntos guardados; quién creó, restauró o borró puntos |
| `restaurar ID` | Devuelve la configuración al punto indicado |
| `quitar ID` | Borra un punto |

Restaurar devuelve solo la configuración, no los archivos de las carpetas compartidas. Ver [la guía de restaurar](GUIA-RESTAURAR.md).

### `wv-internet`: acceso desde internet

| Subcomando | Qué hace |
|---|---|
| `estado`, `verificar` | Si el acceso está activo y a qué dirección apunta; comprueba que la dirección resuelva a la IP pública |
| `activar DIRECCION [URL\|-]` | Habilita la VPN desde internet para esa dirección. `URL` es la del actualizador de DNS; como lleva una clave, con `-` se escribe por la entrada estándar en lugar de ir en el comando |
| `desactivar` | Cierra el acceso desde internet |
| `aplicar`, `actualizar` | Reaplica la configuración guardada; ejecuta el actualizador de DNS |
| `plantilla` | Reescribe la plantilla de perfil con la dirección configurada |
| `validar` | Revisa el archivo de ajustes |

Ver [acceso desde internet](GUIA-ACCESO-INTERNET.md).

### `wv-setip`: red del servidor

| Uso | Qué hace |
|---|---|
| `sudo wv-setip` | Pregunta los datos y aplica la red nueva |
| `--actual` | Muestra la red vigente |
| `--comprobar IP/MASCARA ROUTER DNS PC` | Verifica los datos sin aplicar nada |
| `--aplicar IP/MASCARA ROUTER DNS PC` | Aplica la red nueva. Si no se confirma en 300 segundos, vuelve sola a la anterior |
| `--confirmar` | Confirma el cambio desde una conexión **nueva** |
| `--revertir` | Vuelve a la configuración anterior |

`DNS` va separado por comas (o `-` para dejar el actual) y `PC` es la IP del PC de administración (o `-`). `--activar` lo ejecuta un temporizador del sistema; no se usa a mano.

### `wv-install`: instalación

| Parámetro | Qué hace |
|---|---|
| (sin parámetros) | Ejecuta o continúa las etapas pendientes |
| `--estado [--json]` | Etapas hechas y pendientes |
| `--datos` | Vuelve a preguntar los datos del paso 3 |
| `--confirmar` | Confirma una etapa que dejó un cambio esperando confirmación |
| `--etapa NN` | Ejecuta o repite una sola etapa |
| `--plazo SEG` | Cambia el tiempo para confirmar (por defecto, 300 segundos) |
| `--cerrar-cuenta-inicial [--yes]` | Cierra la cuenta inicial (paso 6) |

Una cuenta `adm-` solo puede ejecutar `--estado`, `--confirmar`, `--cerrar-cuenta-inicial`, `--etapa 16` y `--etapa 17`. El resto se ejecuta con la cuenta inicial, en la consola del servidor.

### Herramientas de la consola del servidor

Se instalan en `/usr/local/sbin`, pueden repetirse sin problema y se ejecutan como root (con la cuenta inicial en la consola); `wv-vpn check` avisa cuándo conviene repetirlas. Solo `wv-cert-policy` está en la lista de `sudo` de `adm-`.

| Herramienta | Qué hace |
|---|---|
| `wv-pw-policy` | Valida los plazos de contraseñas de `/etc/wv-vpn/passwords.json` y los entrega como `max min warn inactive` |
| `wv-pw-aging` | Aplica el vencimiento de contraseñas a las cuentas. No cambia nada si alguna quedaría vencida de inmediato |
| `wv-cert-policy` | Valida los plazos del certificado de `/etc/wv-vpn/cert.json` (vigencia de 365 a 825 días, aviso de 30 a 180) |
| `wv-log-retention` | Retención de 13 semanas en los registros del sistema y del firewall |
| `wv-webmin-logs` | Rotación de 13 semanas de los registros de Webmin; hay que recargar Webmin después |
| `wv-webmin-no-root` | Impide entrar a Webmin como root; hay que recargar Webmin después y repetirla tras actualizar Webmin |
| `wv-mail` | Envía el correo de avisos (`send --subject ASUNTO`, el texto por la entrada estándar) o valida su configuración (`check-config`). Lo usa `wv-access`; no se ejecuta a mano con `sudo` desde `adm-` |

### Ejemplos

Alta de un usuario con acceso remoto, y su perfil de VPN:

```bash
sudo wv-vpn add USUARIO --role NOMBRE --vpn yes
sudo wv-vpn profile USUARIO --print > USUARIO.ovpn
```

Crear un área donde `direccion` solo ve, mostrando antes el cambio:

```bash
sudo wv-vpn area-add NOMBRE --grupo direccion --nivel ro --plan
sudo wv-vpn area-add NOMBRE --grupo direccion --nivel ro
```

Revisar y aprobar un cambio legítimo en los archivos vigilados:

```bash
sudo wv-aide review
sudo wv-aide accept
```

Guardar un punto de restauración antes de un cambio:

```bash
sudo wv-restaurar crear --nota "antes de cambiar el área"
```
