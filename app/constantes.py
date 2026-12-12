"""Constantes de la app (textos y reglas que usan varias pantallas)."""
import os
import re

PLAZO_RED = 5                                              # minutos que da wv-setip para confirmar antes de deshacer el cambio
INACTIVIDAD = int(os.environ.get('WV_INACTIVIDAD', 600))   # segundos sin tocar nada antes de cerrar la app
PLAZO_LECTURA = int(os.environ.get('WV_PLAZO_LECTURA', 180))   # segundos que se espera una lectura (los cambios no tienen límite)
PLAZO_COMPARAR = 600        # «Comparar ahora» revisa los archivos vigilados: puede tardar más
VIGENCIA_INICIO = 60       # segundos que Inicio reutiliza lo leído
CANDADO = os.environ.get('WV_LOCK', '/run/lock/wv-app.lock')   # una sola app abierta a la vez
CANDADO_OCUPADO = CANDADO + '.ocupado'                         # la app lo tiene mientras aplica un cambio o muestra claves

AJUSTES = [('internet', 'Acceso desde internet'), ('correo', 'Correo de avisos'), ('horario', 'Horario y feriados'),
           ('certificado', 'Certificado de la VPN'), ('red', 'Red del servidor'), ('plazos', 'Plazos de vencimiento'),
           ('bloqueos', 'Bloqueos'), ('aide', 'Integridad de archivos'), ('restaurar', 'Puntos de restauración'),
           ('instalacion', 'Instalación')]

JAULAS = {'wv-openvpn': 'la VPN', 'sshd': 'SSH', 'webmin-auth': 'el panel web'}
ORIGEN = {'ssh': 'SSH', 'console': 'Consola', 'webmin': 'Webmin', 'vpn': 'VPN', 'samba': 'Carpetas'}
DIAS = {'lun': 'lunes', 'mar': 'martes', 'mie': 'miércoles', 'jue': 'jueves', 'vie': 'viernes', 'sab': 'sábado', 'dom': 'domingo'}
QUE_ES = ('Una «foto» de los archivos importantes del servidor (configuración, programas, reglas). Cada día se compara con la foto '
          'guardada. Si algo cambió, aquí se lo mostramos.\n\nSi los cambios los hizo usted o su equipo (una actualización, un ajuste), '
          'apruébelos y la foto se renueva. Si no los reconoce, no los apruebe: alguien pudo modificar el servidor.')
AYUDA = ('Teclas\n'
         '  Flechas      moverse por un menú\n'
         '  Enter        elegir\n'
         '  Esc          volver un paso sin cambiar nada (también Ctrl+C)\n'
         '  Ctrl+C       mientras dice «Leyendo…», cancela la consulta y vuelve al menú principal\n'
         '  F5           volver a leer los datos del servidor (también Ctrl+R)\n'
         '  Escribir     en la lista de usuarios, filtra por usuario o área\n\n'
         'Cómo trabaja la app\n'
         '  • Cada cambio pide confirmación; lo delicado exige escribir una palabra (el nombre, CAMBIAR, CERRAR...).\n'
         '  • Lo que valida y registra es el servidor, no la app: si algo no corresponde, la herramienta dice por qué.\n'
         '  • Las claves y los códigos QR se muestran una sola vez; no se pueden volver a ver.\n'
         '  • Si pasan 10 minutos sin tocar nada, la app avisa un minuto antes y se cierra sola.\n'
         '  • En Inicio aparece lo que está pendiente, cada cosa con su atajo.\n'
         '  • Al salir, la terminal queda como estaba antes de abrir la app.')
ROL_ADMIN = 'sistemas'  # el rol que puede tener cuenta de administración (adm-…); el mismo ADMIN_ROLE de wv-vpn
FIJOS = (ROL_ADMIN, 'direccion')  # roles con acceso remoto siempre; el resto son áreas de la empresa
NIVELES = {'ro': 'Solo ver', 'rw': 'Edita'}   # acceso de un grupo a la carpeta de otra área (LEVELS de wv-vpn)
# el mismo aviso que WEBMIN_NOTE de wv-vpn: se repite antes de confirmar lo que recarga el panel web
AVISO_WEBMIN = 'Webmin se recarga: el panel web no responde unos segundos y una terminal abierta en él puede cortarse.'
USUARIO = re.compile(r'[a-z][a-z0-9]{2,19}')
CORREO = re.compile(r'[^@\s]+@[^@\s]+\.[^@\s]+')
HORA = re.compile(r'([01]\d|2[0-3]):[0-5]\d')
ETIQUETAS = {'clave_samba': 'Clave de carpetas', 'clave_vpn': 'Clave VPN', 'clave_admin': 'Clave de administración'}
