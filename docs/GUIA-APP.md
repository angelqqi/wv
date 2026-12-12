# Watchtower Vault: la app de administración

Es el programa con el que se administra el servidor día a día: usuarios y sus claves, áreas y carpetas, avisos de seguridad y ajustes. Se usa en una terminal, eligiendo opciones de menús; no hace falta saber comandos. Para instalar el servidor, ver [la guía de instalación](GUIA-INSTALACION.md).

Las imágenes muestran datos de ejemplo.

1. [Abrirla y moverse](#abrirla-y-moverse)
2. [Inicio](#inicio)
3. [Usuarios](#usuarios)
4. [Áreas y carpetas](#áreas-y-carpetas)
5. [Vigilancia](#vigilancia)
6. [Servidor](#servidor): los diez ajustes
7. [Qué cambios reinician un servicio](#qué-cambios-reinician-un-servicio)
8. [Si algo falla](#si-algo-falla)

## Abrirla y moverse

1. Entrar al servidor por SSH como administrador (`adm-USUARIO`) desde la red local, o en la consola.
2. Ejecutar `sudo wv-app` y escribir la clave de `adm-USUARIO` (no la de la VPN).

| Tecla | Qué hace |
|---|---|
| Flechas | moverse por un menú |
| Enter | elegir |
| Esc o Ctrl+C | volver un paso sin cambiar nada |
| Ctrl+C mientras dice «Leyendo…» | cancelar la consulta y volver a Inicio |
| F5 o Ctrl+R | volver a leer los datos del servidor |
| Escribir | filtrar la lista de usuarios por nombre o área |

Para salir, elija **Salir** en Inicio. Si pasan **10 minutos** sin tocar nada, avisa un minuto antes y se cierra. Solo puede haber una app abierta a la vez: si otro administrador la tiene, lo indica (ver [«La app ya está abierta»](#si-algo-falla)). La opción **Ayuda** resume las teclas.

![Ayuda](img/app/ayuda.png)

**Colores:** verde crea o confirma, amarillo pide cuidado, rojo borra o es delicado. La opción elegida se marca con `»`.

## Inicio

![Inicio](img/app/inicio.png)

Muestra cuántos usuarios hay y el cuadro **Pendiente**: cambios en archivos importantes, claves por vencer, certificado de la VPN, cuenta de instalación abierta, bloqueos y cambios de red sin confirmar. Las opciones con `→` llevan directamente a resolver cada cosa. Debajo están las secciones: **Usuarios**, **Nuevo usuario**, **Áreas y carpetas**, **Vigilancia** y **Servidor**. Si los avisos no caben, aparece **Ver todos los pendientes**.

## Usuarios

![Lista de usuarios](img/app/usuarios.png)

La lista muestra área, si tiene acceso remoto, estado y vencimiento de la clave. Escriba para filtrar y pulse Enter para abrir una ficha.

### Nuevo usuario

Pide el usuario (3 a 20 letras minúsculas o números, empieza con letra; no se pueden reutilizar nombres), el nombre completo, el correo (opcional, puede dejarse vacío) y el área. Para un área de la empresa pregunta además si podrá entrar desde fuera (lo normal es **No**).

![Elegir el área](img/app/usuario-nuevo-area.png)

![Confirmar el usuario nuevo](img/app/usuario-nuevo-confirmar.png)

### Entrega de claves, QR y perfil

![Entrega de claves](img/app/entrega-claves.png)

Las claves se muestran **una sola vez**. Opciones:

| Opción | Qué hace |
|---|---|
| Copiar clave… | La envía al portapapeles de su terminal |
| Ver código QR | Dibuja el código para el autenticador del teléfono |
| Copiar perfil VPN | Copia el archivo `.ovpn`; se pega en un archivo con esa extensión |
| Mostrar en consola | Imprime todo en la terminal normal para seleccionarlo con el ratón |
| Aceptar | Cierra la pantalla (pregunta antes) |

![Código QR de ejemplo](img/app/entrega-qr.png)

TI genera las claves y las entrega:

- **Preferido, en persona:** el usuario escanea el QR frente a TI, recibe sus claves y se copia el perfil a su equipo.
- **A distancia, por canales separados:** el perfil por el correo de la empresa, las claves por teléfono y el QR en una videollamada.
- **Nunca todo en un mismo mensaje:** con el perfil, la clave y el QR se obtiene el acceso completo.

La clave de la VPN vence al año; la fecha aparece en la lista.

### La ficha de un usuario

![Ficha de un usuario](img/app/usuario-ficha.png)

| Opción | Qué hace |
|---|---|
| Nueva clave de carpetas | Clave nueva para las carpetas compartidas; la anterior deja de servir |
| Nueva clave VPN | Clave VPN nueva |
| Nuevo QR | Código nuevo para el teléfono; el anterior deja de servir |
| Perfil VPN | Vuelve a entregar el archivo `.ovpn` (no cambia llaves) |
| Dar acceso remoto | Para quien no tiene VPN; entrega clave, QR y perfil |
| Editar datos | Nombre y correo (borrar el correo lo quita) |
| Cambiar de área | Cambia las carpetas a las que tiene acceso |
| Crear cuenta de administración | Solo área `sistemas` |
| **Zona delicada** | |
| Quitar acceso remoto | Deja de entrar desde fuera (no disponible para `sistemas` ni `direccion`, que lo tienen siempre) |
| Renovar perfil VPN | Revoca el perfil actual y crea otro: úselo si se perdió un equipo |
| Dar de baja | No puede entrar; sus archivos se conservan y se puede revertir |
| Eliminar usuario | Borra la cuenta; sus archivos pasan al archivo. Pide escribir el nombre |

![Editar datos](img/app/usuario-editar.png)

![Cambiar de área](img/app/usuario-area.png)

![Eliminar un usuario](img/app/usuario-eliminar.png)

Un usuario dado de baja solo ofrece **Devolver acceso** y **Eliminar usuario**:

![Usuario sin acceso](img/app/ficha-sin-acceso.png)

### Cuenta de administración

Solo los usuarios del área `sistemas` con acceso remoto pueden tener una cuenta `adm-USUARIO` (SSH con llave, `sudo` y panel web).

![Ficha de un usuario de sistemas](img/app/ficha-sistemas.png)

**Crear cuenta de administración** pide la llave pública SSH (la línea que empieza con `ssh-ed25519`; ver [cómo crearla](GUIA-INSTALACION.md#51-crear-la-llave-en-el-pc-del-administrador)):

![Pegar la llave pública](img/app/admin-llave.png)

![Confirmar la cuenta de administración](img/app/admin-confirmar.png)

![Clave de administración](img/app/admin-clave.png)

Con la cuenta creada, la ficha muestra cuándo vence su clave y ofrece:

![Ficha con cuenta de administración](img/app/ficha-con-admin.png)

- **Nueva clave de administración:** para quien la olvidó, la dejó vencer o la tiene bloqueada. La propia se cambia con `passwd`.
- **Eliminar la cuenta de administración:** pide escribir `adm-USUARIO`. Si es la última, lo advierte y pide una segunda confirmación: solo quedaría la consola.

## Áreas y carpetas

![Áreas](img/app/areas.png)

Cada usuario pertenece a un área y esa área decide su carpeta. La lista muestra cuántos usuarios tiene cada área y qué otros grupos entran. Más detalle en [la guía de áreas y carpetas](GUIA-AREAS-Y-CARPETAS.md).

| Opción | Qué hace |
|---|---|
| Nueva área | Pide el nombre; al principio solo entra su propio grupo |
| Permisos de carpetas | Quién más entra a una carpeta y si solo ve o edita |
| Reponer carpetas | Rehace carpetas y permisos según la configuración. No borra archivos |
| Elegir un área | Ver sus usuarios, cambiar permisos o **Eliminar área** (archiva sus archivos; antes hay que mover a sus usuarios) |

![Ficha de un área](img/app/area-ficha.png)

![Nueva área](img/app/area-nueva.png)

### Permisos de carpetas

Elija la carpeta y verá un grupo por fila. Al elegir uno, escoja **Sin acceso**, **Solo ver** o **Edita**. Los cambios quedan marcados con `*` y no se aplican hasta elegir **Aplicar los cambios**.

![Tabla de permisos](img/app/permisos.png)

![Elegir el nivel de acceso](img/app/permisos-nivel.png)

![Confirmar los permisos](img/app/permisos-confirmar.png)

## Vigilancia

![Vigilancia](img/app/vigilancia.png)

| Opción | Qué hace |
|---|---|
| Revisar y aprobar los cambios | Compara, muestra qué cambió y, si lo reconoce, renueva la «foto» del servidor |
| Comparar ahora | Informe completo, sin aprobar nada |
| Ver accesos | Quién entró y cuándo |
| ¿Qué es esto? | Explica la comparación de archivos |

![Aprobar cambios](img/app/revisar.png)

Apruebe solo lo que hizo usted o su equipo. Si no reconoce un cambio, no lo apruebe y revise [la guía de integridad](GUIA-AIDE.md).

**Ver accesos** ofrece hoy, 7 días, 30 días, fuera de horario o de un usuario. El `*` marca accesos fuera de horario.

![Informe de accesos](img/app/accesos-menu.png)

![Accesos de 7 días](img/app/accesos.png)

## Servidor

![Lista de ajustes](img/app/servidor.png)

La lista muestra el estado de cada ajuste. Dentro de cada uno, **Cómo funciona** lo explica.

### 1. Acceso desde internet

![Acceso desde internet](img/app/internet.png)

Apagado (como viene), la VPN solo se usa desde la oficina. **Activar** pide un dominio o IP pública y, con dominio, la URL que actualiza el DNS. Antes hay que reenviar el puerto UDP 1194 en el router: ver [la guía](GUIA-ACCESO-INTERNET.md). Encendido, ofrece **Cambiar**, **Actualizar ahora** y **Apagar**.

![Activar el acceso](img/app/internet-activar.png)

### 2. Correo de avisos

![Correo de avisos](img/app/correo.png)

| Opción | Qué hace |
|---|---|
| Configurar | Encender o apagar; Gmail u otro servidor SMTP (puerto 587 STARTTLS o 465 SSL/TLS); cuenta que envía y destinatarios |
| Contraseña | La guarda en el servidor. En Gmail es una «contraseña de aplicación» |
| Enviar prueba | Comprueba que llega |

![Configurar el correo](img/app/correo-configurar.png)

Las cuentas personales de Outlook.com ya no aceptan contraseña por SMTP.

### 3. Horario y feriados

![Horario y feriados](img/app/horario.png)

Los accesos fuera del horario se avisan por correo y salen marcados. **Cambiar horario** (desde, hasta y días), **Agregar feriado** y **Quitar feriado**.

### 4. Certificado de la VPN

![Certificado](img/app/certificado.png)

El certificado vence. Se renueva sin cortar a nadie: **Preparar certificado nuevo**, entregar a cada usuario su perfil (ficha → Perfil VPN), **Marcar entregado** y **Cambiar ahora**.

![Certificado preparado](img/app/certificado-preparado.png)

Mientras no se cierre, se puede **Deshacer el cambio**; **Cerrar el cambio** lo vuelve definitivo. Ver [la guía](GUIA-RENOVAR-CERTIFICADO-VPN.md).

### 5. Red del servidor

![Red](img/app/red.png)

**Cambiar la red** pide dirección con máscara, router, DNS y PC de administración. Muestra qué cambiará y exige escribir `CAMBIAR RED`:

![Confirmar el cambio de red](img/app/red-confirmar.png)

Después hay **5 minutos** para abrir una conexión nueva a la dirección nueva, entrar a este panel y elegir **Confirmar el cambio**. Si no, vuelve la red anterior. Los perfiles ya entregados apuntan a la dirección vieja: vuelva a entregarlos (ficha → **Perfil VPN**).

### 6. Plazos de vencimiento

![Plazos](img/app/plazos.png)

Cuántos días dura una clave, con cuánta anticipación se avisa y cuánto durará el próximo certificado.

### 7. Bloqueos

![Bloqueos](img/app/bloqueos.png)

Una **IP** queda bloqueada **1 hora** tras 4 intentos fallidos en la VPN o el panel web (3 en SSH). Una **cuenta de administración**, **15 minutos** tras 3 claves erróneas. Se levantan solos; para hacerlo antes, **Desbloquear** y elegir la fila:

![Elegir qué desbloquear](img/app/bloqueos-elegir.png)

- Antes de desbloquear una IP, compruebe que es de alguien conocido.
- Si la bloqueada es la suya, no podrá entrar: debe hacerlo otro administrador o esperar.
- Si alguien olvidó su clave de administración, use **Nueva clave de administración** en su ficha.

Con comandos: `sudo wv-vpn bloqueos` y `sudo wv-vpn desbloquear IP` (o el usuario). También se listan y quitan los bloqueos que quedaron en el cortafuegos aunque Fail2ban se haya reiniciado.

### 8. Integridad de archivos

![Integridad](img/app/integridad.png)

Elige qué se compara con la «foto». Después de cambiarlo hay que aprobar una foto nueva en **Vigilancia**.

| Opción | Qué hace |
|---|---|
| Activar o apagar un grupo | Incluir o sacar un conjunto de archivos |
| Ver rutas / Agregar ruta / Quitar ruta | Los archivos de cada grupo |
| Exclusiones | Rutas que no se comparan |
| Hora y comparación | Hora diaria, margen y si se muestra en Inicio |
| Historial | Quién actualizó la foto |

![Grupos vigilados](img/app/integridad-grupos.png)

![Cómo funciona](img/app/integridad-ayuda.png)

### 9. Puntos de restauración

![Puntos de restauración](img/app/restaurar.png)

Una copia de la configuración del servidor (no de los archivos de los usuarios). **Crear punto** antes de un cambio delicado; **Restaurar** exige escribir `RESTAURAR` y antes guarda otro punto; **Quitar** borra una copia; **Historial** dice quién hizo qué. Ver [la guía](GUIA-RESTAURAR.md).

![Confirmar la restauración](img/app/restaurar-confirmar.png)

### 10. Instalación

![Instalación](img/app/instalacion.png)

Muestra las etapas del instalador. Si la cuenta de instalación sigue abierta, ofrece **Cerrar la cuenta de instalación** (escribir `CERRAR`; ver [la guía](GUIA-INSTALACION.md#cerrar-la-cuenta-de-instalación-no-se-puede-omitir)).

![Cerrar la cuenta](img/app/cerrar-cuenta.png)

## Qué cambios reinician un servicio

Antes de cualquiera de estos cambios la app avisa y espera confirmación. Conviene hacerlos en un horario tranquilo.

| Cambio | Qué se reinicia | Qué se nota |
|---|---|---|
| Crear o eliminar un área, cambiar permisos, reponer carpetas | Samba | Se desconectan los archivos abiertos (una vez por carpeta cambiada) |
| Cambiar la red, también si se deshace sola | Samba | Lo mismo, además del cambio de dirección |
| Cambiar o deshacer el certificado | OpenVPN | Las sesiones VPN se cortan unos segundos |
| Crear o eliminar una cuenta de administración | Webmin | El panel web no responde unos segundos |
| Restaurar un punto | Samba, OpenVPN y Webmin | Archivos, VPN y panel unos segundos |
| Cerrar la cuenta de instalación | Webmin | El panel web no responde unos segundos |

Los demás cambios no cortan nada.

## Cómo protege la app

- Cada cambio pide confirmación y lo delicado exige escribir una palabra.
- Si una herramienta se niega (por ejemplo, dejaría al servidor sin administradores), muestra el motivo y solo sigue con una segunda confirmación.
- Todo cambio queda en `/var/log/wv-vpn.log` (quién, cuándo y qué), sin claves.

## Si algo falla

- El mensaje de error viene en español y casi siempre dice qué corregir.
- «La app no está instalada»: ejecutar desde la consola `sudo wv-install --etapa 08` (necesita internet).
- «La app ya está abierta por …»: otro administrador la tiene abierta, o quedó abierta en una terminal que nadie usa (se cierra sola a los 10 minutos). Si hace falta cerrarla ya, ejecutar `sudo wv-app --forzar`: muestra quién la tiene y pide confirmar. Si esa sesión está aplicando un cambio o mostrando claves que no se pueden volver a ver, espera a que termine (Ctrl+C cancela la espera sin cerrar nada); si no, la cierra y abre la suya. Un cambio nunca se corta.
- Si se pierde la conexión mientras se cambiaba algo, el cambio termina igual; al volver a entrar se ve el resultado.
- Caracteres rotos en la pantalla: usar una terminal con UTF-8.
- Un error inesperado no cierra la app; indica el archivo donde dejó el detalle.

La app está en `/opt/watchtower/app`; no hace falta respaldarla.
