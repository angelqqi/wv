"""Capa de datos de la app: llama a las herramientas wv-* con --json y devuelve su sobre ya interpretado.
Todo lo que valida, protege o registra pertenece a las herramientas; aquí solo se llama y se lee.
 - los datos de personas van por stdin, nunca por argv
 - un cambio termina aunque se cierre la terminal (ejecutar_hasta_el_final)
"""
import json
import os
import signal
import subprocess

BIN_DIR = os.environ.get('WV_BIN_DIR', '/usr/local/sbin')
QRENCODE = os.environ.get('WV_QRENCODE', 'qrencode')

ENV = dict(os.environ)
if 'UTF-8' not in (ENV.get('LC_ALL') or ENV.get('LANG') or '').upper().replace('UTF8', 'UTF-8'):
    ENV['LC_ALL'] = 'C.UTF-8'


class Cerrado(BaseException):
    """Cierre pedido (HUP/TERM/INT) mientras corría un cambio: ya terminó, ahora salir."""


class Fallo(Exception):
    """La herramienta rechazó la orden; el mensaje es el suyo, en español."""

    @property
    def forzable(self):
        """La herramienta ofrece seguir con --force (protección real, no un simple error)."""
        return '--force' in str(self)


def ejecutar_hasta_el_final(cmd, opciones):
    """Un cambio debe terminar aunque se corte la conexión: sesión nueva y señales diferidas."""
    pedido, previas = [], {}
    try:  # fuera del hilo principal signal.signal falla: ahí las señales ya las maneja la app
        for s in (signal.SIGHUP, signal.SIGTERM, signal.SIGINT):
            previas[s] = signal.signal(s, lambda *_: pedido.append(True))
    except ValueError:
        previas = {}
    try:
        r = subprocess.run(cmd, start_new_session=True, **opciones)
    finally:
        for s, h in previas.items():
            signal.signal(s, h)
    if pedido:
        raise Cerrado
    return r


def llamar(herramienta, *args, stdin='', lectura=False, json_=True):
    """Ejecuta `herramienta args --json`. Devuelve el sobre {"ok", "salida", "datos"?, "secretos"?}.
    Una orden rechazada (sobre con "error") levanta Fallo; `ok` falso con datos (p. ej. check) se devuelve.
    json_=False: órdenes que no tienen --json (wv-internet y wv-setip solo lo tienen en sus lecturas);
    el sobre se arma con su texto y el error es la línea `ERROR: ...`."""
    cmd = [os.path.join(BIN_DIR, herramienta), *args, *(['--json'] if json_ else [])]
    opciones = {'input': stdin, 'capture_output': True, 'text': True, 'errors': 'replace', 'env': ENV}
    try:
        r = subprocess.run(cmd, **opciones) if lectura else ejecutar_hasta_el_final(cmd, opciones)
    except FileNotFoundError:
        raise Fallo(f'{herramienta} no está instalada en este servidor')
    if not json_:
        if r.returncode:
            raise Fallo(r.stderr.replace('ERROR: ', '').strip() or f'{herramienta} terminó con código {r.returncode}')
        return {'ok': True, 'salida': r.stdout.splitlines()}
    try:
        sobre = json.loads(r.stdout)
    except ValueError:
        raise Fallo((r.stderr or r.stdout).strip() or f'{herramienta} terminó con código {r.returncode}')
    if 'error' in sobre:
        raise Fallo(sobre['error'])
    return sobre


def leer(*args):
    return llamar('wv-vpn', *args, lectura=True)


# ------------------------------------------------------------------ lecturas
def personas():
    return leer('list')['datos']['personas']


def nombres_usados():
    """Nombres ya registrados alguna vez (vigentes o eliminados): no se reutilizan."""
    return leer('used-names')['datos']['nombres']


def persona(usuario):
    return leer('show', usuario)['datos']['persona']


def roles():
    return leer('roles')['datos']['roles']


def areas():
    return leer('areas')['datos']['areas']


def revision():
    """(problemas, avisos, revisado) de `check --quick` (la última comparación de AIDE)."""
    d = leer('check', '--quick')['datos']
    return d['problemas'], d['avisos'], d['revisado']


def plan(*args):
    """Lo que haría una orden de áreas, sin hacerlo (`--plan`): lista de líneas de texto."""
    return leer(*args, '--plan')['salida']


def comparar():
    """Compara los archivos vigilados con la base (no cambia nada): sobre con hay_cambios y conteo."""
    return llamar('wv-aide', 'check', lectura=True)


