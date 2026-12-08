# AppArmor: archivos y análisis

## Qué usar en la automatización

| Archivo | Origen | ¿Se copia en la instalación? |
|---|---|---|
| `local-who` -> `/etc/apparmor.d/local/who` | Propio | **Sí** |
| `referencia/usr.sbin.smbd`, `usr.sbin.nmbd`, `samba-*` | Paquete `apparmor-profiles` 5.0.2, sin cambios | No: se instala el paquete, que además recibe actualizaciones |
| `referencia/samba/smbd-shares` | Generado por Samba a partir de `smb.conf` | No: se genera solo |
| `referencia/who` | Paquete `apparmor`, sin cambios | No |

Los archivos de `referencia/` son copias del servidor del 2026-12-04, guardadas para analizarlos.

## Pasos para el script de primera configuración
1. Instalar Samba y escribir `smb.conf` con las carpetas.
2. `apt-get install apparmor-utils apparmor-profiles` (los perfiles quedan en modo estricto al instalarse).
3. Copiar `local-who` y recargar: `apparmor_parser -r /etc/apparmor.d/who`.
4. `systemctl restart smbd` (genera los permisos de las carpetas).
5. Verificar con `aa-status` y con el acceso de un usuario de prueba.

## Regla para la herramienta de administración
- Al agregar una carpeta compartida hay que **reiniciar** `smbd`. Con `reload` la carpeta queda bloqueada.
- El permiso solo se vuelve a generar si `smb.conf` tiene fecha más nueva que `smbd-shares`.
  Al restaurar una copia de `smb.conf` que conserve la fecha (`cp -a`), ejecutar antes `touch /etc/samba/smb.conf`.
- Las rutas con variables (`%`) no se agregan.

## Observaciones sobre el perfil de Samba (no se cambió)
- Permite leer y escribir dentro de las carpetas personales (`@{HOMEDIRS}`). El servidor no comparte esas carpetas;
  se podría negar con una regla en `local/usr.sbin.smbd`. No probado.
- Conserva permisos amplios (`dac_override`, `dac_read_search`, `sys_admin`): limita rutas, no vuelve a Samba inofensivo.
