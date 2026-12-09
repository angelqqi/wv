# Watchtower Vault: instalar el servidor

Esta guía lleva un Ubuntu Server 26.04 recién instalado hasta un servidor funcionando. Se hace desde otro PC de la red, por SSH. Dura entre 20 y 30 minutos.

## Antes de empezar

| Se necesita | Detalle |
|---|---|
| Servidor | Ubuntu Server 26.04.1 recién instalado, con **OpenSSH** marcado durante la instalación |
| Cuenta inicial | La creada al instalar Ubuntu, con su contraseña |
| Internet | El servidor descarga programas |
| IP fija | Una dirección libre de la red local para el servidor, fuera del rango que reparte el router |
| IP del PC | La del PC desde el que se administra; nunca quedará bloqueada |

| En esta guía | Reemplazar por |
|---|---|
| `IP_ACTUAL` | dirección que tiene el servidor al empezar (en el servidor: `ip -4 -br addr`) |
| `IP_SERVIDOR` | la IP fija elegida |
| `CUENTA_INICIAL` | cuenta creada al instalar Ubuntu |

## Disco para los archivos compartidos

El servidor guarda las carpetas compartidas en **`/srv/samba`**. Se recomienda que esa ruta sea un **disco aparte** del disco del sistema: así, si los archivos llenan el disco, el servidor sigue funcionando.

> Este paso todavía no se ha probado con un segundo disco real; los nombres de las opciones pueden variar.

Hacerlo **mientras se instala Ubuntu**, en la pantalla de almacenamiento:

1. Elegir la distribución personalizada (*Custom storage layout*).
2. En el **segundo disco**, crear una partición con formato `ext4`.
3. Como punto de montaje elegir *Other* y escribir `/srv/samba`.
4. Antes de confirmar, comprobar que es el disco correcto: **se borra todo lo que tenga**.

Con Ubuntu ya instalado, se comprueba con:

```bash
findmnt /srv/samba
```

Debe mostrar una línea con el disco. Si no muestra nada, los archivos quedarán en el disco del sistema.

Lo que hace el instalador con esto:

- Si `/srv/samba` **no** es un disco aparte, avisa y continúa: los archivos quedan en el disco del sistema.
- Si `/etc/fstab` indica un disco para `/srv/samba` y **no está montado**, la etapa de Samba se detiene.
- Con el disco indicado en `/etc/fstab`, Samba **no arranca si el disco falta**. Así los archivos nunca se escriben por error en el disco del sistema. El servidor sí arranca (opción `nofail`) y la revisión (`sudo wv-vpn check`) avisa que falta el disco.
- La revisión también avisa cuando queda menos del 10 % de espacio libre y, como aviso, si la línea de `/etc/fstab` no tiene las opciones `nodev,nosuid,noexec,nofail`. Esas opciones se agregan a mano a esa línea, con cuidado, y se prueba con `sudo mount -a`.

Debe ser un montaje, no un acceso directo hacia otra carpeta. No montar un disco encima de `/srv/samba` cuando ya contiene archivos: quedarían ocultos. Un disco aparte tampoco reemplaza un respaldo.

## 1. Copiar el paquete al servidor

En el PC, desde la carpeta del proyecto:

```bash
tar -czf watchtower.tgz --exclude=__pycache__ install configs scripts app
scp watchtower.tgz CUENTA_INICIAL@IP_ACTUAL:
ssh CUENTA_INICIAL@IP_ACTUAL
```

Ya dentro del servidor:

```bash
mkdir paquete
tar -xzf watchtower.tgz -C paquete
cd paquete
sudo bash install/install.sh
```

## 2. Responder las preguntas

Las preguntas salen en cuadros, una por una: Enter acepta el valor que aparece y, si un dato no es válido, el cuadro lo explica y vuelve a preguntar. Al final muestra un resumen con **Guardar** o **Corregir**, y **Cancelar** (o Esc) sale sin guardar nada. Si el terminal no admite cuadros, las mismas preguntas salen como texto con el valor entre corchetes. Para forzar el texto: `WV_TEXTO=1 sudo -E bash install/install.sh`.

