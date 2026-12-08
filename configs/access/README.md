# Accesos y avisos (wv-access, wv-mail)

La instalación la hace `wv-install` (etapa 14): programas, carpeta de estado, registro, rotación y temporizador.

| Archivo en `/etc/wv-vpn/` | Contenido |
|---|---|
| `access.json` | minutos entre revisiones, días y horas laborales, resumen y revisión diarios |
| `mail.json` | activado, proveedor (`google` u `other`), cuenta que envía, destinatarios; con `other`: `host`, `port`, `security` (`starttls` o `ssl`) |
| `holidays.json` | `{"holidays": {"AAAA-MM-DD": "nombre"}}` (revisar cada año) |
| `mail-messages.json` | **los textos de todos los correos** (asunto y cuerpo de cada aviso). Edítalo a mano para personalizarlos; la aplicación solo toma las plantillas de aquí |
| `mail.secret` | contraseña de correo (root 600): `sudo wv-access set-password` |

Los ejemplos de esta carpeta son los valores iniciales. Tras cambiar a mano la frecuencia, el puerto o
activar el correo: `sudo wv-access apply`. Un archivo mal escrito no detiene los avisos: se usa la última
versión válida y se avisa. App: `sudo wv-app` > Servidor > Correo de avisos y Horario y feriados.

Aviso de espacio: `wv-access` compara el espacio libre de `/var/log/audit` con `space_left` de
`/etc/audit/auditd.conf` en cada revisión y envía como máximo un aviso al día.

## Personalizar los correos (`mail-messages.json`)

Cada aviso tiene `asunto` (una línea) y `cuerpo` (texto, o lista de líneas). Se pueden usar estos campos entre llaves:
`{host}` y `{fecha}` en todos, y además: `fuera_de_horario` {n} {lineas}; `resumen_diario` {informe}; `revision_diaria` {detalle};
`error_configuracion` {errores}; `poco_espacio` {libre} {limite} {carpeta}; `cert_vence` {estado} {dias} {vence}; `claves_vencen` {lista};
`prueba_correo` y `pie` ninguno extra. Para escribir una llave literal: `{{` y `}}`. Un mensaje que falte usa el texto original;
un archivo mal escrito (campo desconocido, JSON roto) no detiene los avisos: se usa la última versión válida y llega un aviso de error.
Probar: `sudo wv-access test-mail`. Los correos ya encolados conservan el texto con el que se crearon.
