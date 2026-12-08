# Watchtower Vault — Glosario técnico

Definiciones breves de los términos, protocolos, programas y conceptos usados en el proyecto, para el informe final.

**Cómo mantenerlo:** agrega cada término nuevo en su categoría, en orden alfabético, con el formato `**Término** — definición. *(Dónde se usa en el proyecto.)*`. Fecha de la última actualización: 2026-12-04.

## Índice

1. [Normas y marcos](#1-normas-y-marcos)
2. [Sistema y entorno](#2-sistema-y-entorno)
3. [Red y firewall](#3-red-y-firewall)
4. [Acceso remoto y SSH](#4-acceso-remoto-y-ssh)
5. [Samba y permisos](#5-samba-y-permisos)
6. [VPN](#6-vpn)
7. [Autenticación y contraseñas](#7-autenticación-y-contraseñas)
8. [Defensa y monitoreo](#8-defensa-y-monitoreo)
9. [Herramientas y programas](#9-herramientas-y-programas)
10. [Criptografía](#10-criptografía)
11. [Conceptos de gestión del proyecto](#11-conceptos-de-gestión-del-proyecto)
12. [Pendientes del proyecto](#12-pendientes-del-proyecto)

---

## 1. Normas y marcos

- **CIS (Center for Internet Security)** — organización que publica guías de configuración segura. *(Marco principal del proyecto.)*
- **CIS Benchmark** — documento con controles numerados para endurecer un sistema. *(Se usa Ubuntu Linux 26.04 LTS v1.0.0.)*
- **CIS-CAT** — herramienta oficial de CIS que audita un sistema contra su benchmark. *(Posible verificación formal al cierre.)*
- **Hardening (endurecimiento)** — reducir la superficie de ataque quitando lo innecesario y ajustando lo restante a un nivel seguro.
- **Lynis** — auditor de seguridad para Linux que entrega un puntaje de endurecimiento. *(Línea base: 62. Meta: más de 80.)*
- **Mínimo privilegio** — cada usuario o proceso recibe solo los permisos que necesita. *(Criterio de Samba y VPN.)*
- **Denegar por defecto** — todo queda prohibido salvo lo permitido de forma explícita. *(UFW.)*
- **Superficie de ataque** — conjunto de puntos por donde un atacante podría entrar. *(Se reduce al apagar NetBIOS, SSH con clave y otros.)*
- **Trazabilidad** — poder reconstruir quién hizo qué y cuándo. *(Auditoría de Samba, `wv-vpn.log`, `LOG.md`.)*

## 2. Sistema y entorno

- **Ubuntu Server 26.04.1 LTS** — sistema operativo del servidor. LTS significa soporte de largo plazo.
- **VM (máquina virtual)** — computador simulado por software. *(El servidor corre en una VM.)*
- **VMware Workstation** — programa de virtualización del host. *(Aloja la VM `aiep`.)*
- **Snapshot** — foto del estado de la VM para poder volver atrás. *(Uno por grupo, con la VM apagada.)*
- **Host** — computador físico que ejecuta la VM. *(Debian en este proyecto.)*
- **Netplan** — herramienta de Ubuntu que configura la red con archivos YAML. *(IP fija.)*
- **IP fija (estática)** — dirección que no cambia. *(192.168.1.15.)*
- **Red en puente (bridge)** — la VM aparece en la LAN como un equipo más. *(Interfaz `ens33`.)*
- **systemd** — administrador de servicios de Linux. *(Arranque, dependencias y temporizadores.)*
- **systemd-run** — lanza una tarea o un temporizador transitorio. *(Rollback automático.)*
- **Drop-in (systemd)** — archivo pequeño que modifica un servicio sin tocar el original. *(`After=openvpn-server@server.service`.)*
- **journal / journald** — registro central de eventos de systemd. *(Samba, Fail2ban y Webmin escriben ahí.)*
- **chrony** — servicio de sincronización de hora (NTP). *(Hora exacta para los registros.)*
- **NTP** — protocolo de sincronización de hora, puerto 123/udp.
- **Zona horaria** — configuración de hora local. *(America/Santiago.)*
- **apt** — gestor de paquetes de Ubuntu/Debian.
- **dpkg-divert** — desvía un archivo de un paquete para que las actualizaciones no lo sobrescriban. *(Perfil PAM `unix` sin `nullok`.)*
- **sudo** — ejecutar un comando con privilegios de administrador.
- **root** — superusuario del sistema.
- **Rollback** — deshacer un cambio automáticamente si falla. *(Temporizadores antes de tocar red, UFW o SSH.)*
- **cloud-init** — herramienta que configura el sistema en el primer arranque. *(Su `50-cloud-init.conf` compite con el de SSH.)*

## 3. Red y firewall

- **LAN** — red local. *(192.168.1.0/24.)*
- **CIDR (/24)** — notación del tamaño de una red. /24 = 256 direcciones.
- **Gateway** — equipo que conecta la LAN con otras redes. *(192.168.1.1.)*
- **DNS** — traduce nombres a direcciones IP, puerto 53. *(1.1.1.1 y 1.0.0.1.)*
- **Puerto** — número que identifica un servicio. *(22 SSH, 445 SMB, 1194 OpenVPN, 10000 Webmin.)*
- **TCP / UDP** — protocolos de transporte. TCP asegura entrega y UDP es más ligero.
- **Firewall** — filtra el tráfico según reglas.
- **UFW (Uncomplicated Firewall)** — interfaz simple del firewall de Linux. *(Entrada, salida y ruteo en deny.)*
- **Tráfico de entrada / salida / ruteo** — conexiones hacia el servidor, desde él y a través de él.
- **Egress filtering (salida denegada)** — bloquear lo que el servidor puede iniciar hacia fuera. *(Limita exfiltración y C2.)*
- **Exfiltración** — sacar datos de forma no autorizada de una red.
- **C2 (Command and Control)** — servidor con el que un equipo comprometido recibe órdenes.
- **conntrack** — seguimiento de conexiones del firewall. *(Una sesión previa a UFW no tiene estado y se congela.)*
- **Loopback (`lo`)** — interfaz interna del propio equipo (127.0.0.1).
- **tun0** — interfaz virtual del túnel VPN. *(10.8.0.1 en el servidor.)*
- **Interfaz `ens33`** — tarjeta de red virtual de la VM.

## 4. Acceso remoto y SSH

- **SSH** — acceso remoto cifrado, puerto 22.
- **Autenticación por llave pública** — se entra con un par de llaves en lugar de una clave. *(SSH solo con llave.)*
- **ed25519** — tipo de llave moderno y compacto. *(Llave del administrador.)*
- **sshd / `sshd_config`** — servidor SSH y su configuración. *(`10-hardening.conf`.)*
- **Banner** — mensaje legal previo al login. *(`banner-aviso`.)*
- **AllowUsers** — lista de usuarios que pueden entrar por SSH. *(Solo `vault`.)*
- **PermitRootLogin** — define si root puede entrar por SSH. *(no.)*
- **MaxAuthTries / MaxSessions / MaxStartups** — límites de intentos, sesiones y conexiones sin autenticar.
- **LoginGraceTime** — tiempo máximo para autenticarse. *(30 s.)*
- **ClientAliveInterval** — intervalo para detectar y cerrar sesiones muertas.
- **Cifrado AES-GCM / ChaCha20** — algoritmos de cifrado simétrico vigentes.
- **MAC / ETM** — código de integridad del mensaje. *Encrypt-then-MAC* es el modo más seguro.
- **Kex (intercambio de claves)** — cómo se acuerda la clave de sesión.
- **ML-KEM / sntrup761** — algoritmos resistentes a ordenadores cuánticos. *(`mlkem768x25519-sha256`.)*
- **Resistencia post-cuántica** — protección frente a un futuro ordenador cuántico.
- **Fuerza bruta** — probar muchas claves hasta acertar.
- **Consola VMware** — acceso directo a la VM sin red. *(Emergencia.)*

## 5. Samba y permisos

- **Samba** — implementa SMB en Linux para compartir archivos con Windows y otros.
- **SMB** — protocolo de archivos compartidos, puerto 445/tcp.
- **SMB3** — versión moderna con cifrado. *(Mínima aceptada.)*
- **SMB signing (firma)** — garantiza la integridad de los mensajes. *(mandatory.)*
- **smb encrypt** — cifrado del tráfico SMB. *(required.)*
- **NTLMv2** — método de autenticación de Windows. *(NTLMv1 y LM descartados.)*
- **NetBIOS / nmbd** — protocolo heredado de nombres y descubrimiento. *(Deshabilitado; se accede por `\\IP\recurso`.)*
- **NBT-NS spoofing** — ataque que suplanta respuestas de nombres NetBIOS.
- **Recurso compartido (share)** — carpeta publicada. *(ti, jefatura, rrhh, finanzas.)*
- **Standalone server** — Samba sin dominio. *(`server role`.)*
- **tdbsam** — base local de usuarios Samba.
- **`smbpasswd`** — define la clave Samba de un usuario.
- **`access based share enum`** — cada usuario ve solo los recursos a los que tiene acceso.
- **`full_audit`** — módulo de Samba que registra quién, qué y desde dónde.
- **VFS** — capa de módulos de Samba. *(Soporta `full_audit`.)*
- **Usuario invitado (guest)** — acceso sin cuenta. *(Deshabilitado.)*
- **Permisos Unix (modo 2770)** — propietario y grupo con todo, otros sin nada, más setgid.
- **setgid** — los archivos nuevos heredan el grupo de la carpeta.
- **ACL (lista de control de acceso)** — permisos finos por usuario o grupo. *(Jefatura con lectura en rrhh y finanzas.)*
- **ACL por defecto** — las ACL que heredan los archivos nuevos.
- **`setfacl` / `getfacl`** — comandos para definir y ver ACL.
- **nologin** — shell que impide el login interactivo. *(Usuarios de Samba y VPN.)*

## 6. VPN

- **VPN** — túnel cifrado a través de una red. *(Único acceso remoto.)*
- **Acceso desde internet (teletrabajo)** — opción, apagada por defecto, para que la VPN se pueda usar fuera de la oficina: abre el puerto 1194/udp. Ver `GUIA-ACCESO-INTERNET.md`.
- **Actualizador de DNS (DDNS)** — aviso periódico a un servicio de nombres de dominio con la IP pública actual, para que el nombre siga apuntando al servidor aunque la IP cambie.
- **Hairpin NAT (loopback)** — que el router permita a un equipo de la red local conectarse a la IP pública propia; sin él, la prueba desde dentro con el nombre de dominio no funciona.
- **OpenVPN** — software VPN de código abierto, 1194/udp.
- **TLS 1.3** — protocolo de cifrado de transporte más reciente.
- **AES-256-GCM** — cifrado simétrico fuerte con integridad.
- **tls-crypt** — cifra y autentica el handshake con una llave compartida. *(`ta.key`.)*
- **Handshake** — negociación inicial de una conexión segura.
- **Certificado autofirmado** — certificado sin CA. *(Se fija su huella en el cliente.)*
- **Huella (fingerprint)** — resumen único de un certificado. *(`peer-fingerprint`.)*
- **Renovación del certificado VPN** — cambio del certificado del servidor antes de que venza, en dos tiempos (preparar y cambiar) para que los perfiles con las dos huellas sigan funcionando. *(`wv-vpn cert`; ver `GUIA-RENOVAR-CERTIFICADO-VPN.md`.)*
- **Plantillas de correo** — textos de los avisos por correo, editables en `mail-messages.json`. *(Ver `configs/access/README.md`.)*
- **EC secp384r1** — curva elíptica del certificado del servidor.
- **CA (autoridad certificadora)** — entidad que firma certificados. *(Pospuesta; Easy-RSA.)*
- **Easy-RSA** — herramienta para crear una CA propia. *(Opcional.)*
- **PAM plugin (OpenVPN)** — valida usuario y clave con el sistema.
- **client-config-dir (ccd)** — configuración por cliente, como su IP fija.
- **ccd-exclusive** — solo conecta quien tiene archivo en `ccd`.
- **Perfil `.ovpn`** — archivo de configuración del cliente VPN.
- **`AUTH_FAILED`** — respuesta del servidor ante credenciales inválidas.
- **Pool de IP** — rango de direcciones reservado por rol. *(`roles.conf`.)*
- **Rol VPN (ti / jef / usr)** — define puertos alcanzables y rango de IP.
- **`wv-vpn`** — herramienta propia para administrar usuarios VPN. *(`scripts/wv-vpn.py`.)*
- **Anti-lockout (`--force`)** — protección contra el autobloqueo del administrador.

## 7. Autenticación y contraseñas

- **PAM** — sistema modular de autenticación de Linux.
- **`pam-auth-update`** — herramienta soportada para activar módulos PAM.
- **`/etc/pam.d/common-*`** — archivos PAM generados que usan todos los servicios.
- **pam_unix / `nullok`** — módulo de claves del sistema. `nullok` permite claves vacías y se eliminó.
- **pam_pwquality** — valida la fortaleza de una clave nueva.
- **cracklib** — diccionario para detectar claves comunes.
- **`minlen / minclass / difok`** — largo, clases de caracteres y diferencia mínima respecto a la clave anterior.
- **`maxrepeat / maxsequence`** — límite de caracteres repetidos y de secuencias.
- **`dictcheck`** — rechaza palabras de diccionario.
- **`enforce_for_root`** — aplica la política también a root.
- **pam_faillock** — bloquea la cuenta tras fallos. *(3 fallos, 900 s.)*
- **`unlock_time`** — tiempo de bloqueo antes de reintentar.
- **pam_pwhistory** — impide reutilizar claves anteriores. *(24.)*
- **`use_authtok`** — el módulo usa la clave ya validada por el anterior.
- **yescrypt** — algoritmo moderno para almacenar claves (hash).
- **Hash** — resumen irreversible de un dato. *(Así se guardan las claves.)*
- **OTP / TOTP** — clave de un solo uso basada en el tiempo, cambia cada 30 s.
- **google-authenticator (PAM)** — genera y valida el OTP. *(Secretos en `/etc/openvpn/otp/`.)*
- **MFA (multifactor)** — combinar algo que sabes, algo que tienes y otros factores. *(Usuario + clave + OTP.)*
- **Entropía** — medida de la imprevisibilidad de una clave. *(~61 bits en las claves generadas.)*
- **Frase de paso (passphrase)** — clave hecha de palabras. *(4 palabras + 3 dígitos + mayúsculas.)*
- **DoS de cuenta** — bloquear a un usuario adrede provocando fallos. *(Riesgo aceptado del bloqueo.)*

## 8. Defensa y monitoreo

- **Fail2ban** — banea IP con intentos fallidos repetidos.
- **Jail** — regla de Fail2ban para un servicio. *(`sshd`, `webmin-auth`, `wv-openvpn`.)*
- **`maxretry / findtime / bantime`** — intentos, ventana de tiempo y duración del ban.
- **`ignoreip`** — IP que nunca se banean. *(Puesto del administrador.)*
- **Filtro / failregex** — patrón que detecta los fallos en el registro.
- **Ban de IP vs bloqueo de cuenta** — Fail2ban bloquea la IP; faillock bloquea el usuario.
- **auditd** — sistema de auditoría del kernel. *(Pendiente.)*
- **AppArmor** — control de acceso obligatorio de Linux: limita lo que puede hacer cada programa, además de los permisos normales de usuario. *(Confina Samba.)*
- **Confinamiento** — mantener un programa dentro de lo que su perfil permite, aunque corra como administrador.
- **Perfil (AppArmor)** — lista de archivos, carpetas y capacidades que un programa puede usar. *(`/etc/apparmor.d/usr.sbin.smbd`.)*
- **Modo aviso (`complain`)** — AppArmor no bloquea; solo anota lo que el perfil no permite. Sirve para probar un perfil.
- **Modo estricto (`enforce`)** — AppArmor bloquea y anota todo lo que el perfil no permite. El «modo estricto de Samba» es el perfil de AppArmor de Samba en este modo; no es una opción de `smb.conf`. *(Samba funciona así.)*
- **AIDE** — detecta cambios en archivos del sistema. *(Pendiente.)*
- **sysctl** — parámetros del kernel. *(Pendiente.)*
- **Rotación de logs (logrotate)** — archiva y comprime registros viejos. *(`/var/log/wv-vpn.log`.)*

## 9. Herramientas y programas

- **Webmin** — panel web de administración. *(Solo en `10.8.0.1:10000`.)*
- **Custom Commands (Webmin)** — botones que ejecutan comandos definidos. *(Los 12 de `wv-vpn`.)*
- **Inyección de comandos** — meter órdenes en un campo para ejecutarlas. *(Se evita con menús validados.)*
- **ACL de Webmin** — define qué módulos ve cada usuario.
- **`wv-run.sh`** — wrapper propio que ejecuta por SSH y registra en `COMMANDS.log`.
- **`COMMANDS.log` / `LOG.md`** — bitácora de comandos y de decisiones.
- **qrencode** — genera códigos QR. *(QR del OTP.)*
- **OpenSSL** — herramienta de criptografía y certificados.
- **Python 3** — lenguaje de `wv-vpn`.
- **Git** — control de versiones. *(Repositorio del proyecto.)*
- **Ansible** — automatización de configuración. *(Pendiente.)*
- **Cloudflare Tunnel** — túnel de acceso saliente sin abrir puertos. *(Pendiente.)*
- **Telegram / correo (alertas)** — avisos de eventos. *(Pendiente; la salida está denegada.)*

## 10. Criptografía

- **Cifrado simétrico / asimétrico** — con una llave compartida o con un par público y privado.
- **Llave pública / privada** — par de llaves; la privada nunca se comparte.
- **Curva elíptica** — criptografía asimétrica con llaves cortas y seguras.
- **SHA-256 / SHA-384** — funciones hash.
- **Perfect Forward Secrecy** — una llave robada hoy no descifra sesiones pasadas.

## 11. Conceptos de gestión del proyecto

- **Grupo (G1–G6)** — bloque de trabajo con su snapshot.
- **Decisión D1–D14** — decisión de diseño registrada en `LOG.md`.
- **Línea base** — medición inicial para comparar. *(Lynis 62.)*
- **Diseñado según CIS** — configurado para cumplir, aún sin auditoría formal.
- **Excepción de laboratorio** — desviación aceptada del entorno de taller. *(Clave `1111`.)*
- **Replicabilidad** — poder rehacer el proyecto con una guía. *(`GUIA-REPLICACION-Watchtower-Vault.md`.)*

## 12. Pendientes del proyecto

Términos que aparecerán cuando se completen: auditd, AIDE, sysctl, Cloudflare Tunnel, Ansible y la auditoría final con Lynis y CIS-CAT.
