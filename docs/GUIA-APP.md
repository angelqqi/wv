# Watchtower Vault: la app de administración

Es el programa con el que se administra el servidor día a día: personas y sus claves, áreas y carpetas, avisos de seguridad y ajustes del servidor. Se usa en una terminal; no hace falta saber comandos.

## Abrirla

1. Entrar al servidor por SSH como administrador (`adm-USUARIO`), desde la red local, o en la consola del servidor.
2. Ejecutar:

   ```bash
   sudo wv-app
   ```

3. Pide la clave de `adm-USUARIO` (la de administración, no la de la VPN).

La terminal debe medir al menos **80 columnas por 24 filas**; si es más pequeña, la app lo avisa y no abre. Se maneja con el teclado (Tab, flechas, Enter, Esc) y también con el **ratón**: clic en botones y filas. Las **claves** que se muestran una sola vez aparecen en una caja de texto ya seleccionada: pulse **Copiar** (la envía al portapapeles de su terminal) o `Ctrl+C` con la caja enfocada. Si su terminal no admite ese portapapeles, use «Mostrar en consola» y copie desde allí. Para copiar otro texto de la pantalla con el ratón, mantenga **Mayús** mientras selecciona. Si su terminal no transmite el ratón por SSH y prefiere la selección normal, abra la app con `sudo wv-app --sin-raton`. Para salir, tecla `q`. Si pasan **10 minutos sin tocar nada**, se cierra sola; un minuto antes avisa, y pulsar cualquier tecla la mantiene abierta. Desde 100 columnas, Usuarios, Áreas y Servidor muestran la lista y el detalle lado a lado; en una terminal más estrecha el detalle ocupa la pantalla y `Esc` vuelve a la lista.

## Las cinco secciones

| Tecla | Sección | Para qué sirve |
|---|---|---|
| 1 | Inicio | Lo que está pendiente (claves por vencer, cambios en archivos, cuenta de instalación abierta, red sin confirmar), cada cosa con su botón |
| 2 | Usuarios | Lista con búsqueda (`/`). Alta de una persona, su ficha, acceso remoto, claves, cambio de área, eliminación y, para el área `sistemas`, su cuenta de administración (`adm-…`) |
| 3 | Áreas y carpetas | Crear áreas, decidir si Dirección lee su carpeta, eliminar un área (sus archivos se archivan, no se borran) |
| 4 | Vigilancia | Cambios en archivos importantes (Comparar ahora, revisar y aprobar) y quién entró y cuándo. Inicio muestra lo que encontró la última comparación (la diaria de la madrugada o la de Comparar ahora) |
| 5 | Servidor | Acceso desde internet, correo de avisos, horario y feriados, certificado de la VPN, red, plazos de vencimiento, bloqueos (ver y levantar los de IP y cuentas de administración), integridad de archivos, puntos de restauración (crear, restaurar, quitar y ver el historial; ver `GUIA-RESTAURAR.md`) e instalación |

En la ficha de una persona con acceso remoto, **Perfil VPN** muestra su archivo `.ovpn` con dos botones: **Copiar perfil** (lo envía al portapapeles de la terminal) y **Mostrar en consola** (lo imprime para seleccionarlo con el ratón). El mismo botón aparece al crear a la persona, al darle acceso remoto y al renovar su llave. Se pega en un archivo con extensión `.ovpn`. Si no se tiene la app: `sudo wv-vpn profile USUARIO --print` imprime el mismo perfil, y a mano se arma con `cat` (ver el informe técnico, 7.4).

Teclas útiles: `Tab` pasa al botón siguiente, `Enter` lo pulsa, `Esc` vuelve un paso (también dentro de cada ajuste de Servidor), `Ctrl+P` abre la paleta para ir a cualquier pantalla o usuario escribiendo su nombre, `?` muestra la ayuda. En la ficha de una persona, las acciones delicadas (quitar el acceso remoto o el acceso, renovar el perfil VPN, eliminar al usuario y eliminar su cuenta de administración) están dentro de **Zona delicada**, que se despliega con Enter. En **Servidor**, la lista de la izquierda muestra el estado de cada ajuste; los textos largos de explicación van plegados en «Cómo funciona».

## Cuenta de administración

