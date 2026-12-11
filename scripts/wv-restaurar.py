#!/usr/bin/env python3
"""wv-restaurar: puntos de restauración de la CONFIGURACIÓN del servidor (no de los archivos compartidos).
Instalar en la VM: /usr/local/sbin/wv-restaurar (root:root 750). Ejecutar como root.
Ajustes (JSON, editables a mano): /etc/wv-vpn/restaurar.json.
  crear [--nota TEXTO]   guarda las rutas del JSON en un .tar.gz (más un .json con fecha, quién y suma de control)
  listar                 puntos guardados y dónde están
  restaurar ID           repone los archivos de ese punto; antes guarda un punto «previo» para poder deshacerlo
  quitar ID              borra un punto
  historial              quién creó, restauró o borró puntos y cuándo (del registro de wv-vpn)
Dónde se guardan ("dir": "auto" en el JSON): si /srv/samba es un disco aparte (montaje), en /srv/samba/.wv-restaurar;
si no, en /var/backups/wv-restaurar (mismo disco que el sistema). Siempre solo para root (700).
No guarda cuentas ni claves de usuarios (/etc/passwd, shadow, la base de Samba, el registro de usuarios): restaurarlas
dejaría desfasados a los usuarios, la VPN y los OTP. Tampoco /etc/sudoers.d: un administrador (que puede ejecutar esta
herramienta) no debe poder reponer un sudoers más amplio de otra época. No borra archivos creados después del punto: solo repone los guardados.
"""
import argparse, hashlib, json, os, re, shutil, subprocess, sys, time

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))
import wv_common as common  # noqa: E402
from wv_common import die, log, who, write  # noqa: E402

common.TOOL = 'wv-restaurar'

ETC = '/etc/wv-vpn'
ROOT = '/'                                  # las rutas del JSON se leen y se reponen respecto de esta raíz
SHARES = '/srv/samba'
DATA_SUBDIR = '.wv-restaurar'               # dentro del disco de datos
SYSTEM_DIR = '/var/backups/wv-restaurar'    # si no hay disco de datos
ID_RE = re.compile(r'\d{8}-\d{6}(-\d)?')
KEYS = {'keep', 'dir', 'paths', 'exclude'}
# qué se vuelve a cargar según lo que se repuso: (prefijo, orden, ... ). Solo lo del proyecto.
AFTER = [('/etc/ssh', [['sshd', '-t'], ['systemctl', 'restart', 'ssh']]),
         ('/etc/samba', [['testparm', '-s'], ['systemctl', 'restart', 'smbd']]),
         ('/etc/openvpn', [['systemctl', 'restart', 'openvpn-server@server']]),
         ('/etc/webmin', [['systemctl', 'reload-or-restart', 'webmin']]),   # not restart: it would kill a run started from its terminal
         ('/etc/chrony', [['systemctl', 'restart', 'chrony']]),
         ('/etc/fail2ban', [['systemctl', 'restart', 'fail2ban']]),
         ('/etc/ufw', [['ufw', 'reload']]),
         ('/etc/audit', [['augenrules', '--load']]),
         ('/etc/sysctl.d', [['sysctl', '--system']]),
         ('/etc/systemd', [['systemctl', 'daemon-reload']]),
         # the folder permissions are not in the point: they are rebuilt from the restored list of areas
         ('/etc/wv-vpn/roles.json', [['wv-vpn', 'shares-sync', '--yes']])]
# qué nota la gente al recargar (se dice antes de pedir la confirmación); lo demás no corta a nadie
AVISOS = {'/etc/samba': 'Samba se reinicia: los archivos abiertos en este momento se desconectan',
          '/etc/openvpn': 'OpenVPN se reinicia: las conexiones VPN se cortan',
          '/etc/webmin': 'Webmin se recarga: el panel web no responde unos segundos y una terminal abierta en él puede cortarse'}
REBOOT = ('/etc/netplan', '/etc/fstab', '/etc/apparmor.d', '/etc/modprobe.d', '/etc/pam.d', '/etc/security')
POINTS = []     # lo que dejó cmd_listar, para --json


def now_id():
    return time.strftime('%Y%m%d-%H%M%S')


def run(cmd):
    try:
        return subprocess.run(cmd, capture_output=True, text=True, errors='replace')
    except OSError as e:
        return subprocess.CompletedProcess(cmd, 127, '', str(e))


# ---------- ajustes ----------
def config_path():
    return os.path.join(ETC, 'restaurar.json')


