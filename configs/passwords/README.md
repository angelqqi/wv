# Caducidad de las contraseñas

Archivo en el servidor: `/etc/wv-vpn/passwords.json`. Vale para las contraseñas del sistema (VPN y administradores).
Las contraseñas de las carpetas compartidas (Samba) no caducan.

| Dato | Significado | Valor inicial | Se admite |
|---|---|---|---|
| `max_days` | Días que dura una contraseña | 365 | 30 a 365 |
| `min_days` | Días que la persona debe esperar para volver a cambiarla | 1 | 1 a 7 |
| `warn_days` | Días de aviso antes de que venza | 30 | 7 a 60, menor que `max_days` |
| `inactive_days` | Días después del vencimiento hasta bloquear la cuenta | 45 | 7 a 45 |

Para cambiarlo, lo normal es la app (Servidor > Plazos de vencimiento) o `sudo wv-vpn plazos claves.max_days=300` (valida, aplica a las cuentas y registra el cambio).
A mano:

1. `sudo nano /etc/wv-vpn/passwords.json`
2. `sudo wv-pw-aging` (aplica los valores a las cuentas nuevas y a las existentes)
3. `sudo wv-vpn check`

Si un valor está fuera de rango o el archivo está mal escrito, `wv-pw-aging` no cambia nada y lo explica.
Si al acortar `max_days` alguna cuenta quedara vencida en el acto, tampoco cambia nada: hay que renovar antes esa clave.
