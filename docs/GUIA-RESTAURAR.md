# Watchtower Vault: puntos de restauración de la configuración

Guía para quien administra el servidor: cómo guardar la configuración antes de un cambio delicado y cómo volver atrás si algo sale mal.

## 1. Qué hace

Un **punto de restauración** es una copia comprimida de la **configuración** del servidor en un momento dado: red, cortafuegos, Samba, OpenVPN, SSH, Webmin, las áreas y los ajustes de `wv-vpn`, entre otros. Se puede crear a mano y, más tarde, **reponer** esos archivos.

- Guarda solo configuración. **No guarda** los archivos de las carpetas compartidas: eso es una copia de seguridad y no está incluido.
- **No guarda** las cuentas ni las claves de los usuarios (`/etc/passwd`, `shadow`, la base de Samba, el registro de usuarios y los OTP). Reponerlas dejaría desfasados a los usuarios, la VPN y los OTP.
- **No guarda** `/etc/sudoers.d`. Así un administrador no puede volver a un `sudo` más amplio de otra época.
- Al restaurar **no borra** lo que se creó después del punto: solo repone lo que el punto tenía.
- Antes de restaurar guarda **otro punto automático** (tipo «previo»), de modo que una restauración también se puede deshacer.

## 2. Cuándo crear un punto

Antes de lo que cuesta deshacer a mano:

- Cambiar la red del servidor (`wv-setip`) o el certificado de la VPN.
- Eliminar un área o cambiar muchos usuarios de área.
- Cambiar reglas del cortafuegos, SSH o Samba.
- Antes de una actualización grande.

Ponga una nota que diga para qué es: «antes de cambiar la IP», «antes de renovar el certificado».

## 3. Dónde se guardan

Los ajustes dicen `"dir": "auto"`. Entonces:

- Si `/srv/samba` es un **disco aparte** (un montaje propio: disco, partición o volumen; una carpeta enlazada con `mount --bind` no cuenta), los puntos van a `/srv/samba/.wv-restaurar`. Es lo mejor: si el disco del sistema falla, los puntos sobreviven y sirven para volver a configurar un servidor reinstalado.
- Si no, van a `/var/backups/wv-restaurar`, en el **mismo disco del sistema**. Funcionan, pero si ese disco falla se pierden con él. La herramienta lo avisa al crear un punto.

En los dos casos la carpeta es solo de root (permisos 700). Los puntos incluyen las claves de OpenVPN y de SSH del servidor, así que **no los copie a lugares sin protección**.

Si más adelante agrega el disco de datos, los puntos antiguos del disco del sistema se siguen mostrando y se pueden usar; los nuevos van al disco de datos. Para ver cuál es la situación actual: `sudo wv-restaurar listar`.

## 4. Cómo se usa

Desde la app: `sudo wv-app` > Servidor > Puntos de restauración (crear, ver, restaurar y borrar).

**Restaurar corta servicios.** Según lo que cambie, se reinician Samba (archivos abiertos desconectados) y OpenVPN (sesiones cortadas unos segundos) y se recarga el panel web. La confirmación lo dice antes de empezar. Después de restaurar, las carpetas compartidas y sus permisos quedan como dice la configuración recuperada; una carpeta creada después del punto no se borra, pero deja de compartirse.

Desde la consola:

```bash
sudo wv-restaurar crear --nota "antes de cambiar la IP"     # guarda un punto
sudo wv-restaurar listar                                    # lista con fecha, quién, nota y dónde está
sudo wv-restaurar restaurar 20261208-153000                 # repone los archivos de ese punto (pide confirmación)
sudo wv-restaurar quitar 20261208-153000                    # borra un punto
sudo wv-restaurar historial                                 # quién creó, restauró o borró puntos, y cuándo
```

Se conservan los **20 puntos más nuevos**; al crear uno más, se borra el más antiguo (el número se cambia en los ajustes: `keep`, hasta 50). Cada punto pesa poco (unos cientos de KiB), así que ese límite rara vez se alcanza; la lista y la pantalla muestran el tamaño de cada punto y el total.

**Control de la actividad.** Cada vez que se crea, restaura o borra un punto, queda una línea en el registro de `wv-vpn` (`/var/log/wv-vpn.log`) y en syslog, con la fecha y la cuenta que lo hizo. El borrado automático por pasar el límite también queda anotado, con el id del punto. `sudo wv-restaurar historial` (o el botón «Historial» de la app) muestra esas líneas, las más nuevas primero. Qué se guarda lo fija `paths` en los ajustes (solo root); la app no lo cambia. Para que nada se borre solo, suba `keep` a 50 y quite a mano lo que ya no sirva.

## 5. Restaurar paso a paso

1. `sudo wv-restaurar listar` y elija el punto por su fecha y su nota.
2. `sudo wv-restaurar restaurar ID`. Muestra cuántos archivos repone y pide escribir `si`. Desde la app, pide confirmación escrita.
   Si dice «hay otra herramienta wv en ejecución», otra tarea del servidor (por ejemplo la revisión de accesos, que corre cada 5 minutos) tiene el turno: espere unos segundos y repita.
3. La herramienta guarda un punto «previo» y repone los archivos. Después verifica y recarga solo los servicios cuyos archivos tocó (SSH, Samba, OpenVPN, Webmin, cortafuegos, auditoría). Si una verificación falla, lo dice y le da el comando exacto para volver.
4. Si repuso archivos de red, arranque o seguridad (`/etc/netplan`, `/etc/fstab`, AppArmor, PAM, módulos), **reinicie el servidor** para que apliquen: `sudo reboot`.
5. Termine con la revisión de siempre:
   ```bash
   sudo wv-aide review     # los archivos repuestos aparecen como cambios; revíselos
   sudo wv-aide accept
   sudo wv-vpn check       # debe decir: check: 0 problem(s)
   ```

**Si restauró el punto equivocado:** `sudo wv-restaurar listar` y restaure el punto «previo» que quedó justo antes (está marcado como `previo` y su nota dice «antes de restaurar ...»). El «previo» guarda el estado de *antes* de restaurar, sea cual sea: si ese estado ya estaba dañado, restaurarlo lo devuelve tal cual.

**Cuidado con la red.** Si el punto es de antes de cambiar la IP y la restaura por SSH, la conexión se cortará. Hágalo desde la consola del servidor, o con la VPN y una segunda vía de entrada.

## 6. Qué se guarda y cómo cambiarlo

Los ajustes están en `/etc/wv-vpn/restaurar.json` (se editan a mano; no hace falta aplicar nada):

- `keep`: cuántos puntos se conservan (1 a 50).
- `dir`: `"auto"` o una ruta absoluta.
- `paths`: las rutas que se guardan. Solo se aceptan rutas dentro de `/etc`, sin espacios.
- `exclude`: rutas que no se guardan aunque estén dentro de una de `paths`.

Si el archivo tiene un error, la herramienta dice en qué línea o qué clave está mal y no hace nada.

## 7. Lo que esta función no es

- No es una copia de seguridad de los archivos de los usuarios.
- No sustituye al snapshot del disco entero (LVM). Ese es un camino distinto, para quien tenga un segundo disco, y no está implementado aquí.
- No vuelve atrás paquetes instalados ni actualizaciones del sistema.
- No toca los usuarios ni las claves: para eso están las órdenes de `wv-vpn` (alta, baja, cambio de clave).