| Pregunta | Qué responder |
|---|---|
| Interfaz de red | Enter |
| Dirección IP fija, con máscara | `IP_SERVIDOR/24` (la máscara habitual) |
| Puerta de enlace | Enter, si muestra la IP del router |
| Servidores DNS | Enter |
| Zona horaria | Enter para Chile continental |
| Cuenta creada al instalar Ubuntu | Enter |
| IP del PC de administración | la IP de su PC |

Revise el resumen y escriba `si`.

## 3. Seguir al instalador

El instalador avanza solo y se detiene en dos casos:

- **Pide reiniciar:** ejecutar `sudo reboot`, esperar un minuto, volver a entrar y ejecutar `sudo wv-install`.
- **Pide confirmar:** abrir una **terminal nueva**, entrar al servidor y ejecutar `sudo wv-install --confirmar`. Hay **5 minutos**; si no se confirma, el cambio se deshace solo. Así se comprueba que el cambio no dejó a nadie fuera.

Si se vuelve a ejecutar el instalador en un servidor que ya está en uso, antes de preguntar «¿Continuar?» nombra los servicios que se van a reiniciar (Samba, OpenVPN o el panel web): se cortan los archivos abiertos, la VPN o el panel unos instantes. Hágalo en un horario tranquilo.

Cada vez que continúa, muestra las etapas que faltan y vuelve a preguntar si continuar (cuadro **Continuar / Cancelar**, o `si/no` en modo texto).

| Orden | Qué pasa | Qué hacer |
|---|---|---|
| 1 | Etapas 00 y 01: revisión y actualizaciones (tarda varios minutos) | `sudo reboot`, entrar a `IP_ACTUAL`, `sudo wv-install` |
| 2 | Etapa 02: **cambia la IP** | La terminal queda **congelada**: es normal, ciérrela. En una nueva: `ssh CUENTA_INICIAL@IP_SERVIDOR` y `sudo wv-install --confirmar` |
| 3 | Etapa 03: firewall | Terminal nueva y confirmar |
| 4 | Etapa 04: contraseñas | Terminal nueva y confirmar |
| 5 | Etapa 05: quita lo que sobra | `sudo reboot` y `sudo wv-install` |
| 6 | Etapas 06 a 12: carpetas, VPN, panel web, SSH | Terminal nueva y confirmar la 12 |
| 7 | Etapas 13 a 15: registros y auditoría | `sudo reboot` y `sudo wv-install` |
| 8 | La etapa 16 queda **pendiente** hasta cerrar la cuenta de instalación | Seguir con [Crear el primer administrador](GUIA-PRIMER-ADMINISTRADOR.md) y leer la sección siguiente |

La primera vez que se entra a `IP_SERVIDOR`, SSH pregunta si confía en el equipo (`Are you sure you want to continue connecting`): responder `yes`.

## Cerrar la cuenta de instalación (no se puede omitir)

La cuenta de instalación es la que se creó al instalar Ubuntu. Hasta la etapa 12 es la única que puede entrar, y por eso sigue abierta cuando esa etapa termina: la etapa 12 deja entrar a la vez a los administradores (solo con llave) y a esta cuenta (con contraseña), para que haya un camino de vuelta mientras se comprueba que el acceso nuevo sirve.

**Por qué es importante cerrarla.** Mientras siga abierta, el servidor no está terminado:

- entra por SSH con **contraseña**, no con llave, y quien la adivine o la vea escrita en un papel puede entrar a distancia;
- entra al **panel web**, fuera del grupo de las cuentas de administración;
- sus acciones no quedan asociadas a una persona de TI concreta, que es lo que permite saber quién hizo cada cosa.

Por eso la etapa 16 (integridad) y la revisión final no avanzan mientras esté abierta; la revisión (`sudo wv-vpn check`) la marca como problema, el instalador lo recuerda al terminar cada vez y la app lo muestra en **Inicio** y en **Servidor > Instalación**.

**Cómo se cierra.** Después de crear el primer administrador (ver [Crear el primer administrador](GUIA-PRIMER-ADMINISTRADOR.md)):

