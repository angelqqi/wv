# Certificado del servidor VPN: plazos

Archivo en el servidor: `/etc/wv-vpn/cert.json`. Define cuánto dura el certificado con que el servidor VPN se identifica
y con cuánta anticipación se avisa para renovarlo.

| Dato | Significado | Valor inicial | Se admite |
|---|---|---|---|
| `validity_days` | Días de vigencia del **próximo** certificado que se cree. El actual conserva su fecha | 825 | 365 a 825 |
| `warn_days` | Días antes del vencimiento en que se avisa y se empieza a preparar el siguiente | 90 | 30 a 180, menor que `validity_days` |

Para cambiarlo, lo normal es la app (Servidor > Plazos de vencimiento) o `sudo wv-vpn plazos cert.warn_days=60` (valida y registra el cambio).
A mano:

1. `sudo nano /etc/wv-vpn/cert.json`
2. `sudo wv-cert-policy` (muestra los dos valores si el archivo es válido; si no, explica qué corregir)

Si un valor está fuera de rango o el archivo está mal escrito, el programa no continúa y lo explica.
El instalador no pisa este archivo si ya existe.
