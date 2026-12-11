# Watchtower Vault: acceso a la VPN desde internet (teletrabajo)

Esta guía es para quien administra el servidor ya instalado. Sirve para que las personas con acceso remoto (VPN) se conecten desde su casa o desde el celular, y no solo desde la oficina.

Es **opcional y viene apagado**. Apagado, el servidor solo acepta la VPN desde la red local. Encenderlo no cambia nada más: SSH, el panel web y Samba siguen cerrados a internet. Desde afuera, quien entra por la VPN solo llega a las carpetas compartidas.

## Orden recomendado

Si el servidor va a atender a personas desde internet, **configure este acceso antes de crear las cuentas VPN**. Así cada perfil `.ovpn` nace con la dirección pública y se entrega una sola vez. Si se crean cuentas primero, sus perfiles llevan la IP local y no funcionan desde afuera hasta que se regeneren y se vuelvan a entregar (ver «Encender»).

## Qué hace falta antes

1. **Una dirección que no cambie.** Hay dos formas:
   - **IP pública fija** (la da el proveedor de internet, normalmente con un costo extra). No necesita nada más.
   - **Un nombre de dominio** (por ejemplo uno gratuito de FreeDNS). Como la IP de una casa u oficina suele cambiar, algo debe avisarle al DNS la IP nueva cada vez. Eso se llama *actualizador* y se explica abajo.
2. **Abrir un puerto en el router:** reenviar **UDP 1194** hacia la IP del servidor. Solo ese puerto y solo UDP. Cada router lo llama distinto (*port forwarding*, *servidor virtual*, *NAT*).
3. **Que el servidor tenga IP fija en la red local** (la guía de instalación la deja así). Si cambia, el reenvío del router deja de apuntar al lugar correcto; el cambio guiado de IP (`wv-setip`) ya vuelve a dejar los perfiles al día.

## Encender

Desde la app: `sudo wv-app` → **Servidor** → **Acceso desde internet** → **Activar**. Pide la dirección y, si usa dominio, la URL de actualización; muestra qué va a hacer y pide confirmar. Lo mismo, con comandos:

Con IP fija, sin actualizador:

```
sudo wv-internet activar 203.0.113.10
```

Con nombre de dominio y el actualizador de FreeDNS (la URL de actualización la entrega FreeDNS y **lleva una clave**; trátela como una contraseña):

```
sudo wv-internet activar mi-empresa.ejemplo.com 'https://sync.afraid.org/u/CLAVE/'
```

Qué hace el comando, y nada más:
- abre `1194/udp` desde cualquier origen en el cortafuegos (la regla para la red local se mantiene);
- cambia la dirección del servidor en la plantilla de perfiles y **regenera los perfiles existentes**; los perfiles que ya se entregaron con la dirección vieja hay que volver a entregarlos;
- si hay URL, enciende un temporizador que la llama cada 5 minutos.

La dirección debe ser un nombre de dominio o una IPv4 pública. Una IP fija no se combina con una URL de actualización: el comando lo rechaza.

## Ver el estado y apagar

En el menú, la misma pantalla trae **Cambiar**, **Actualizar ahora** y **Apagar**, y muestra el estado. Con comandos:

```
sudo wv-internet estado      # si está activo, la dirección y el último aviso al DNS
sudo wv-internet desactivar  # cierra la regla y devuelve los perfiles a la IP local
```

Los ajustes viven en `/etc/wv-vpn/internet.json` (se pueden editar a mano; después se ejecuta `sudo wv-internet aplicar`). `sudo wv-vpn check` revisa que la regla, la plantilla y el temporizador coincidan con ese archivo y avisa si no.

## El actualizador

- Lo ejecuta **el propio servidor** (un temporizador de systemd, `wv-internet-ddns.timer`), cada 5 minutos y 2 minutos después de arrancar. No hay que hacer nada en otro equipo.
- Llama a la URL por HTTPS, sin seguir redirecciones. La clave de la URL no se escribe en los registros ni se pasa por la línea de comandos.
- Que FreeDNS conteste *«Address ... has not changed»* es una respuesta buena: la IP ya estaba bien.
- `sudo wv-internet estado` muestra el último intento. Para forzar uno: `sudo wv-internet actualizar`.