def check_path(p, what):
    if not isinstance(p, str) or not re.fullmatch(r'/etc/[A-Za-z0-9_.+/-]*[A-Za-z0-9_.+-]', p) or '//' in p or '..' in p.split('/'):
        raise ValueError(f'restaurar.json: {what}: ruta no válida: {p!r} (debe estar en /etc, sin espacios ni "/" final)')


def validate(data):
    if not isinstance(data, dict) or set(data) != KEYS:
        raise ValueError('restaurar.json: debe ser un objeto con las claves: ' + ', '.join(sorted(KEYS)))
    if type(data['keep']) is not int or not 1 <= data['keep'] <= 50:
        raise ValueError('restaurar.json: "keep" debe ser un número de 1 a 50')
    d = data['dir']
    if d != 'auto' and (not isinstance(d, str) or not re.fullmatch(r'/[A-Za-z0-9_.+/-]+', d) or '..' in d.split('/') or d.endswith('/')):
        raise ValueError('restaurar.json: "dir" debe ser "auto" o una ruta absoluta sin espacios')
    for key in ('paths', 'exclude'):
        if not isinstance(data[key], list) or (key == 'paths' and not data[key]):
            raise ValueError(f'restaurar.json: "{key}" debe ser una lista' + (' con al menos una ruta' if key == 'paths' else ''))
        for p in data[key]:
            check_path(p, key)
    return data


def read_config():
    try:
        with open(config_path(), encoding='utf-8') as f:
            return validate(json.load(f))
    except OSError as e:
        raise ValueError(f'{config_path()}: no se puede leer ({e.strerror})')
    except json.JSONDecodeError as e:
        raise ValueError(f'restaurar.json: JSON mal escrito en la línea {e.lineno}: {e.msg}')


# ---------- dónde se guardan ----------
def data_disk():
    return os.path.ismount(SHARES)


def main_dir(c):
    if c['dir'] != 'auto':
        return c['dir']
    return os.path.join(SHARES, DATA_SUBDIR) if data_disk() else SYSTEM_DIR


def all_dirs(c):
    """La carpeta de trabajo primero; también se leen las otras, por si el disco de datos se montó después."""
    out = [main_dir(c)]
    for d in (os.path.join(SHARES, DATA_SUBDIR), SYSTEM_DIR):
        if d not in out and os.path.isdir(d) and (d != os.path.join(SHARES, DATA_SUBDIR) or data_disk()):
            out.append(d)
    return out


def where(d):
    return 'disco de datos' if d.startswith(SHARES + '/') else 'mismo disco del sistema'


def points(c):
    out = []
    for d in all_dirs(c):
        try:
            names = sorted(os.listdir(d))
        except OSError:
            continue
        for n in names:
            if not n.endswith('.json') or not ID_RE.fullmatch(n[:-5]):
                continue
            try:
                with open(os.path.join(d, n), encoding='utf-8') as f:
                    m = json.load(f)
            except (OSError, json.JSONDecodeError):
                continue
            if os.path.exists(os.path.join(d, n[:-5] + '.tar.gz')):
                out.append(dict(m, dir=d, donde=where(d)))
    return sorted(out, key=lambda m: (m.get('orden', 0), m['id']), reverse=True)   # 'orden': hora exacta (el id solo tiene segundos)


def find(c, pid):
    if not ID_RE.fullmatch(pid):
        raise ValueError(f'identificador no válido: {pid!r} (ej. 20261208-153000)')
    for m in points(c):
        if m['id'] == pid:
            return m
    raise ValueError(f'no existe el punto {pid} (vea: wv-restaurar listar)')


