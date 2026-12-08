"""wv_common: piezas que comparten todas las herramientas wv-* (una sola forma de hacer cada cosa).

- Errores: `ERROR: texto` por stderr y código 1; con --json, {"ok": false, "error": texto}.
- Salida con --json: un único objeto {"ok", "salida":[...], "datos"?, "secretos"?} (run_json).
- Registro de cambios: /var/log/wv-vpn.log y syslog, formato `fecha usuario herramienta acción detalle` (log;
  la herramienta la fija cada programa en TOOL).
- Bloqueo: un solo flock para toda orden que cambia algo (start). Quien lo toma deja WV_LOCK_HELD=1 en el entorno:
  las herramientas que llama por dentro (wv-vpn llama a wv-access, wv-internet a wv-vpn...) no lo piden otra vez.
- Herramientas en shell (wv-internet, wv-setip, wv-install): `python3 wv_common.py envelope TIPO CODIGO < texto` arma el mismo sobre JSON.
Instalado junto a las herramientas (root:root 640); la integridad la vigila AIDE.
"""
import contextlib, fcntl, getpass, io, json, os, sys, syslog, time

LOGF = '/var/log/wv-vpn.log'
LOCK = '/run/lock/wv-vpn.lock'
HELD = 'WV_LOCK_HELD'     # el entorno avisa a las herramientas llamadas que el bloqueo ya está tomado

JSON = False            # --json activo: un único objeto JSON por stdout
SECRETS = {}            # con --json las claves nuevas van aquí, nunca en las líneas de salida
REAL_STDOUT = sys.stdout
DIED = False            # die() ya imprimió el error en JSON
TOOL = 'wv-vpn'         # nombre que abre cada línea del registro; cada herramienta pone el suyo
_LOCK_FD = None         # el bloqueo dura mientras viva el proceso


def die(msg, code=1):
    global DIED
    if JSON:
        DIED = True
        print(json.dumps({'ok': False, 'error': msg}, ensure_ascii=False), file=REAL_STDOUT)
    else:
        print('ERROR: ' + msg, file=sys.stderr)
    sys.exit(code)


def who():
    return os.environ.get('SUDO_USER') or os.environ.get('REMOTE_USER') or getpass.getuser()


def log(msg):
    """Registro de acciones (nunca claves ni datos personales)."""
    line = f"{time.strftime('%F %T')} {who()} {TOOL} {msg}"
    try:
        fd = os.open(LOGF, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o640)
        with os.fdopen(fd, 'a') as f:
            f.write(line + '\n')
    except OSError:
        pass
    syslog.openlog('wv-vpn')
    syslog.syslog(f"{who()} {TOOL} {msg}")


def read(path):
    with open(path, encoding='utf-8') as f:
        return f.read()


def write(path, content, mode):
    """Escribe en un temporal y lo reemplaza de una vez, con el permiso ya puesto."""
    tmp = path + '.tmp'
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, mode)
    with os.fdopen(fd, 'w', encoding='utf-8') as f:
        f.write(content)
    os.chmod(tmp, mode)
    os.replace(tmp, path)


def start(use_json, lock=True, wait=False):
    """Arranque de toda orden: modo JSON, exige root y (si cambia algo) toma el bloqueo.
    wait=True espera el turno (lo usan las tareas del temporizador); si no, avisa que hay otra en ejecución."""
    global JSON, _LOCK_FD
    JSON = use_json
    if os.geteuid() != 0:
        die('ejecute con sudo (como root)')
    if lock and not os.environ.get(HELD):
        _LOCK_FD = open(LOCK, 'w')
        try:
            fcntl.flock(_LOCK_FD, fcntl.LOCK_EX if wait else fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            die('hay otra herramienta wv en ejecución')
        os.environ[HELD] = '1'


def run_json(a, data_fn):
    """Ejecuta a.fn(a) capturando su texto e imprime UN objeto: ok, salida, datos y secretos.
    data_fn(a, texto) devuelve la forma estructurada de una lectura, o None si solo hay líneas."""
    buf, code = io.StringIO(), 0
    try:
        with contextlib.redirect_stdout(buf):
            a.fn(a)
    except SystemExit as e:
        if DIED:
            raise                       # die() ya imprimió su {"ok": false, "error": ...}
        code = e.code if isinstance(e.code, int) else 1
    text = buf.getvalue()
    out = {'ok': code == 0, 'salida': text.splitlines()}
    data = data_fn(a, text)
    if data is not None:
        out['datos'] = data
    if SECRETS:
        out['secretos'] = SECRETS
    print(json.dumps(out, ensure_ascii=False), file=REAL_STDOUT)
    sys.exit(code)


def envelope(kind, code, text):
    """Sobre JSON para las herramientas en shell. kind: kv (líneas clave=valor -> datos), check (PROBLEM/note),
    etapas (wv-install --estado: líneas NUMERO<tab>ESTADO<tab>TEXTO y cuenta_inicial=NOMBRE) o ninguno.
    Con código distinto de 0 y una línea `ERROR: ...` el sobre es {"ok": false, "error": ...}."""
    lines = text.splitlines()
    errors = [x[7:] for x in lines if x.startswith('ERROR: ')]
    if code and errors:
        return {'ok': False, 'error': errors[-1]}
    out = {'ok': code == 0, 'salida': lines}
    if kind == 'kv':
        out['datos'] = dict(x.split('=', 1) for x in lines if '=' in x)
    elif kind == 'check':
        out['datos'] = {'problemas': [x for x in lines if not x.startswith('note: ')],
                        'avisos': [x[6:] for x in lines if x.startswith('note: ')]}
    elif kind == 'etapas':
        out['datos'] = {'etapas': [dict(zip(('numero', 'estado', 'descripcion'), x.split('\t', 2))) for x in lines if '\t' in x],
                        'cuenta_inicial': next((x.split('=', 1)[1] for x in lines if x.startswith('cuenta_inicial=')), '')}
    return out


if __name__ == '__main__':
    if len(sys.argv) != 4 or sys.argv[1] != 'envelope' or sys.argv[2] not in ('kv', 'check', 'etapas', 'ninguno'):
        sys.exit('uso: wv_common.py envelope kv|check|etapas|ninguno CODIGO < texto')
    print(json.dumps(envelope(sys.argv[2], int(sys.argv[3]), sys.stdin.read()), ensure_ascii=False))
    sys.exit(int(sys.argv[3]))