### Qué proveedores de DNS sirven

El actualizador no depende de un proveedor en particular. Sirve cualquiera que permita avisar la IP abriendo **una sola dirección `https` (puerto 443) que lleve la clave dentro**. No sirven los que piden usuario y contraseña aparte, cabeceras especiales o redirecciones. El nombre de dominio de la URL va en minúsculas.

| Proveedor | ¿Sirve? | URL de actualización | ¿Detecta que el aviso falló? |
|---|---|---|---|
| FreeDNS (afraid.org) | Sí | `https://sync.afraid.org/u/CLAVE/` | Sí |
| DuckDNS | Sí, con una limitación | `https://www.duckdns.org/update?domains=NOMBRE&token=CLAVE` | **No**: al fallar responde `KO` y queda registrado como correcto |
| dynv6 | Probablemente | `https://dynv6.com/api/update?hostname=NOMBRE&ipv4=auto&token=CLAVE` | Si responde con un error HTTP |
| Namecheap (dominio propio) | Sí | `https://dynamicdns.park-your-domain.com/update?host=HOST&domain=DOMINIO&password=CLAVE` | Dudoso: puede informar el error dentro de una respuesta correcta |
| deSEC | Sin confirmar | Sus ejemplos envían la clave en una cabecera | |
| No-IP, Dyn, YDNS | No | Piden usuario y contraseña aparte | |
| Cloudflare | No | Su API exige cabeceras | |

Ninguno se ha probado todavía con este servidor y los proveedores cambian sus direcciones: copie la URL que muestre el panel de su cuenta. Después de activar, ejecute `sudo wv-internet actualizar` y compruebe **en el panel del proveedor** que aparece su IP pública. Con DuckDNS y Namecheap esa comprobación es la única que asegura que el aviso funcionó.

Si su proveedor no sirve, use su propio actualizador como se explica a continuación.

### Si prefiere su propio actualizador (cron)

El tipo de actualizador **ninguno** (por defecto) no llama a nada: úselo si ya tiene su propio mecanismo, por ejemplo el de otro proveedor de DNS, o si prefiere **cron** al temporizador de systemd. Use uno u otro, nunca los dos a la vez.

La idea es la misma en cualquier proveedor: cada pocos minutos el servidor abre una URL que el proveedor entrega y que le dice «mi IP pública actual es esta». Esa URL lleva una clave, así que se guarda en un archivo que solo lee `root`, no dentro del comando de cron, donde la vería cualquiera con `ps`. Pasos generales (se hacen desde la consola del servidor con la cuenta inicial: el `sudo` de `adm-USUARIO` no permite instalar ni editar):

1. **Instalar cron**, si no está (Ubuntu Server no siempre lo trae): `sudo apt install cron`.
2. **Guardar la URL** en un archivo de configuración de curl, solo legible por `root`:

   ```
   sudo install -m 600 /dev/null /etc/wv-vpn/ddns.curl
   sudo nano /etc/wv-vpn/ddns.curl
   ```

   Dentro, una sola línea con la URL que entregó el proveedor:

   ```
   url = "https://URL-DE-ACTUALIZACION-DEL-PROVEEDOR/"
   ```

3. **Crear la tarea** en `/etc/cron.d/wv-ddns` (el nombre solo puede llevar letras, números y guiones; con un punto cron lo ignora en silencio). Una sola línea:

   ```
   */5 * * * * root curl -fsS --proto '=https' --max-time 30 -K /etc/wv-vpn/ddns.curl -o /dev/null 2>> /var/log/wv-ddns.log
   ```

   Se lee así: cada 5 minutos, como `root`, llama a la URL solo por HTTPS, espera como máximo 30 segundos, descarta la respuesta y guarda los errores en `/var/log/wv-ddns.log`. Cinco minutos es un buen equilibrio: la IP de una casa u oficina cambia pocas veces y la mayoría de los proveedores gratuitos aceptan ese ritmo.