Solo las personas del área `sistemas` con acceso remoto pueden tener una cuenta `adm-USUARIO` (sudo, entrada por SSH y panel web). Se maneja desde la ficha de la persona:

- **Crear cuenta de administración:** pide la llave pública SSH de la persona (una línea que empieza con `ssh-ed25519`) y muestra una sola vez la clave de administración.
- **Nueva clave de administración:** para quien la olvidó, la dejó vencer o la tiene bloqueada. No sirve para cambiar la propia: eso se hace con `passwd`.
- **Eliminar la cuenta:** pide escribir `adm-USUARIO`. Si es la última, la app lo avisa y exige una segunda confirmación: el servidor quedaría sin administradores y solo serviría la consola.

## Cómo protege la app

- **Cada cambio pide confirmación.** Lo delicado exige escribir una palabra: el nombre de la persona al eliminarla, `CAMBIAR RED` al cambiar la red, `CAMBIAR` o `DESHACER` en el certificado, `CERRAR` al cerrar la cuenta de instalación, el nombre `adm-…` al eliminar una cuenta de administración.
- **Las protecciones del servidor no se saltan solas.** Si una herramienta se niega (por ejemplo, porque dejaría al servidor sin administradores), la app explica el motivo y solo ofrece continuar con una segunda confirmación.
- **Las claves y los códigos QR se muestran una sola vez**, en pantalla completa. Si se pierden, se crea una clave nueva.
- **Todo cambio queda registrado** en `/var/log/wv-vpn.log` (quién, cuándo y qué), sin claves.
- **El cambio de red se deshace solo** si no se confirma a tiempo desde una conexión nueva.

## Si algo falla

- Un error de la app muestra el mensaje de la herramienta, en español. Casi siempre dice qué corregir.
- `sudo wv-app` responde que la app no está instalada: ejecutar `sudo wv-install --etapa 08`. Esa etapa necesita internet para descargar Textual (con versión y huella fijas); si falla, repetirla cuando haya conexión.
- Una ventana que se corta por pérdida de conexión: lo que se estaba cambiando termina igual; al volver a entrar, la sección correspondiente muestra el resultado.
- Pantalla con caracteres rotos: usar una terminal con UTF-8.

## Dónde queda instalada

| Qué | Dónde |
|---|---|
| Código de la app | `/opt/watchtower/app` (solo root puede escribir; la integridad la vigila AIDE) |
| Textual y sus dependencias | `/opt/watchtower/app/venv`, con versiones fijas |
| Acceso directo | `/usr/local/sbin/wv-app` |

No hace falta respaldar nada de esto: se reinstala con `sudo wv-install --etapa 08`.

## Bloqueos: levantar el de una IP o de una cuenta de administración

Cuando alguien falla la clave varias veces, el servidor se protege solo:

- **Una dirección IP** queda bloqueada **1 hora** (Fail2ban) tras 4 intentos fallidos en la VPN o el panel web, o 3 en SSH.
- **Una cuenta de administración** (`adm-…`) queda bloqueada **15 minutos** tras 3 claves erróneas, para SSH, `sudo` y el panel web.

Ambos se levantan solos al cumplirse el plazo. Si hay que levantarlos antes (por ejemplo, una persona que se equivocó al escribir y necesita entrar ya): **Servidor → Bloqueos**, elegir la fila y **Desbloquear**. La pantalla lista las direcciones y cuentas bloqueadas en ese momento; pide confirmación y deja registro. Antes de desbloquear una IP, compruebe que es de alguien conocido: si era un ataque, volverá a bloquearse al fallar de nuevo.

Con comandos, lo mismo:

```
sudo wv-vpn bloqueos                  # lista las IP y cuentas bloqueadas
sudo wv-vpn desbloquear 203.0.113.7   # levanta el bloqueo de una IP (en todas sus jaulas)
sudo wv-vpn desbloquear ana           # levanta el bloqueo de adm-ana
```

Dos casos que la app no puede resolver por sí sola:

- **Si la IP bloqueada es la suya**, no podrá entrar al servidor para levantarla. Otra persona administradora, desde otra IP, puede hacerlo; si no hay otra, espere la hora.
- **Si una persona olvidó su clave** de administración, desbloquear no basta: en su ficha use **Nueva clave de administración**, que además levanta el bloqueo.
