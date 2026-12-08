# Watchtower Vault: acceso a la VPN desde internet (teletrabajo)

Esta guía es para quien administra el servidor ya instalado. Sirve para que las personas con acceso remoto (VPN) se conecten desde su casa o desde el celular, y no solo desde la oficina.

Es **opcional y viene apagado**. Apagado, el servidor solo acepta la VPN desde la red local. Encenderlo no cambia nada más: SSH, el panel web y Samba siguen cerrados a internet. Desde afuera, quien entra por la VPN solo llega a las carpetas compartidas.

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

En el menú, la misma pantalla trae **Actualizar ahora el DNS**, **Apagar** y **Ver estado completo**. Con comandos:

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

### Si prefiere su propio script de actualización

El tipo de actualizador **ninguno** (por defecto) no llama a nada: úselo si ya tiene su propio script (por ejemplo el de otro proveedor de DNS). Dónde ponerlo:

- una tarea **cron** en `/etc/cron.d/` (un archivo con la hora y el comando), o
- un **servicio y un temporizador** de systemd en `/etc/systemd/system/`.

Lo que se ponga ahí, la revisión de integridad (AIDE) y la auditoría lo detectan como cualquier otro cambio del sistema: aparecerá como diferencia pendiente en `sudo wv-vpn check`. Es lo esperado. Una persona administradora la revisa y la acepta (`sudo wv-aide review`, luego `sudo wv-aide accept`; ver `GUIA-AIDE.md`). El script debe correr como `root` solo si lo necesita, y no debe guardar la clave en un lugar legible por otros usuarios.

## Probar

1. **Desde afuera de la red local** (celular con datos móviles, no con el wifi de la oficina): importar el perfil `.ovpn` en el cliente OpenVPN, escribir usuario, clave y el código de 6 dígitos, y abrir `\\10.8.0.1\NOMBRE_DE_LA_CARPETA`. Funcionó con OpenVPN Connect en Android con el perfil tal como lo entrega el servidor.
2. **Desde adentro de la oficina**, usando el nombre de dominio, funciona solo si el router permite que un equipo de la red se conecte a la IP pública propia (*hairpin NAT* o *loopback*). Con el router de la prueba funcionó. Si no funciona, no es una falla del servidor: pruebe desde afuera.
3. En el servidor: `sudo journalctl -u openvpn-server@server -n 20` muestra la conexión y la IP pública desde la que llegó.

## Qué cuidar

- Con el puerto abierto a internet, **Fail2ban** vigila los intentos fallidos de la VPN (la cárcel `wv-openvpn`): tras 4 intentos fallidos de usuario, clave o código, bloquea esa IP **en todos los puertos durante 1 hora**. El servidor ve la IP pública real de quien se conecta. Cada persona, además, necesita su perfil, su clave y su código de 6 dígitos. Para ver o levantar un bloqueo: `sudo fail2ban-client status wv-openvpn` y `sudo fail2ban-client set wv-openvpn unbanip IP`.
- Quien se conecta **desde dentro de la oficina usando el nombre de dominio** llega al servidor con la IP pública de la oficina, no con la suya. Si varias personas se equivocan 4 veces seguidas en ese camino, esa IP queda bloqueada 1 hora y esas conexiones no entran hasta que pase el tiempo o se levante con `unbanip`. Las personas que están fuera no se afectan.
- **Entregue los perfiles solo a quien tenga acceso remoto.** El resto trabaja desde la oficina.
- Si apaga el acceso (`desactivar`), los perfiles vuelven a la IP local y desde afuera ya no se conecta nadie.
- Cada costo aparte (IP fija o dominio) es de la empresa, no del servidor; con FreeDNS gratuito no hay costo, pero el dominio es compartido y puede caducar si no se confirma cada cierto tiempo.
