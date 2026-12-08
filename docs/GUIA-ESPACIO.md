# Watchtower Vault: vigilar el espacio en disco

Guía para quien administra el servidor: cómo saber cuánto espacio queda en las carpetas compartidas, quién lo está usando y qué hacer cuando se acaba. Es solo una guía de comandos: el servidor no trae una pantalla ni una herramienta propia para esto, porque en una pyme alcanza con mirar de vez en cuando.

## 1. Por qué importa

- Las carpetas de las áreas viven en `/srv/samba`. Si ese disco se llena, nadie puede guardar archivos y Samba empieza a dar errores raros.
- La auditoría (`auditd`) guarda sus registros en el disco del sistema. Si ese disco se llena, la auditoría se **suspende** (así está configurado, por la norma CIS): el servidor sigue funcionando pero deja de registrar lo que pasa. Por eso `wv-access` manda el correo «Queda poco espacio en disco para la auditoría» cuando quedan pocos megabytes en esa carpeta.
- Lo ideal es que `/srv/samba` sea un **disco aparte**: así los archivos de las áreas no pueden llenar el disco del sistema. Si no lo es, el riesgo de arriba es real.

## 2. Qué avisa el servidor solo

- `wv-vpn check` (y la pantalla de revisión de la app) marca un problema cuando en `/srv/samba` queda **menos del 10 % libre**: «disco de /srv/samba: solo queda N % libre». Si el disco de datos está en `/etc/fstab` y no está montado, también lo dice.
- El correo de auditoría descrito arriba.

No hay cuotas por área ni un tope por archivo: Samba no trae uno nativo, y para una pyme se resuelve hablando con el área.

## 3. Mirar el espacio (cualquier administrador `adm-*`)

Estos comandos no necesitan `sudo`:

```
df -h /srv/samba /
```

Muestra el tamaño, lo usado y el porcentaje de cada disco. La columna `Montado en` dice si `/srv/samba` es un disco aparte (aparece con su propia línea) o parte de `/` (el disco del sistema).

```
wv-vpn check
```

(con `sudo`, como siempre). Es la revisión completa; el espacio es una de sus líneas.

## 4. Saber quién ocupa el espacio (cuenta inicial o root)

Estos comandos leen las carpetas de las áreas, que solo puede leer root, y la lista cerrada de `sudo` de los `adm-*` **no** incluye `du` ni `find`. Se hacen por consola con la cuenta inicial (la misma del camino de emergencia; si ya se cerró, hay que reabrirla con el procedimiento de `GUIA-PRIMER-ADMINISTRADOR.md`):

```
du -sh /srv/samba/* | sort -h
```

Cuánto pesa cada carpeta de área, de menor a mayor.

```
find /srv/samba -type f -size +1G -exec ls -lh {} +
```

Los archivos de más de 1 GB (cambie `1G` por `500M`, `100M`…).

```
find /srv/samba -type f \( -iname '*.iso' -o -iname '*.mp4' -o -iname '*.zip' \) -exec ls -lh {} +
```

Archivos de tipos que suelen pesar y rara vez son trabajo de la empresa. No los borre usted: avise al área.

```
ls -l /srv/samba/AREA/RUTA/archivo
```

El dueño aparece en la tercera columna (la persona que lo guardó). Para saber quién lo creó o cuándo, la auditoría lo registra: con `sudo ausearch -ts today -i` se ven los eventos del día.

## 5. Cuándo actuar

| Uso del disco | Qué hacer |
|---|---|
| Hasta 80 % | Nada. Mirar `df -h` una vez al mes. |
| 80 a 90 % | Hablar con el área que más ocupa (sección 4) y pedirle que ordene o borre lo que ya no usa. Planificar ampliar el disco. |
| Más de 90 % | Es urgente: liberar espacio hoy o ampliar el disco. `wv-vpn check` ya lo estará marcando como problema. |
| 100 % | Ver la sección 6. |

## 6. Si el disco se llenó

1. No reinicie ni apague el servidor: no libera nada y puede complicar el arranque.
2. Con la cuenta inicial, identifique qué ocupa más (sección 4) y pida al área responsable que borre archivos. Los borra la propia persona desde su carpeta; los administradores no deciden qué archivo de trabajo sobra.
3. Si el que se llenó es el disco del sistema (`/`), revise también los registros viejos: `sudo journalctl --no-pager --disk-usage` y `/var/backups/wv-restaurar` (los puntos de restauración se pueden quitar con `wv-restaurar quitar ID`; ver `GUIA-RESTAURAR.md`).
4. Cuando haya espacio, compruebe con `wv-vpn check` y, si la auditoría se suspendió, revise `sudo systemctl --no-pager status auditd` y reinícielo con la cuenta inicial si hace falta.
5. Anote qué área lo causó y acuerde con ella un límite razonable (por ejemplo, dónde guardar videos o copias grandes).

## 7. Ampliar el espacio

- **Disco de datos aparte ya existente:** se amplía el disco virtual o físico y luego el sistema de archivos (`resize2fs`). Es una tarea de consola con la cuenta inicial y conviene hacerla con un respaldo y un punto de restauración (`wv-restaurar crear`) antes.
- **Todavía sin disco aparte:** agregue uno, móntelo en `/srv/samba` con su línea en `/etc/fstab` (con `nodev,nosuid,noexec,nofail`) y mueva allí las carpetas de las áreas. La guía `GUIA-INSTALACION.md` explica el disco de datos.

## 8. Qué no incluye (a propósito)

Cuotas por área, bloqueo de tipos de archivo, informe de espacio por correo, papelera con borrado automático y antivirus. Si el crecimiento de los datos lo exige más adelante, quedan anotados en `plan-futuro.md`.
