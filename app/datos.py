"""Capa de datos de la app: qué se lee y qué se cambia en las herramientas wv-* (cómo se llaman: llamadas.py).
Todo lo que valida, protege o registra pertenece a las herramientas; aquí solo se llama y se lee.
 - los datos de usuarios van por stdin, nunca por argv
 - lo leído se guarda (cache.py) y un cambio lo olvida todo
"""
import os
import subprocess

import cache
import constantes as K
from llamadas import BIN_DIR, ENV, Cancelado, Cerrado, Fallo, duracion, leer_con_plazo, llamar

QRENCODE = os.environ.get('WV_QRENCODE', 'qrencode')


def leer(*args):
    return llamar('wv-vpn', *args, lectura=True)


# ------------------------------------------------------------------ lecturas
@cache.cacheada
def personas():
    return leer('list')['datos']['personas']


def nombres_usados():
    """Nombres ya registrados alguna vez (vigentes o eliminados): no se reutilizan."""
    return leer('used-names')['datos']['nombres']


@cache.cacheada
def persona(usuario):
    return leer('show', usuario)['datos']['persona']


@cache.cacheada
def roles():
    return leer('roles')['datos']['roles']


@cache.cacheada
def areas():
    return leer('areas')['datos']['areas']


@cache.cacheada
def revision():
    """(problemas, avisos, revisado) de `check --quick` (la última comparación de AIDE)."""
    d = leer('check', '--quick')['datos']
    return d['problemas'], d['avisos'], d['revisado']


def plan(*args):
    """Lo que haría una orden de áreas, sin hacerlo (`--plan`): lista de líneas de texto."""
    return leer(*args, '--plan')['salida']


def comparar():
    """Compara los archivos vigilados con la base (no cambia nada): sobre con hay_cambios y conteo."""
    sobre = llamar('wv-aide', 'check', lectura=True, plazo=K.PLAZO_COMPARAR)
    cache.limpiar()     # deja un resultado nuevo, el que leen Inicio y Vigilancia
    return sobre


def informe_accesos(dias, usuario='', fuera=False):
    args = ['report', '--days', str(dias), *(['--user', usuario] if usuario else []), *(['--off-hours'] if fuera else [])]
    return llamar('wv-access', *args, lectura=True)['datos']['eventos']


@cache.cacheada
def config_accesos():
    """{'acceso': horario y revisiones, 'correo': mail.json, 'clave_correo_guardada': bool}"""
    return llamar('wv-access', 'show-config', lectura=True)['datos']


@cache.cacheada
def feriados():
    return llamar('wv-access', 'holiday', 'list', lectura=True)['datos']['feriados']


@cache.cacheada
def internet():
    """Estado del acceso desde internet: acceso_internet (si|no), direccion, actualizador, puerto_1194_desde_internet..."""
    return llamar('wv-internet', 'estado', lectura=True)['datos']


@cache.cacheada
def red():
    """Red del servidor (wv-setip --actual): address, gateway, dns (separados por coma), admin_pc y, si hay un cambio sin confirmar, pending."""
    return llamar('wv-setip', '--actual', lectura=True)['datos']


def comprobar_red(direccion, router, dns, pc):
    """Valida un cambio de red sin aplicarlo (--comprobar): líneas que describen qué cambiaría, o Fallo si es peligroso. pc: IP o '-'."""
    return llamar('wv-setip', '--comprobar', direccion, router, dns, pc, lectura=True)['salida']


@cache.cacheada
def plazos():
    """Plazos de vencimiento: {'claves': {max_days, min_days, warn_days, inactive_days}, 'cert': {validity_days, warn_days}}."""
    return leer('plazos')['datos']


@cache.cacheada
def aide():
    """Qué vigila AIDE (wv-aide show-config): base, revision_diaria, comparar_en_check, grupos[{nombre, titulo, activo, rutas}], excluidos."""
    if not os.path.exists(os.path.join(BIN_DIR, 'wv-aide')):
        return {}        # la integridad se instala en la etapa 16: antes no hay nada que mostrar, y no es un error
    return llamar('wv-aide', 'show-config', lectura=True)['datos']


def historial_aide():
    """Quién creó o actualizó la base y cuándo: líneas de texto."""
    return llamar('wv-aide', 'history', lectura=True)['datos']['registros']


@cache.cacheada
def puntos():
    """Puntos de restauración (wv-restaurar listar): carpeta, donde, disco_de_datos, libre_bytes, conservar y
    puntos [{id, fecha, usuario, nota, tipo, archivos, bytes, donde}], el más nuevo primero."""
    return llamar('wv-restaurar', 'listar', lectura=True)['datos']


def historial_restaurar():
    """Quién creó, restauró o borró puntos y cuándo: líneas de texto, la más nueva primero."""
    return llamar('wv-restaurar', 'historial', lectura=True)['datos']['registros']


@cache.cacheada
def claves():
    return leer('claves')['datos']['claves']


@cache.cacheada
def bloqueos():
    """Bloqueos activos (`bloqueos`): ips [{jaula, ip}] bloqueadas por Fail2ban y cuentas [{cuenta, minutos}] de administración bloqueadas."""
    return leer('bloqueos')['datos']


@cache.cacheada
def certificado():
    """Estado del certificado del servidor y de su renovación (`cert estado`): certificado, vence, dias_restantes, siguiente,
    pendientes (lista)... Los números llegan como texto."""
    return leer('cert', 'estado')['datos']['certificado']


@cache.cacheada
def instalacion():
    """Estado del instalador (wv-install --estado): etapas [{numero, estado, descripcion}] y cuenta_inicial (nombre, o '' si ya está cerrada)."""
    return llamar('wv-install', '--estado', lectura=True)['datos']


# ------------------------------------------------------------------ cambios
CON_YES = ('wv-vpn', 'wv-install', 'wv-restaurar')  # herramientas que piden confirmación por teclado: la app ya la pidió


def cambiar(*args, stdin='', herramienta='wv-vpn', json_=True):
    """Orden que modifica algo. wv-vpn y wv-install llevan `--yes` porque la app ya pidió la confirmación. Devuelve el sobre."""
    sobre = llamar(herramienta, *args, *(['--yes'] if herramienta in CON_YES else []), stdin=stdin, json_=json_)
    cache.limpiar()     # algo cambió: todo se vuelve a leer cuando se necesite
    return sobre


def qr(url):
    """Filas de módulos del QR de `url` (True = oscuro). Usa qrencode; en ASCII cada módulo son dos caracteres."""
    opciones = {'input': '', 'capture_output': True, 'text': True, 'env': ENV}
    try:
        r = leer_con_plazo([QRENCODE, '-t', 'ASCII', '-m', '0', '-o', '-', url], opciones, K.PLAZO_LECTURA)
    except subprocess.TimeoutExpired:
        raise Fallo(f'el código QR no se dibujó en {duracion(K.PLAZO_LECTURA)}')
    except FileNotFoundError:
        r = None
    if r is None or r.returncode:
        raise Fallo('no se pudo dibujar el código QR (¿está instalado qrencode?)')
    return [[c == '#' for c in linea[::2]] for linea in r.stdout.splitlines() if linea.strip()]