4. **Ajustar permisos del archivo de tarea:** `sudo chmod 644 /etc/cron.d/wv-ddns` (cron lo rechaza si lo puede escribir otra persona).
5. **Comprobar:** pasados 5 minutos, `sudo grep wv-ddns /var/log/syslog` o `sudo journalctl -u cron -n 20` muestra que se ejecutó, y el panel del proveedor debe mostrar la hora de la última actualización. Para probarlo al instante, ejecute la línea `curl ...` a mano con `sudo`.
6. **Dejar el servidor apuntando al nombre de dominio:** `sudo wv-internet activar mi-empresa.ejemplo.com` (sin URL, porque el aviso lo hace cron).

Detalles que conviene saber:

- Es la **IP pública del router** la que cambia, no la del servidor. El aviso funciona aunque el servidor tenga IP fija en la red local, y el reenvío del puerto en el router sigue apuntando al mismo lugar.
- Si el servidor está apagado o sin internet, el dominio queda con la última IP conocida; al volver, el siguiente aviso lo corrige.
- Una tarea en `crontab -e` de `root` también sirve, pero `/etc/cron.d/` queda más visible y es más fácil de revisar y de respaldar.
- La clave de la URL **no debe subirse a ningún repositorio**, ni guardarse en un script suelto (por ejemplo un `.bat` o `.sh` con la URL a la vista). Si se filtró, entre al panel del proveedor y genere una nueva.

Lo que se ponga en `/etc/cron.d/` o en `/etc/wv-vpn/`, la revisión de integridad (AIDE) y la auditoría lo detectan como cualquier otro cambio del sistema: aparecerá como diferencia pendiente en `sudo wv-vpn check`. Es lo esperado. Una persona administradora la revisa y la acepta (`sudo wv-aide review`, luego `sudo wv-aide accept`; ver `GUIA-AIDE.md`).

## Probar

1. **Desde afuera de la red local** (celular con datos móviles, no con el wifi de la oficina): importar el perfil `.ovpn` en el cliente OpenVPN, escribir usuario, clave y el código de 6 dígitos, y abrir `\\10.8.0.1\NOMBRE_DE_LA_CARPETA`. Funcionó con OpenVPN Connect en Android con el perfil tal como lo entrega el servidor.
2. **Desde adentro de la oficina**, usando el nombre de dominio, funciona solo si el router permite que un equipo de la red se conecte a la IP pública propia (*hairpin NAT* o *loopback*). Con el router de la prueba funcionó. Si no funciona, no es una falla del servidor: pruebe desde afuera.
3. En el servidor: `sudo journalctl -u openvpn-server@server -n 20` muestra la conexión y la IP pública desde la que llegó.

## Qué cuidar

- Con el puerto abierto a internet, **Fail2ban** vigila los intentos fallidos de la VPN (la cárcel `wv-openvpn`): tras 4 intentos fallidos de usuario, clave o código, bloquea esa IP **en todos los puertos durante 1 hora**. El servidor ve la IP pública real de quien se conecta. Cada persona, además, necesita su perfil, su clave y su código de 6 dígitos. Para ver o levantar un bloqueo: **Servidor → Bloqueos** en la app, o `sudo wv-vpn bloqueos` y `sudo wv-vpn desbloquear IP` (ver `GUIA-APP.md`).
- Quien se conecta **desde dentro de la oficina usando el nombre de dominio** llega al servidor con la IP pública de la oficina, no con la suya. Si varias personas se equivocan 4 veces seguidas en ese camino, esa IP queda bloqueada 1 hora y esas conexiones no entran hasta que pase el tiempo o se levante con `unbanip`. Las personas que están fuera no se afectan.
- **Entregue los perfiles solo a quien tenga acceso remoto.** El resto trabaja desde la oficina.
- Si apaga el acceso (`desactivar`), los perfiles vuelven a la IP local y desde afuera ya no se conecta nadie.
- Cada costo aparte (IP fija o dominio) es de la empresa, no del servidor; con FreeDNS gratuito no hay costo, pero el dominio es compartido y puede caducar si no se confirma cada cierto tiempo.