def informe_accesos(dias, usuario='', fuera=False):
    args = ['report', '--days', str(dias), *(['--user', usuario] if usuario else []), *(['--off-hours'] if fuera else [])]
    return llamar('wv-access', *args, lectura=True)['datos']['eventos']


def config_accesos():
    """{'acceso': horario y revisiones, 'correo': mail.json, 'clave_correo_guardada': bool}"""
    return llamar('wv-access', 'show-config', lectura=True)['datos']


def feriados():
    return llamar('wv-access', 'holiday', 'list', lectura=True)['datos']['feriados']


def internet():
    """Estado del acceso desde internet: acceso_internet (si|no), direccion, actualizador, puerto_1194_desde_internet..."""
    return llamar('wv-internet', 'estado', lectura=True)['datos']


def red():
    """Red del servidor (wv-setip --actual): address, gateway, dns (separados por coma), admin_pc y, si hay un cambio sin confirmar, pending."""
    return llamar('wv-setip', '--actual', lectura=True)['datos']


def comprobar_red(direccion, router, dns, pc):
    """Valida un cambio de red sin aplicarlo (--comprobar): líneas que describen qué cambiaría, o Fallo si es peligroso. pc: IP o '-'."""
    return llamar('wv-setip', '--comprobar', direccion, router, dns, pc, lectura=True)['salida']


def plazos():
    """Plazos de vencimiento: {'claves': {max_days, min_days, warn_days, inactive_days}, 'cert': {validity_days, warn_days}}."""
    return leer('plazos')['datos']


def aide():
    """Qué vigila AIDE (wv-aide show-config): base, revision_diaria, comparar_en_check, grupos[{nombre, titulo, activo, rutas}], excluidos."""
    if not os.path.exists(os.path.join(BIN_DIR, 'wv-aide')):
        return {}        # la integridad se instala en la etapa 16: antes no hay nada que mostrar, y no es un error
    return llamar('wv-aide', 'show-config', lectura=True)['datos']


def historial_aide():
    """Quién creó o actualizó la base y cuándo: líneas de texto."""
    return llamar('wv-aide', 'history', lectura=True)['datos']['registros']


def puntos():
    """Puntos de restauración (wv-restaurar listar): carpeta, donde, disco_de_datos, libre_bytes, conservar y
    puntos [{id, fecha, usuario, nota, tipo, archivos, bytes, donde}], el más nuevo primero."""
    return llamar('wv-restaurar', 'listar', lectura=True)['datos']


def historial_restaurar():
    """Quién creó, restauró o borró puntos y cuándo: líneas de texto, la más nueva primero."""
    return llamar('wv-restaurar', 'historial', lectura=True)['datos']['registros']


def claves():
    return leer('claves')['datos']['claves']


def bloqueos():
    """Bloqueos activos (`bloqueos`): ips [{jaula, ip}] bloqueadas por Fail2ban y cuentas [{cuenta, minutos}] de administración bloqueadas."""
    return leer('bloqueos')['datos']


def certificado():
    """Estado del certificado del servidor y de su renovación (`cert estado`): certificado, vence, dias_restantes, siguiente,
    pendientes (lista)... Los números llegan como texto."""
    return leer('cert', 'estado')['datos']['certificado']


def instalacion():
    """Estado del instalador (wv-install --estado): etapas [{numero, estado, descripcion}] y cuenta_inicial (nombre, o '' si ya está cerrada)."""
    return llamar('wv-install', '--estado', lectura=True)['datos']


# ------------------------------------------------------------------ cambios
CON_YES = ('wv-vpn', 'wv-install', 'wv-restaurar')  # herramientas que piden confirmación por teclado: la app ya la pidió


def cambiar(*args, stdin='', herramienta='wv-vpn', json_=True):
    """Orden que modifica algo. wv-vpn y wv-install llevan `--yes` porque la app ya pidió la confirmación. Devuelve el sobre."""
    return llamar(herramienta, *args, *(['--yes'] if herramienta in CON_YES else []), stdin=stdin, json_=json_)


def qr(url):
    """Filas de módulos del QR de `url` (True = oscuro). Usa qrencode; en ASCII cada módulo son dos caracteres."""
    r = subprocess.run([QRENCODE, '-t', 'ASCII', '-m', '0', '-o', '-', url], capture_output=True, text=True, env=ENV)
    if r.returncode:
        raise Fallo('no se pudo dibujar el código QR (¿está instalado qrencode?)')
    return [[c == '#' for c in linea[::2]] for linea in r.stdout.splitlines() if linea.strip()]
