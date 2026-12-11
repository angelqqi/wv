# Watchtower Vault: áreas, carpetas y acceso desde fuera

Esta guía es para quien administra el servidor ya instalado. Se usa la app (`sudo wv-app`); cada pantalla muestra una **vista previa** de lo que va a pasar antes de pedir confirmación.

## Cómo está organizado

Cada persona pertenece a **un solo** rol o área, y ese rol o área decide qué carpeta usa.

| Rol o área | Quién | VPN (acceso desde fuera de la oficina) | Carpeta |
|---|---|---|---|
| `sistemas` | TI. Solo estas personas pueden tener cuenta de administrador | siempre | `\\IP_SERVIDOR\sistemas` |
| `direccion` | Dirección | siempre | `\\IP_SERVIDOR\direccion` |
| un **área** que crea la empresa (por ejemplo `rrhh`, `ventas`) | el resto de las personas | **no**, salvo que se la den una por una | `\\IP_SERVIDOR\NOMBRE_DEL_AREA` |

- `sistemas` y `direccion` vienen creados al instalar. Las demás áreas las crea la empresa cuando las necesita; el servidor no trae ninguna.
- Una persona de un área trabaja desde la **oficina** (red local). Si de verdad necesita entrar desde fuera, se le da acceso remoto (más abajo).
- Con acceso remoto solo se llega a las **carpetas compartidas**. No se llega a SSH ni al panel web.
- El nombre del área es también el nombre de su grupo y de su carpeta. Un nombre sirve solo para una cosa: el de un área no puede coincidir con el de una persona (tampoco con el de una persona eliminada, porque esos nombres no se reutilizan). Un área eliminada sí puede volver a crearse con el mismo nombre.

## Crear un área

1. `sudo wv-app` → **Áreas y carpetas** → **Nueva área**.
2. Escribir el nombre: de 3 a 20 letras minúsculas o números, empezando por letra, sin tildes ni espacios (`rrhh`). No sirven `sistemas`, `direccion`, `remotos`, `admin`, `sudo`, `root`, ni los que empiezan con `adm`.
3. Leer la vista previa y confirmar.

El área nueva solo la usa su propio grupo. Para que otros grupos entren, ver **Quién entra a cada carpeta**.

**Samba se reinicia** al crear, cambiar o eliminar un área, y se cortan los archivos que estén abiertos en ese momento. La app lo avisa antes de confirmar. Conviene hacerlo en un horario tranquilo.

Con comandos: `sudo wv-vpn area-add NOMBRE`. Se puede dar acceso al crearla: `sudo wv-vpn area-add NOMBRE --grupo direccion --nivel ro`.

## Dar de alta a una persona en un área

**Nuevo usuario** → elegir el área. La app pregunta **¿Podrá entrar desde fuera (VPN)?** La respuesta normal es **No**.

## Acceso desde fuera de la oficina (persona de un área)

Es una excepción, persona por persona. Úsela solo si hace falta. Para que la persona se conecte desde su casa o su celular, el servidor debe tener encendido el acceso desde internet, que viene apagado: ver `GUIA-ACCESO-INTERNET.md`.

- **Dar:** **Usuarios** → la persona → **Dar acceso remoto**. Se muestran, una sola vez, sus claves y el código QR; se entregan como se explica en `GUIA-APP.md`.
- **Quitar:** su ficha → **Quitar acceso remoto**. Su perfil deja de servir. Las carpetas siguen funcionando en la oficina.
- La revisión (`sudo wv-vpn check`) muestra una línea `note: remote VPN access: …` con quienes lo tienen. Es un aviso, no un problema.

Las personas de `sistemas` y `direccion` tienen VPN siempre: no se les puede quitar, solo cambiarlas de rol o deshabilitarlas.

## Cambiar a una persona de área o de rol

**Usuarios** → la persona → **Cambiar de área**.

| Cambio | Qué pasa con su acceso remoto |
|---|---|
| de un área a otra | se mantiene como estaba (si lo tenía, conserva la misma IP y el mismo perfil) |
| de un área a `sistemas` o `direccion` | pasa a tener VPN, con una IP del bloque de ese rol |
| de `sistemas` o `direccion` a un área | si tiene acceso remoto, lo conserva; se puede quitar después desde su ficha |

La persona deja la carpeta anterior y entra en la nueva. Las sesiones abiertas conservan el acceso anterior hasta que se reconecten.

## Quién entra a cada carpeta

Cada carpeta tiene un **grupo dueño** (el área del mismo nombre), que siempre edita. A los demás grupos (`direccion` y las otras áreas) se les puede dar, carpeta por carpeta:

| Nivel | Qué puede hacer |
|---|---|
| sin acceso | No entra, y no ve la carpeta en la lista del servidor |
| **solo ver** (`ro`) | Abre y copia archivos. No crea, modifica ni borra |
| **edita** (`rw`) | Crea, modifica y borra, igual que el grupo dueño |

El permiso es del **grupo**, no de una persona: vale para todos los que estén en él. `sistemas` no recibe acceso a otras carpetas: quien necesite llegar a los archivos como administrador lo hace desde la consola del servidor.

**En la app:** **Áreas y carpetas** → **Permisos de carpetas**, elegir la carpeta, cambiar el acceso de cada grupo, **Aplicar los cambios** y confirmar.

