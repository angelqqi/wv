# Watchtower Vault: integridad de archivos con AIDE

Guía para quien administra el servidor: cómo crear la base, revisarla y actualizarla.

## 1. Qué hace

AIDE guarda una **base** con una ficha de cada archivo vigilado: su huella (un número calculado a partir del contenido), dueño, grupo y permisos. Después compara el servidor con esas fichas e informa lo **agregado, eliminado y modificado**.

- No guarda copias de los archivos: dice qué cambió, pero no qué línea, y no restaura nada.
- No bloquea ningún cambio.
- Comparar nunca modifica la base. Un cambio sigue apareciendo hasta que un administrador lo acepta.

## 2. Qué se vigila

Cuentas y `sudo`, autenticación, SSH y sus llaves, red y cortafuegos, Samba, OpenVPN, Webmin, `/etc/wv-vpn`, AppArmor, auditd, fail2ban, ajustes del núcleo, tareas y servicios de arranque, orígenes de actualización, programas del sistema y propios, herramientas de auditoría y `/boot`.

No se vigilan las carpetas compartidas de Samba, los registros, los temporales, el resto de `/home` ni las bibliotecas (`/usr/lib`).

La lista exacta se ve en `sudo wv-app` > Servidor > Integridad de archivos.

## Instalar AIDE

Lo instala `wv-install` con las etapas 15 (auditoría) y 16 (integridad). Después crea la base.

## 3. Crear la base (una sola vez)

**Cuándo:** con el servidor terminado y en un estado que se sabe bueno. Lo que ya estuviera mal antes de crear la base quedará registrado como normal.

```bash
sudo wv-vpn check      # resolver antes cualquier problema que no sea la falta de base
sudo wv-aide init      # crea la base
sudo wv-vpn check      # no debe informar cambios
```

La base queda en `/var/lib/aide/aide.db`.

## 4. Revisar si algo cambió

| Cómo | Qué muestra |
|---|---|
| `sudo wv-vpn check` | Compara en el momento. Resume por grupo, con algunas rutas |
| `sudo wv-aide check` | El informe completo de AIDE |
| `wv-app` > Vigilancia > Comparar ahora | El mismo informe completo |
| Inicio de `wv-app` | Lo que encontró la última comparación (la de `wv-aide-diario` por la madrugada, o la de **Comparar ahora**); no compara al abrir |
| Correo diario | El resultado de `wv-vpn check`, si hay problemas y el correo está activado |

Si el único cambio es `/etc/webmin/miniserv.conf`, `wv-vpn check` lo muestra como `note:` y no como problema, porque abrir una terminal en Webmin lo modifica sin que sea una manipulación. Una nota sola no genera el correo diario. Si ese archivo cambia junto con otros, o desaparece o aparece uno nuevo, sale como problema, como siempre.

El cuadro **Pendiente** de Inicio repite el resultado de la última comparación, con su fecha, para no demorar la pantalla.

## 5. Investigar un cambio

Antes de aceptar, **cada** cambio debe tener una explicación.

1. ¿Lo hizo alguien del equipo? Por ejemplo, crear un usuario cambia las cuentas, la VPN y el cortafuegos.
2. ¿Quién y cuándo? `sudo ausearch -f /ruta/del/archivo -i`
3. En programas y `/boot`, las actualizaciones automáticas son la causa habitual. Compara la fecha con `/var/log/apt/history.log`. auditd no vigila las carpetas de programas.

Si un cambio no tiene explicación, **no actualices la base**. Conserva el informe y averigua qué pasó.

## 6. Actualizar la base

**Cuándo:** después de cambios legítimos y ya revisados (gestión de usuarios, cambios de configuración, actualizaciones), o después de modificar qué se vigila.

**Desde la aplicación:**

1. `sudo wv-app` > Vigilancia > Revisar y aprobar.
2. Lee el informe completo.
3. Si todo tiene explicación, elige `Sí, aprobarlos`. Con `No, cancelar` no cambia nada.

**Desde la terminal:**

```bash
sudo wv-aide review    # compara y prepara una base candidata
sudo wv-aide accept    # la acepta
```

Se acepta exactamente la base que se preparó junto con el informe leído. La revisión vale 60 minutos; pasado ese plazo hay que repetirla. La base anterior queda en `/var/lib/aide/aide.db.prev`.

**Ojo:** aceptar incluye todos los cambios del informe; no se puede elegir. Lo que cambie después de la revisión aparecerá en la comparación siguiente.

Quién creó o actualizó la base queda en `sudo wv-aide history` (en la app: Servidor > Integridad de archivos > Historial). Los informes revisados quedan en `/var/log/wv-aide/`.

## 7. Ajustar la configuración

Se puede hacer desde el menú o editando `/etc/wv-vpn/aide.json`.

| Ajuste | Para qué |
|---|---|
| `groups` | Grupos de rutas; cada uno se puede activar, desactivar o ampliar |
| `attrs` (por grupo) | `content`: contenido y permisos. `perms`: solo dueño y permisos. `tools`: herramientas de auditoría |
| `exclude` | Rutas que no se comparan. `*` representa un nombre cualquiera |
| `daily_time`, `random_delay_minutes` | Hora y margen de las dos tareas diarias: la de AIDE (`dailyaidecheck`, deja su informe en los registros) y `wv-aide-diario`, que compara y guarda lo encontrado para que la app lo muestre en Inicio |
| `check_in_wv_check` | Si es `false`, `wv-vpn check` y el correo diario **dejan de comparar archivos** |

Después de editar el archivo a mano:

```bash
sudo wv-aide apply     # genera la configuración de AIDE
sudo wv-aide review    # solo si cambiaron las rutas
sudo wv-aide accept
```

El menú aplica los cambios solo, pero la base hay que actualizarla igual. No edites `/etc/aide/aide.conf`: se genera a partir de `aide.json`.

El correo se configura en Servidor > Correo de avisos. Su hora es `daily_time` de `access.json`, no la de AIDE.

## 8. Problemas frecuentes

| Mensaje | Qué hacer |
|---|---|
| `no hay base` | `sudo wv-aide init` |
| `aide.json cambió y no se ha aplicado` | `sudo wv-aide apply` |
| `las rutas vigiladas cambiaron desde que se creó la base` | Revisar y aceptar |
| `hay carpetas .ssh sin vigilar en auditd` (tras crear un administrador) | `sudo wv-aide apply` |
| `la revisión tiene más de 60 minutos` | `sudo wv-aide review` otra vez |
| `AIDE terminó con error N` | Revisar el mensaje que lo acompaña |
| `note: ... cambió /etc/webmin/miniserv.conf` (aparece como nota, no como problema) | Es normal después de abrir una terminal en Webmin: Webmin guarda ahí datos temporales de la sesión y a veces los deja en otro orden. Si usted o un administrador usó la terminal, revise con `sudo wv-aide review` y acepte con `sudo wv-aide accept`. Si nadie la usó, investigue con `sudo ausearch -f /etc/webmin/miniserv.conf -i` |

## 9. Límites

- Quien tenga acceso de root puede modificar un archivo y rehacer la base. AIDE ayuda a detectar cambios, no protege contra eso.
- No detecta una biblioteca reemplazada en `/usr/lib`.
- No dice quién hizo un cambio: para eso está auditd, donde hay reglas para esa ruta.
- La comparación diaria ve el estado del momento: un archivo cambiado y devuelto a su contenido original puede no aparecer.