1. Conectarse por SSH como `adm-USUARIO` y comprobar que entra al servidor y al panel web.
2. Cerrarla desde la app (**Inicio** o **Servidor > Instalación > Cerrar la cuenta de instalación**, escribiendo `CERRAR`) o con `sudo wv-install --cerrar-cuenta-inicial`.
3. Sin cerrar esa sesión, abrir **otra** conexión como `adm-USUARIO` y comprobar que sigue entrando.
4. Terminar con `sudo wv-install` (etapas 16 y 17).

La cuenta de instalación sigue entrando en la **consola del servidor** (pantalla y teclado, o la consola de la máquina virtual): es el camino de emergencia. Conservar su contraseña en un lugar seguro.

**Si falla el cierre.** El cierre guarda antes una copia de la configuración de SSH y del panel web y, si algo sale mal, la restaura sola; el mensaje dice qué falló y todo queda como estaba (la cuenta sigue abierta). Cada mensaje y su solución:

| Mensaje | Qué pasó | Qué hacer |
|---|---|---|
| `antes hay que completar la etapa 12` | La etapa de SSH aún no se hizo | `sudo wv-install` hasta terminarla y confirmarla |
| `ejecutelo desde una cuenta de administrador (adm-...)` | Se intentó desde la cuenta de instalación | Entrar por SSH como `adm-USUARIO` y repetir |
| `ejecutelo conectado por SSH como adm-...` | Se intentó desde la consola, no desde SSH | Conectarse por SSH como `adm-USUARIO`: así queda probado que su llave funciona |
| `adm-... no tiene usuario en Webmin` | La cuenta de administración no tiene acceso al panel | Ejecutar `sudo wv-vpn check`; corregir lo que indique y repetir |
| `la configuracion de SSH tiene errores` o `SSH no queda limitado a los administradores` | La configuración nueva no pasó la validación | No se cambió nada. Ver `/var/log/wv-install.log` y repetir; si persiste, pedir ayuda |
| `Webmin no volvio a arrancar` | El panel web no reinició con la configuración nueva | Se restauró sola; revisar con `sudo systemctl status webmin` antes de repetir |
| `hay un cambio esperando confirmacion` | Una etapa anterior espera su confirmación | `sudo wv-install --confirmar` desde una conexión nueva |
| `hay otra herramienta wv en ejecucion` | Otra orden de administración está trabajando | Esperar un minuto y repetir. Solo las órdenes que cambian algo toman el turno; las lecturas (listas, `check`, `bloqueos`) ya no lo piden |

**Si después de cerrar no se puede entrar como administrador.** No hace falta reinstalar:

1. Ir a la consola del servidor y entrar con la cuenta de instalación.
2. Restaurar la copia hecha antes del cierre (la carpeta más reciente `cierre-FECHA`):

   ```bash
   copia=$(ls -d /var/backups/wv-install/cierre-* | tail -1)
   sudo cp -a "$copia/10-hardening.conf" /etc/ssh/sshd_config.d/
   sudo cp -a "$copia/miniserv.users" /etc/webmin/
   sudo sshd -t && sudo systemctl reload ssh
   sudo systemctl reload-or-restart webmin
   ```

3. La cuenta de instalación vuelve a entrar por SSH. Corregir la causa (llave del administrador, usuario del panel) con `sudo wv-vpn check` y repetir el cierre.

El cierre queda en el registro de administración (`/var/log/wv-vpn.log`, con quién lo hizo y cuándo) y en `/var/log/wv-install.log`.

## Después de instalar

El servidor acepta la VPN solo desde la red local. Para el teletrabajo (conectarse desde internet) hay que reenviar un puerto en el router y encender el acceso desde el menú: ver `GUIA-ACCESO-INTERNET.md`. Es opcional.

## Si algo falla

- Un mensaje `ERROR` explica la causa. Corregirla y ejecutar otra vez `sudo wv-install`: continúa donde quedó.
- Si se corta la conexión, el instalador sigue trabajando. Al volver a entrar, `sudo wv-install` muestra su avance.
- `sudo wv-install --estado` muestra qué etapas están hechas.
- El registro completo está en `/var/log/wv-install.log`.
- Si una confirmación llegó tarde, el cambio ya se deshizo: ejecutar `sudo wv-install` y repetir. En la etapa 02, entrar por `IP_ACTUAL`.