**Con comandos:**

```bash
sudo wv-vpn area-set finanzas --grupo direccion --nivel ro                # direccion solo ve
sudo wv-vpn area-set finanzas --grupo rrhh --nivel rw --grupo direccion --nivel none
sudo wv-vpn area-set finanzas --grupo ventas --nivel ro --plan            # muestra qué cambiaría, sin tocar nada
sudo wv-vpn areas                                                         # quién entra a cada carpeta
```

Vale para los archivos que ya había y para los que se creen después. Samba se reinicia al aplicar: quien tenga archivos abiertos se desconecta y vuelve a conectarse con los permisos nuevos.

## Carpeta compartida entre varias áreas

Se crea un área **sin personas** (por ejemplo `comun`) y se da `edita` o `solo ver` a los grupos que deban usarla. Cada persona sigue perteneciendo a una sola área.

## Eliminar un área y recuperar sus archivos

**Los archivos nunca se borran.** Al eliminar un área:

- La carpeta se mueve a `/srv/samba/_archivo/NOMBRE-AAAAMMDD-HHMMSS`.
- Solo se puede ver desde la consola del servidor. **No se ve en la red.**
- Siguen ocupando espacio en el disco hasta que alguien los borre a mano. Incluir esa carpeta en los respaldos.
- La app muestra la ruta exacta antes de confirmar y pide escribir el nombre del área.
- Los permisos que el grupo del área tenía sobre otras carpetas se quitan.
- No se puede eliminar un área que todavía tiene personas, aunque estén deshabilitadas: primero hay que cambiarlas de área o eliminarlas.

**Ver lo archivado** (en la consola del servidor, con la cuenta inicial; el `sudo` de `adm-USUARIO` no permite estos comandos, ni los de copia que siguen):

```bash
sudo ls /srv/samba/_archivo
sudo du -sh /srv/samba/_archivo/*
```

**Devolver los archivos a un área.** Se crea el área otra vez (con el mismo nombre u otro) y se copia el contenido:

```bash
sudo wv-vpn area-add NOMBRE
sudo cp -a /srv/samba/_archivo/NOMBRE-AAAAMMDD-HHMMSS/. /srv/samba/NOMBRE/
sudo chown -R root:NOMBRE /srv/samba/NOMBRE
sudo find /srv/samba/NOMBRE -type d -exec chmod 2770 {} +
sudo find /srv/samba/NOMBRE -type f -exec chmod 0660 {} +
sudo wv-vpn shares-sync
```

Las personas del área ven los archivos en cuanto entran. La copia queda en el archivo; cuando se confirme que todo está bien, se puede borrar el original con `sudo rm -r /srv/samba/_archivo/NOMBRE-AAAAMMDD-HHMMSS`.

**Copiar los archivos a otro lugar** (por ejemplo al disco del administrador):

```bash
sudo cp -a /srv/samba/_archivo/NOMBRE-AAAAMMDD-HHMMSS/. /ruta/de/destino/
```

## Reponer carpetas y permisos

Si una carpeta de un área falta o tiene mal los permisos (la revisión lo indica), **Áreas y carpetas** → **Reponer carpetas**, o `sudo wv-vpn shares-sync`. Vuelve a crear lo que falte, reaplica los permisos de la configuración y quita los que no estén en ella. **No borra archivos.** Reinicia Samba, por eso pide confirmación.

## Cambiar la dirección del servidor

Sirve para mover el servidor a otra IP, otro router u otros servidores DNS, o para cambiar el PC de administración que nunca se bloquea. Conviene hacerlo con calma: hay que poder abrir una **conexión nueva** al servidor con la dirección nueva.

1. `sudo wv-app` → **Servidor** → **Red del servidor** → **Cambiar la red**.
2. Revisar o escribir los datos (Enter deja el actual), ver qué cambiará y escribir `CAMBIAR RED`.
3. Unos segundos después la dirección cambia y la conexión actual se corta.
4. **En menos de 5 minutos**, abrir una conexión **nueva** a la IP nueva y ejecutar `sudo wv-app` → **Servidor** → **Red del servidor** → **Confirmar el cambio** (o `sudo wv-setip --confirmar`).

Si no se confirma a tiempo, el servidor **vuelve solo** a la configuración anterior. Tampoco se acepta la confirmación desde la conexión vieja: así queda demostrado que la dirección nueva funciona.

Al confirmar, el servidor actualiza solo las reglas del firewall de la red local, los datos de la instalación, la dirección a la que apuntan los perfiles VPN nuevos y la lista de PC que nunca se bloquean. **Los perfiles VPN ya entregados siguen apuntando a la dirección anterior:** hay que entregarlos otra vez a cada persona con VPN (**Usuarios** → la persona → **Perfil VPN**).

El cambio solo se puede pedir desde un equipo que esté en la red nueva.

## Después de cualquier cambio

Crear áreas, personas o cambiar la red modifica archivos que el servidor vigila. La revisión de integridad mostrará esos cambios hasta que alguien los lea y los acepte: **Vigilancia** → **Revisar y aprobar los cambios** (ver `GUIA-AIDE.md`). Es normal, no una avería.
