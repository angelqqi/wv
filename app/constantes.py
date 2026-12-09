"""Constantes de la app (textos y reglas que usan varias pantallas)."""
import os
import re

PLAZO_RED = 5                                              # minutos que da wv-setip para confirmar antes de deshacer el cambio
INACTIVIDAD = int(os.environ.get('WV_INACTIVIDAD', 600))   # segundos sin tocar nada antes de cerrar la app
ANCHO = 100                                                # desde este ancho de terminal se ve lista y detalle a la vez

SECCIONES = [('inicio', 'Inicio'), ('personas', 'Usuarios'), ('areas', 'Áreas y carpetas'), ('vigilancia', 'Vigilancia'),
             ('servidor', 'Servidor')]
AJUSTES = [('internet', 'Acceso desde internet'), ('correo', 'Correo de avisos'), ('horario', 'Horario y feriados'),
           ('certificado', 'Certificado de la VPN'), ('red', 'Red del servidor'), ('plazos', 'Plazos de vencimiento'),
           ('bloqueos', 'Bloqueos'), ('aide', 'Integridad de archivos'), ('restaurar', 'Puntos de restauración'),
           ('instalacion', 'Instalación')]
# vista -> sección del menú que queda marcada (los nombres viejos siguen valiendo para `action_ir`)
VISTAS = {**{k: k for k, _ in SECCIONES}, 'ficha': 'personas', **{f's-{k}': 'servidor' for k, _ in AJUSTES}}

JAULAS = {'wv-openvpn': 'la VPN', 'sshd': 'SSH', 'webmin-auth': 'el panel web'}
ORIGEN = {'ssh': 'SSH', 'console': 'Consola', 'webmin': 'Webmin', 'vpn': 'VPN', 'samba': 'Carpetas'}
DIAS = {'lun': 'lunes', 'mar': 'martes', 'mie': 'miércoles', 'jue': 'jueves', 'vie': 'viernes', 'sab': 'sábado', 'dom': 'domingo'}
QUE_ES = ('Una «foto» de los archivos importantes del servidor (configuración, programas, reglas). Cada día se compara con la foto '
          'guardada. Si algo cambió, aquí se lo mostramos.\n\nSi los cambios los hizo usted o su equipo (una actualización, un ajuste), '
          'apruébelos y la foto se renueva. Si no los reconoce, no los apruebe: alguien pudo modificar el servidor.')
AYUDA = ('Teclas\n'
         '  1 a 5        cambiar de sección (Inicio, Usuarios, Áreas y carpetas, Vigilancia, Servidor)\n'
         '  Tab          pasar al botón siguiente (Mayús+Tab, al anterior); Enter lo pulsa\n'
         '  Flechas      moverse en listas y tablas; Enter abre la fila elegida\n'
         '  Esc          volver un paso (del detalle a la lista, de una ventana a la pantalla)\n'
         '  /            buscar un usuario por nombre o área\n'
         '  n            nuevo usuario\n'
         '  Ctrl+P       paleta de comandos: ir a cualquier pantalla o usuario escribiendo su nombre\n'
         '  q            salir\n'
         '  Ratón        clic en botones y filas; las claves traen botón Copiar; otro texto, con Mayús\n\n'
         'Cómo trabaja la app\n'
         '  • Cada cambio pide confirmación; lo delicado exige escribir una palabra (el nombre, CAMBIAR, CERRAR...).\n'
         '  • Lo que valida y registra es el servidor, no la app: si algo no corresponde, la herramienta dice por qué.\n'
         '  • Las claves y los códigos QR se muestran una sola vez; no se pueden volver a ver.\n'
         '  • Si pasan 10 minutos sin tocar nada, la app avisa un minuto antes y se cierra sola.\n'
         '  • En Inicio aparece lo que está pendiente, cada cosa con su botón.\n'
         '  • En una terminal ancha (100 columnas o más) se ve la lista y el detalle a la vez.')
ROL_ADMIN = 'sistemas'  # el rol que puede tener cuenta de administración (adm-…); el mismo ADMIN_ROLE de wv-vpn
FIJOS = (ROL_ADMIN, 'direccion')  # roles con acceso remoto siempre; el resto son áreas de la empresa
NIVELES = {'ro': 'Solo ver', 'rw': 'Edita'}   # acceso de un grupo a la carpeta de otra área (LEVELS de wv-vpn)
# el mismo aviso que WEBMIN_NOTE de wv-vpn: se repite antes de confirmar lo que recarga el panel web
AVISO_WEBMIN = 'Webmin se recarga: el panel web no responde unos segundos y una terminal abierta en él puede cortarse.'
USUARIO = re.compile(r'[a-z][a-z0-9]{2,19}')
CORREO = re.compile(r'[^@\s]+@[^@\s]+\.[^@\s]+')
HORA = re.compile(r'([01]\d|2[0-3]):[0-5]\d')
ETIQUETAS = {'clave_samba': 'Clave de carpetas', 'clave_vpn': 'Clave VPN', 'clave_admin': 'Clave de administración'}

# Qué se vuelve a leer tras cada cambio (lo mínimo; antes se leía todo, 16 llamadas en serie, después de cada cambio)
RECARGA_VPN = {'plazos': ('plazos', 'claves', 'certificado'), 'cert': ('certificado',),
               'area-add': ('areas', 'roles', 'personas'), 'area-set': ('areas', 'roles', 'personas'),
               'area-del': ('areas', 'roles', 'personas'), 'shares-sync': ('areas',), 'desbloquear': ('bloqueos',)}
RECARGA_VPN_DEFECTO = ('personas', 'claves')
RECARGA_HERRAMIENTA = {'wv-aide': ('aide', 'revision'), 'wv-access': ('accesos', 'feriados'), 'wv-internet': ('internet',),
                       'wv-setip': ('red',), 'wv-install': ('instalacion',), 'wv-restaurar': ('restaurar',), 'wv-vpn': ('bloqueos',)}
# qué se lee al entrar en cada sección (Inicio al arrancar; el resto, la primera vez que se visita)
CLAVES_SECCION = {'inicio': ('personas', 'claves', 'revision', 'certificado', 'instalacion', 'bloqueos', 'red'),
                  'personas': ('personas', 'roles', 'claves'), 'areas': ('areas', 'roles', 'personas'),
                  'vigilancia': ('revision', 'eventos'),
                  'servidor': ('internet', 'accesos', 'feriados', 'certificado', 'red', 'plazos', 'aide', 'instalacion', 'restaurar',
                               'bloqueos')}
