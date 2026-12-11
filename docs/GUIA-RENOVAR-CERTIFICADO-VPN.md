# Watchtower Vault: renovar el certificado del servidor VPN

Esta guía es para quien administra el servidor ya instalado. El servidor VPN se identifica ante cada celular o computador con un **certificado**. Ese certificado **vence** (el que crea el instalador dura 825 días, unos dos años y tres meses). Si vence, **nadie puede conectarse** hasta renovarlo. La renovación se hace antes, y esta guía explica cómo hacerla sin cortar a nadie.

## Por qué hay que entregar perfiles nuevos

Cada perfil VPN (el archivo `.ovpn` de cada persona) lleva grabada la **huella** del certificado del servidor. Es una forma de decirle al cliente: «solo confíe en un servidor con esta huella». Por eso, cuando el certificado cambia, los perfiles viejos dejan de servir.

Para no cortar a nadie, la renovación se hace en dos tiempos:

1. **Preparar** un certificado nuevo. El servidor sigue usando el actual. Los perfiles se regeneran con **las dos huellas** (la actual y la nueva) y se entregan de nuevo. Un perfil con las dos huellas funciona antes y después del cambio.
2. **Cambiar** el servidor al certificado nuevo, cuando todos ya tienen su perfil nuevo.

## Antes de empezar

- **Versión del cliente OpenVPN: 2.6 o superior.** Un perfil con dos huellas solo lo entienden los clientes de esa versión en adelante. Con un cliente más antiguo, esa persona no podría conectarse. Revise la versión en los equipos y celulares antes de preparar nada.
- Esta forma de renovar se probó con un cliente Linux (OpenVPN 2.6.14) y con el servidor del proyecto. **No se ha probado todavía** con clientes Windows ni con celulares: haga primero la prueba con una sola persona y un solo equipo de cada tipo.
- Hágalo en un horario tranquilo: el cambio reinicia OpenVPN y las sesiones abiertas se cortan unos segundos.

## Cuándo avisa el sistema

- `sudo wv-vpn check` muestra una nota cuando faltan **90 días o menos** (el plazo se puede cambiar, ver más abajo).
- Si están activados los avisos por correo, llega un correo al día con el asunto «Certificado de la VPN: por vencer» a la lista de destinatarios. El texto de ese correo se puede personalizar (ver `configs/access/README.md`, archivo `mail-messages.json`).
- Si ya venció, `check` lo marca como problema y el correo dice «vencido».

Para ver el estado en cualquier momento: `sudo wv-vpn cert estado`, o la app: `sudo wv-app` → **Servidor** → **Certificado de la VPN**.

## Renovar sin cortar a nadie

En la app, **Servidor** → **Certificado de la VPN** hace todos estos pasos y muestra solo los que corresponden a cada momento. Los comandos equivalentes:

### 1. Preparar el certificado nuevo

```
sudo wv-vpn cert preparar
```

Crea el certificado nuevo (con la misma clase de llave que el actual), lo deja guardado en el servidor y **regenera todos los perfiles** con las dos huellas en `/root/wv-vpn-out`. El servidor sigue con el certificado de siempre: nadie pierde la conexión.

### 2. Entregar los perfiles nuevos

Entregue a cada persona su perfil nuevo por el mismo medio con que recibió el primero. Cuando ya lo tiene, márquelo:

```
sudo wv-vpn cert entregado ana beto
```

El servidor **no puede saber** si alguien instaló el perfil, por eso la marca la pone usted. Solo se aceptan personas con VPN activa. `sudo wv-vpn cert estado` dice cuántas faltan y quiénes (`entregados=1/2`, `pendientes=beto`). Cuando no falta nadie, el estado pasa a `siguiente=listo`.

Si cambia de idea: `sudo wv-vpn cert descartar` borra el certificado preparado y deja los perfiles como estaban.

### 3. Cambiar el servidor

```
sudo wv-vpn cert cambiar
```

Pide escribir la palabra `CAMBIAR` para confirmar. Si todavía falta alguien por recibir su perfil, **se niega** y dice quién. El programa:

1. guarda una copia del certificado y la llave que están en uso;
2. pone el nuevo y reinicia OpenVPN (las sesiones se cortan unos segundos);
3. comprueba que OpenVPN quedó activo y que presenta la huella nueva;
4. si algo falla en 2 o 3, **vuelve solo al certificado anterior** y lo dice.

Al terminar recuerda revisar la integridad: `sudo wv-aide review` y, si los cambios son estos, `sudo wv-aide accept`.

Pruebe de inmediato desde un equipo con su perfil nuevo.

### 4. Deshacer o cerrar

Con el cambio hecho, el servidor conserva el certificado anterior y los perfiles siguen aceptando ambas huellas.

- Si algo anda mal: `sudo wv-vpn cert deshacer` (pide escribir `DESHACER`) vuelve al certificado anterior y a los perfiles con la huella antigua.
- Si todo funciona (déjelo unos días): `sudo wv-vpn cert cerrar`. Quita la huella vieja de los perfiles y **borra la copia de la llave anterior**: desde ese momento ya no se puede deshacer.

## Plan B: ya venció, o no alcanzó a preparar

Si el certificado venció, o no se pudo entregar todos los perfiles a tiempo, hay que renovar **cortando a quienes todavía no tienen el perfil nuevo**: no podrán conectarse hasta recibirlo, uno por uno.

1. Avise a las personas que la VPN estará fuera de servicio hasta que reciban su perfil nuevo.
2. `sudo wv-vpn cert preparar`
3. `sudo wv-vpn cert cambiar --force` (escriba `CAMBIAR`). `--force` es lo que permite cambiar con personas pendientes.
4. Entregue los perfiles, una persona a la vez, y pruebe cada uno.

Mientras tanto, la administración **no depende de la VPN**: las personas administradoras siguen entrando por SSH desde la red local y por la consola de la máquina. Si no es posible usar ninguna de las dos, la última salida es la consola de la máquina.

## Cambiar los plazos

Los plazos viven en `/etc/wv-vpn/cert.json`:

| Dato | Qué es | Valor inicial | Se admite |
|---|---|---|---|
| `validity_days` | Días de vigencia del **próximo** certificado | 825 | 365 a 825 |
| `warn_days` | Días antes del vencimiento en que se avisa | 90 | 30 a 180 |

Edite el archivo desde la consola del servidor, con la cuenta inicial (`sudo nano /etc/wv-vpn/cert.json`) y compruebe con `sudo wv-cert-policy`: muestra los dos valores o explica qué corregir. Un archivo mal escrito no detiene el sistema: `wv-vpn check` lo marca como problema.

## Qué esperar en el registro y en la integridad

- Cada paso queda en el registro de `wv-vpn`.
- Las carpetas `/etc/openvpn/server/next` y `previous` existen solo mientras dura la renovación. `wv-aide` las verá aparecer y desaparecer: es normal; revise y acepte cuando termine.
- La llave del certificado nuevo está en el servidor con permiso solo para root, igual que la actual.