def sha256(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for block in iter(lambda: f.read(1 << 20), b''):
            h.update(block)
    return h.hexdigest()


def confirm(a, text):
    if a.yes:
        return
    if not sys.stdin.isatty():
        die('requiere --yes (sin terminal para preguntar)')
    if input(f'{text}\nEscriba si para continuar: ').strip().lower() != 'si':
        die('cancelado', 2)


# ---------- órdenes ----------
def make_point(c, note, kind):
    """Crea un punto y devuelve su manifiesto."""
    d = main_dir(c)
    try:
        os.makedirs(d, mode=0o700, exist_ok=True)
        os.chmod(d, 0o700)
    except OSError as e:
        raise ValueError(f'{d}: {e.strerror}')
    pid = now_id()
    for extra in range(1, 10):
        if not os.path.exists(os.path.join(d, pid + '.json')):
            break
        pid = f'{now_id()}-{extra}'
    rel = [p.lstrip('/') for p in c['paths'] if os.path.lexists(os.path.join(ROOT, p.lstrip('/')))]
    if not rel:
        raise ValueError('ninguna de las rutas de restaurar.json existe')
    tar = os.path.join(d, pid + '.tar.gz')
    cmd = ['tar', '--acls', '--xattrs', '--numeric-owner', '-czpf', tar, '-C', ROOT] + \
          [f'--exclude={p.lstrip("/")}' for p in c['exclude']] + rel
    old = os.umask(0o077)
    try:
        r = run(cmd)
    finally:
        os.umask(old)
    if r.returncode:
        if os.path.exists(tar):
            os.remove(tar)
        raise ValueError('tar falló: ' + (r.stderr or r.stdout).strip()[:300])
    listing = run(['tar', '-tzf', tar]).stdout.splitlines()
    m = {'id': pid, 'fecha': time.strftime('%F %T'), 'usuario': who(), 'nota': note, 'tipo': kind, 'orden': time.time_ns(),
         'archivos': sum(1 for x in listing if not x.endswith('/')), 'bytes': os.path.getsize(tar), 'sha256': sha256(tar)}
    write(os.path.join(d, pid + '.json'), json.dumps(m, ensure_ascii=False, indent=2) + '\n', 0o600)
    log(f'crear {pid} tipo={kind} archivos={m["archivos"]} nota={note!r}')
    return dict(m, dir=d, donde=where(d))


def trim(c):
    """Deja los `keep` más nuevos; borra los demás (los de cualquier carpeta)."""
    for m in points(c)[c['keep']:]:
        drop(m)
        log(f'borrado automatico {m["id"]} por pasar el limite de {c["keep"]} puntos')
        print(f'borrado el punto más antiguo {m["id"]} (se guardan {c["keep"]})')


def drop(m):
    for ext in ('.tar.gz', '.json'):
        p = os.path.join(m['dir'], m['id'] + ext)
        if os.path.exists(p):
            os.remove(p)


def cmd_crear(a):
    c = read_config()
    note = (a.nota or '').strip()
    if len(note) > 120 or any(ord(x) < 32 for x in note):
        raise ValueError('la nota admite hasta 120 caracteres, en una línea')
    m = make_point(c, note, 'manual')
    print(f'ok: punto {m["id"]} creado en {m["dir"]} ({m["donde"]}): {m["archivos"]} archivos, {m["bytes"] // 1024} KiB')
    if m['donde'] != 'disco de datos' and c['dir'] == 'auto':
        print('note: se guardó en el mismo disco del sistema; si ese disco falla, también se pierde el punto')
    trim(c)
    return 0


def cmd_listar(a):
    c = read_config()
    POINTS[:] = points(c)
    d = main_dir(c)
    print(f'Carpeta de trabajo: {d} ({where(d)})')
    if not POINTS:
        print('Sin puntos de restauración.')
    for m in POINTS:
        print(f'{m["id"]}  {m["fecha"]}  {m["usuario"]}  {m["archivos"]} archivos  [{m["tipo"]}, {m["donde"]}]  {m["nota"]}')
    return 0


def history_lines(limit=200):
    """Líneas del registro de esta herramienta, más nuevas primero, sin el nombre de la herramienta."""
    try:
        with open(common.LOGF, encoding='utf-8', errors='replace') as f:
            rows = [x.rstrip('\n') for x in f if f' {common.TOOL} ' in x]
    except OSError:
        return []
    return [x.replace(f' {common.TOOL} ', ' ', 1) for x in reversed(rows)][:limit]


def cmd_historial(a):
    rows = history_lines()
    for x in rows or ['Sin registros.']:
        print(x)
    return 0


def under(touched, prefix):
    """Was anything at or below `prefix` restored?"""
    return any(t == prefix or t.startswith(prefix + '/') for t in touched)


def cmd_restaurar(a):
    c = read_config()
    m = find(c, a.id)
    tar = os.path.join(m['dir'], m['id'] + '.tar.gz')
    if sha256(tar) != m['sha256']:
        raise ValueError(f'el punto {m["id"]} está dañado (la suma de control no coincide): no se restaura')
    names = [x for x in run(['tar', '-tzf', tar]).stdout.splitlines() if x and not x.endswith('/')]
    touched = ['/' + x.lstrip('./') for x in names]
    confirm(a, '\n'.join([f'Se repondrán {len(names)} archivos de {m["fecha"]} ({m["nota"] or "sin nota"}) sobre los actuales. '
                          'Los cambios hechos después en esos archivos se pierden.',
                          *(text for prefix, text in AVISOS.items() if under(touched, prefix))]))
    prev = make_point(c, f'antes de restaurar {m["id"]}', 'previo')
    print(f'punto previo {prev["id"]} guardado: sirve para deshacer esta restauración')
    r = run(['tar', '--acls', '--xattrs', '--numeric-owner', '-xzpf', tar, '-C', ROOT])
    if r.returncode:
        raise ValueError(f'tar falló al reponer: {(r.stderr or r.stdout).strip()[:300]}. Para volver: wv-restaurar restaurar {prev["id"]}')
    log(f'restaurar {m["id"]} previo={prev["id"]} archivos={len(names)}')
    warn = []
    for prefix, cmds in AFTER:
        if not under(touched, prefix):
            continue
        for cmd in cmds:
            r = run(cmd)
            if r.returncode:
                warn.append(f'{" ".join(cmd)} falló: {(r.stderr or r.stdout).strip()[:200]}')
                break
    print(f'ok: {len(names)} archivos repuestos desde {m["id"]}')
    for w in warn:
        print(f'note: {w}. Para volver al estado anterior: wv-restaurar restaurar {prev["id"]}')
    if any(under(touched, p) for p in REBOOT):
        print('note: se repusieron archivos de red, arranque o seguridad: reinicie el servidor para que apliquen')
    print('Después: wv-aide review y wv-aide accept (los archivos repuestos aparecen como cambios) y wv-vpn check')
    return 1 if warn else 0


def cmd_quitar(a):
    c = read_config()
    m = find(c, a.id)
    confirm(a, f'Se borrará el punto {m["id"]} ({m["fecha"]}, {m["nota"] or "sin nota"}).')
    drop(m)
    log(f'quitar {m["id"]}')
    print(f'ok: punto {m["id"]} borrado')
    return 0


def json_data(a, text):
    if a.cmd == 'historial':
        return {'registros': history_lines()}
    if a.cmd != 'listar':
        return None
    c = read_config()
    d = main_dir(c)
    try:
        free = shutil.disk_usage(d if os.path.isdir(d) else os.path.dirname(d) or '/').free
    except OSError:
        free = None
    return {'carpeta': d, 'donde': where(d), 'disco_de_datos': data_disk(), 'libre_bytes': free, 'conservar': c['keep'], 'total_bytes': sum(m['bytes'] for m in POINTS),
            'puntos': [{k: m[k] for k in ('id', 'fecha', 'usuario', 'nota', 'tipo', 'archivos', 'bytes', 'donde')} for m in POINTS]}


def main(argv=None):
    ap = argparse.ArgumentParser(prog='wv-restaurar', description='Puntos de restauración de la configuración')
    sp = ap.add_subparsers(dest='cmd', required=True)
    shared = argparse.ArgumentParser(add_help=False)
    shared.add_argument('--json', action='store_true', help='un solo objeto JSON (para la app): ok, datos, salida')
    shared.add_argument('--yes', action='store_true', help='sin pregunta de confirmación')
    p = sp.add_parser('crear', help='guardar un punto de restauración', parents=[shared])
    p.add_argument('--nota', default='', help='para qué se crea (hasta 120 caracteres)')
    p.set_defaults(fn=cmd_crear)
    sp.add_parser('listar', help='ver los puntos guardados', parents=[shared]).set_defaults(fn=cmd_listar)
    sp.add_parser('historial', help='ver quién creó, restauró o borró puntos', parents=[shared]).set_defaults(fn=cmd_historial)
    p = sp.add_parser('restaurar', help='reponer la configuración de un punto', parents=[shared])
    p.add_argument('id')
    p.set_defaults(fn=cmd_restaurar)
    p = sp.add_parser('quitar', help='borrar un punto', parents=[shared])
    p.add_argument('id')
    p.set_defaults(fn=cmd_quitar)
    a = ap.parse_args(argv)
    fn = a.fn

    def run_command(a):
        try:
            rc = fn(a)
        except (ValueError, KeyError, OSError) as e:
            die(str(e))
        if rc:
            sys.exit(rc)
    a.fn = run_command
    common.start(a.json, lock=a.cmd not in ('listar', 'historial'))
    if a.json:
        common.run_json(a, json_data)
    a.fn(a)


if __name__ == '__main__':
    main()
