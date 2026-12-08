# Puntos de restauración (wv-restaurar)
- `restaurar.json` -> /etc/wv-vpn/ (640). Editable a mano; no hace falta aplicar nada: la herramienta lo lee cada vez.
- `keep`: cuántos puntos se conservan (los más antiguos se borran al crear uno nuevo).
- `dir`: `"auto"` guarda en `/srv/samba/.wv-restaurar` si `/srv/samba` es un disco aparte (montaje) y, si no, en
  `/var/backups/wv-restaurar` (mismo disco del sistema). También admite una ruta absoluta.
- `paths` / `exclude`: solo rutas dentro de /etc. Las cuentas y claves de las personas no están y /etc/sudoers.d tampoco (ver el encabezado de scripts/wv-restaurar.py).
- La instalación la hace la etapa 08 (`wv-install`). Guía de uso: docs/GUIA-RESTAURAR.md.
