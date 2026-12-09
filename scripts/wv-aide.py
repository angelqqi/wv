#!/usr/bin/env python3
"""wv-aide: file integrity (front-end of AIDE). It never blocks or repairs anything.
Install on VM: /usr/local/sbin/wv-aide (root:root 750). Run as root.
Settings (JSON, editable by hand): /etc/wv-vpn/aide.json. After editing it: `wv-aide apply`,
then update the baseline (`review` + `accept`) if the watched paths changed.
Everything specific to AIDE lives here; wv-vpn only calls `health` and wv-app only calls the subcommands.
The baseline (aide.db) changes only with `init` (first time) or `accept` (after a `review`).
"""
import argparse, datetime as dt, glob, hashlib, json, os, pwd, re, shutil, subprocess, sys

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))
import wv_common as common  # noqa: E402
from wv_common import die, log, who, write  # noqa: E402

common.TOOL = 'wv-aide'

ETC = '/etc/wv-vpn'
CONFIG = '/etc/aide/aide.conf'
DB_DIR = '/var/lib/aide'
LOG_DIR = '/var/log/wv-aide'
STATE_DIR = '/var/lib/wv-aide'
TIMER_DROPIN = '/etc/systemd/system/dailyaidecheck.timer.d/wv.conf'
KEY_RULES = '/etc/audit/rules.d/62-wv-ssh-keys.rules'
AIDE = '/usr/bin/aide'
AIDE_USER = '_aide'
TIMER = 'dailyaidecheck.timer'
# la comparación diaria de Ubuntu (dailyaidecheck) deja su resultado solo en sus registros; esta segunda tarea compara también
# y guarda lo encontrado para que la app y `health --cached` lo muestren sin comparar de nuevo
DAILY_SERVICE = '/etc/systemd/system/wv-aide-diario.service'
DAILY_TIMER_FILE = '/etc/systemd/system/wv-aide-diario.timer'
DAILY_TIMER = 'wv-aide-diario.timer'
REVIEW_MINUTES = 60          # a reviewed candidate can be accepted this long
KEEP_REPORTS = 20
SHOWN_PATHS = 5              # per group in the short summary

MARK = '# managed by wv-aide apply (settings: /etc/wv-vpn/aide.json). Do not edit here.'
# what is compared. No modification times for configuration: rewriting a file with the same content is not a change.
ATTRS = {'content': 'p+u+g+ftype+l+s+sha512+acl+xattrs',
         'perms': 'p+u+g+ftype+acl+xattrs',
         'tools': 'p+i+n+u+g+s+b+acl+xattrs+sha512'}          # CIS 6.3.3
KINDS = {'added': 'Agregados', 'removed': 'Eliminados', 'changed': 'Modificados'}


def now():
    return dt.datetime.now().astimezone()


def run(cmd):
    try:
        return subprocess.run(cmd, capture_output=True, text=True, errors='replace')
    except OSError as e:
        return subprocess.CompletedProcess(cmd, 127, '', str(e))


def must(cmd):
    r = run(cmd)
    if r.returncode:
        raise ValueError(f"{' '.join(cmd)}: {(r.stderr or r.stdout).strip()}")
    return r.stdout


# ---------- configuration ----------
def config_path():
    return os.path.join(ETC, 'aide.json')


def check_path(p, what):
    # `*` stands for one path component; spaces and `@` have a special meaning for AIDE
    if not isinstance(p, str) or not re.fullmatch(r'/[A-Za-z0-9_.+*/-]+', p) or '//' in p or p.endswith('/') \
            or '..' in p.split('/') or not p.split('/')[1].strip('*'):
        raise ValueError(f'aide.json: {what}: ruta no válida: {p!r} (absoluta, sin espacios ni "/" final)')


def validate(data):
    if not isinstance(data, dict):
        raise ValueError('aide.json: debe ser un objeto { ... }')
    wanted = {'check_in_wv_check', 'daily_time', 'random_delay_minutes', 'groups', 'exclude'}
    if set(data) != wanted:
        raise ValueError('aide.json: las claves son: ' + ', '.join(sorted(wanted)))
    if not isinstance(data['check_in_wv_check'], bool):
        raise ValueError('aide.json: "check_in_wv_check" debe ser true o false')
    if not isinstance(data['daily_time'], str) or not re.fullmatch(r'([01]\d|2[0-3]):[0-5]\d', data['daily_time']):
        raise ValueError('aide.json: "daily_time" debe tener la forma "HH:MM"')
    if type(data['random_delay_minutes']) is not int or not 0 <= data['random_delay_minutes'] <= 720:
        raise ValueError('aide.json: "random_delay_minutes" debe ser un número de 0 a 720')
    if not isinstance(data['groups'], list) or not data['groups']:
        raise ValueError('aide.json: "groups" debe ser una lista con al menos un grupo')
    seen = set()
    for g in data['groups']:
        if not isinstance(g, dict) or set(g) != {'name', 'title', 'attrs', 'enabled', 'paths'}:
            raise ValueError('aide.json: cada grupo tiene name, title, attrs, enabled y paths')
        name = g['name']
        if not isinstance(name, str) or not re.fullmatch(r'[a-z][a-z0-9-]{0,30}', name) or name in seen:
            raise ValueError(f'aide.json: nombre de grupo no válido o repetido: {name!r}')
        seen.add(name)
        if g['attrs'] not in ATTRS:
            raise ValueError(f'aide.json: grupo {name}: "attrs" admite: ' + ', '.join(ATTRS))
        if not isinstance(g['title'], str) or not isinstance(g['enabled'], bool) or not isinstance(g['paths'], list):
            raise ValueError(f'aide.json: grupo {name}: title es texto, enabled true/false, paths una lista')
        for p in g['paths']:
            check_path(p, f'grupo {name}')
    if not isinstance(data['exclude'], list):
        raise ValueError('aide.json: "exclude" debe ser una lista')
    for p in data['exclude']:
        check_path(p, 'exclude')
    if not any(g['enabled'] and g['paths'] for g in data['groups']):
        raise ValueError('aide.json: no queda ninguna ruta vigilada')
    return data


def read_config():
    try:
        with open(config_path(), encoding='utf-8') as f:
            return validate(json.load(f))
    except OSError as e:
        raise ValueError(f'{config_path()}: no se puede leer ({e.strerror})')
    except json.JSONDecodeError as e:
        raise ValueError(f'aide.json: JSON mal escrito en la línea {e.lineno}: {e.msg}')


def regex(path):
    return re.sub(r'([.+])', r'\\\1', path).replace('*', '[^/]*')


def render(c, db_out='aide.db.new'):
    """aide.conf from the JSON settings."""
    out = [MARK, f'database_in=file:{DB_DIR}/aide.db', f'database_out=file:{DB_DIR}/{db_out}',
           f'database_new=file:{DB_DIR}/{db_out}', 'gzip_dbout=yes', 'report_url=stdout', '']
    out += [f'WV{name.upper()} = {attrs}' for name, attrs in ATTRS.items()]
    out.append('')
    out += [f'!{regex(p)}(/|$)' for p in c['exclude']]
    for g in c['groups']:
        if not g['enabled']:
            continue
        out += ['', f"# {g['name']}"]
        for p in g['paths']:
            # audit tools: literal attribute list and exact file, as the CIS audit looks for it
            out.append(f"{regex(p)}$ {ATTRS['tools']}" if g['attrs'] == 'tools'
                       else f"{regex(p)}(/|$) WV{g['attrs'].upper()}")
    return '\n'.join(out) + '\n'


# ---------- files and state ----------
def read_text(path):
    try:
        with open(path, encoding='utf-8') as f:
            return f.read()
    except OSError:
        return ''


def sha(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for block in iter(lambda: f.read(1 << 20), b''):
            h.update(block)
    return h.hexdigest()


def load_state():
    try:
        return json.loads(read_text(os.path.join(STATE_DIR, 'state.json')) or '{}')
    except ValueError:
        return {}


def save_state(state):
    write(os.path.join(STATE_DIR, 'state.json'), json.dumps(state, indent=2) + '\n', 0o600)


def history(text):
    line = f"{now():%Y-%m-%d %H:%M:%S} {who()} {text}"
    fd = os.open(os.path.join(LOG_DIR, 'history.log'), os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o640)
    with os.fdopen(fd, 'a', encoding='utf-8') as f:
        f.write(line + '\n')
    log(text)


def own_database(path):
    """The daily check runs as the AIDE user: it must be able to read the baseline."""
    user = pwd.getpwnam(AIDE_USER)
    os.chown(path, user.pw_uid, 0)
    os.chmod(path, 0o600)


# ---------- AIDE ----------
def aide(args, config=None):
    return run([AIDE, f'--config={config or CONFIG}', *args])


def parse_report(text):
    """{'added': [paths], 'removed': [...], 'changed': [...]} from an AIDE report."""
    found = {k: [] for k in KINDS}
    section = None
    for line in text.splitlines():
        m = re.fullmatch(r'(Added|Removed|Changed) entries:\s*', line)
        if m:
            section = m[1].lower()
        elif line.startswith('Detailed information'):
            section = None
        elif section:
            m = re.match(r'^[^/\s][^:]*:\s*(/.*)$', line)
            if m:
                found[section].append(m[1])
    return found


def result(r):
    """(there are differences, parsed paths). Exit codes 1-7 = differences; anything else but 0 is an error."""
    if not 0 <= r.returncode <= 7:
        tail = '\n'.join((r.stderr or r.stdout).strip().splitlines()[-3:])
        raise ValueError(f'AIDE terminó con error {r.returncode}: {tail}')
    return r.returncode != 0, parse_report(r.stdout)


def group_of(path, c):
    best = ('otros', 0)
    for g in c['groups']:
        for p in g['paths']:
            if g['enabled'] and re.match(regex(p) + '(/|$)', path) and len(p) > best[1]:
                best = (g['title'], len(p))
    return best[0]


def summary(found, c):
    """Short text, one line per group: counts and a few paths."""
    groups = {}
    for kind, paths in found.items():
        for p in paths:
            groups.setdefault(group_of(p, c), []).append((kind, p))
    lines = []
    for title, items in sorted(groups.items()):
        count = ', '.join(f'{sum(k == kind for k, _ in items)} {KINDS[kind].lower()}'
                          for kind in KINDS if any(k == kind for k, _ in items))
        paths = ', '.join(p for _, p in items[:SHOWN_PATHS]) + (', ...' if len(items) > SHOWN_PATHS else '')
        lines.append(f'{title}: {count} ({paths})')
    return lines or ['AIDE informa diferencias: ver el detalle con `sudo wv-aide check`']


ADVICE = ('Para investigar quién y cuándo: sudo ausearch -f <ruta> -i ; en programas y /boot revisar también '
          '/var/log/apt/history.log')


# Webmin writes a temporary line into this file while a terminal is open, so this change alone is normal
WEBMIN_CONF = '/etc/webmin/miniserv.conf'
WEBMIN_NOTE = ('note: cambió ' + WEBMIN_CONF + ': es normal si se abrió una terminal en Webmin (guarda ahí datos temporales); '
               'si nadie la usó, investigue: sudo ausearch -f ' + WEBMIN_CONF + ' -i . Para aceptarlo: sudo wv-aide review y sudo wv-aide accept')


def database():
    return os.path.join(DB_DIR, 'aide.db')


# ---------- commands ----------
def key_rules():
    """auditd cannot use wildcards: one watch per existing .ssh directory."""
    out = ['# generated by wv-aide apply: SSH keys of every account that has a .ssh directory']
    for d in sorted(glob.glob('/home/*/.ssh') + glob.glob('/root/.ssh')):
        out.append(f'-a always,exit -F arch=b64 -F dir={d}/ -F perm=wa -k wv-keys')
    return '\n'.join(out) + '\n'


def timer_dropin(c):
    return (MARK + '\n[Timer]\nOnCalendar=\n' + f"OnCalendar=*-*-* {c['daily_time']}:00\n"
            f"RandomizedDelaySec={c['random_delay_minutes']}min\n")


def daily_service():
    return (MARK + '\n[Unit]\nDescription=Comparar los archivos vigilados y guardar el resultado (wv-aide)\n\n'
            '[Service]\nType=oneshot\nExecStart=/usr/local/sbin/wv-aide health\n')


def daily_timer(c):
    return (MARK + '\n[Unit]\nDescription=Comparación diaria de integridad (wv-aide)\n\n[Timer]\n'
            f"OnCalendar=*-*-* {c['daily_time']}:00\nRandomizedDelaySec={c['random_delay_minutes']}min\nPersistent=true\n\n"
            '[Install]\nWantedBy=timers.target\n')


def cmd_apply(a):
    c = read_config()
    tmp = CONFIG + '.new'
    write(tmp, render(c), 0o644)
    r = aide(['--config-check'], tmp)
    if r.returncode:
        os.remove(tmp)
        raise ValueError('AIDE rechaza la configuración generada: ' + (r.stderr or r.stdout).strip())
    if os.path.exists(CONFIG) and not read_text(CONFIG).startswith(MARK) and not os.path.exists(CONFIG + '.pre-wv'):
        shutil.copy2(CONFIG, CONFIG + '.pre-wv')
    os.replace(tmp, CONFIG)
    os.makedirs(os.path.dirname(TIMER_DROPIN), exist_ok=True)
    write(TIMER_DROPIN, timer_dropin(c), 0o644)
    write(DAILY_SERVICE, daily_service(), 0o644)
    write(DAILY_TIMER_FILE, daily_timer(c), 0o644)
    for cmd in (['systemctl', 'daemon-reload'], ['systemctl', 'enable', TIMER], ['systemctl', 'restart', TIMER],
                ['systemctl', 'enable', DAILY_TIMER], ['systemctl', 'restart', DAILY_TIMER]):
        must(cmd)
    if os.path.isdir(os.path.dirname(KEY_RULES)) and read_text(KEY_RULES) != key_rules():
        write(KEY_RULES, key_rules(), 0o640)
        must(['augenrules', '--load'])
    state = load_state()
    log('apply: configuración aplicada')
    print(f"ok: configuración aplicada; revisión diaria desde las {c['daily_time']}")
    if state.get('baseline') and state['baseline'] != sha(CONFIG):
        print('Cambiaron las rutas vigiladas: actualiza la base (revisar y aceptar).')
    return 0


def need_config():
    c = read_config()
    if read_text(CONFIG) != render(c):
        raise ValueError('aide.json cambió y no se ha aplicado: sudo wv-aide apply')
    return c


def cmd_init(a):
    need_config()
    if os.path.exists(database()):
        raise ValueError('ya existe una base. Para renovarla: wv-aide review y wv-aide accept')
    new = os.path.join(DB_DIR, 'aide.db.new')
    r = aide(['--init'])
    if r.returncode:
        raise ValueError(f'AIDE --init terminó con error {r.returncode}: {(r.stderr or r.stdout).strip()[-400:]}')
    own_database(new)
    os.replace(new, database())
    save_state({'baseline': sha(CONFIG), 'created': now().isoformat(timespec='seconds'), 'by': who()})
    history('base creada (init)')
    print('ok: base creada en ' + database())
    return 0


RESULT = {}      # what the last check/review found, for --json


def cmd_check(a):
    c = need_config()
    if not os.path.exists(database()):
        raise ValueError('no hay base: sudo wv-aide init')
    r = aide(['--check'])
    differ, found = result(r)
    RESULT.update(hay_cambios=differ, conteo={k: len(v) for k, v in found.items()})
    remember(differ, found, c)      # así la pantalla de inicio de la app también avisa tras «Comparar ahora»
    if not differ:
        print('Sin cambios respecto de la base.')
    elif a.summary:
        print('\n'.join(summary(found, c) + [ADVICE]))
    else:
        print(r.stdout.rstrip() + '\n\n' + ADVICE)
    return 0


def cmd_review(a):
    """Compare and build a candidate baseline in one pass: what is accepted later is exactly what was read."""
    c = need_config()
    if not os.path.exists(database()):
        raise ValueError('no hay base: sudo wv-aide init')
    # the temporary configuration must live outside every watched path, or it ends up in the baseline
    tmp, candidate = os.path.join(STATE_DIR, 'review.conf'), os.path.join(DB_DIR, 'wv-candidate.db')
    write(tmp, render(c, 'wv-candidate.db'), 0o644)
    try:
        r = aide(['--update'], tmp)
    finally:
        os.remove(tmp)
    differ, found = result(r)
    state = load_state()
    state.pop('review', None)
    rules_changed = state.get('baseline') != sha(CONFIG)
    RESULT.update(hay_cambios=differ or rules_changed, conteo={k: len(v) for k, v in found.items()}, reglas_cambiadas=rules_changed)
    if not differ and not rules_changed:
        save_state(state)
        print('Sin cambios respecto de la base: no hay nada que aceptar.')
        return 0
    report = os.path.join(LOG_DIR, f'revision-{now():%Y%m%d-%H%M%S}.txt')
    write(report, r.stdout, 0o640)
    for old in sorted(glob.glob(os.path.join(LOG_DIR, 'revision-*.txt')))[:-KEEP_REPORTS]:
        os.remove(old)
    state['review'] = {'sha': sha(candidate), 'at': now().isoformat(timespec='seconds'), 'report': report,
                       'counts': {k: len(v) for k, v in found.items()}}
    save_state(state)
    lines = ['Resumen:'] + (summary(found, c) if differ else ['sin diferencias; cambiaron las reglas'])
    lines += ['', f'Informe completo: {report}', ADVICE, '',
              f'Si TODO tiene explicación: sudo wv-aide accept (dentro de {REVIEW_MINUTES} minutos).', '', r.stdout.rstrip()]
    print('\n'.join(lines))
    return 0


def cmd_accept(a):
    need_config()
    state = load_state()
    rev = state.get('review')
    candidate = os.path.join(DB_DIR, 'wv-candidate.db')
    if not rev:
        raise ValueError('no hay una revisión pendiente: sudo wv-aide review')
    if now() - dt.datetime.fromisoformat(rev['at']) > dt.timedelta(minutes=REVIEW_MINUTES):
        raise ValueError(f'la revisión tiene más de {REVIEW_MINUTES} minutos: repite wv-aide review')
    if not os.path.exists(candidate) or sha(candidate) != rev['sha']:
        raise ValueError('la base candidata no es la que se revisó: repite wv-aide review')
    shutil.copy2(database(), database() + '.prev')
    own_database(candidate)
    os.replace(candidate, database())
    n = rev['counts']
    state = {'baseline': sha(CONFIG), 'created': now().isoformat(timespec='seconds'), 'by': who()}
    save_state(state)
    history(f"base actualizada: {n['added']} agregados, {n['removed']} eliminados, {n['changed']} modificados; "
            f"informe {rev['report']}")
    print('ok: base actualizada. La anterior queda en ' + database() + '.prev')
    return 0


def cmd_history(a):
    print(read_text(os.path.join(LOG_DIR, 'history.log')).rstrip() or 'Sin registros.')
    return 0


def cmd_show(a):
    c = read_config()
    state = load_state()
    print(f"Base: {'creada o actualizada ' + state['created'][:19].replace('T', ' ') + ' por ' + state['by'] if state.get('created') else 'NO creada'}")
    print(f"Comparar en wv-vpn check: {'sí' if c['check_in_wv_check'] else 'NO'}")
    print(f"Revisión diaria: {c['daily_time']} (+ hasta {c['random_delay_minutes']} min)")
    for g in c['groups']:
        print(f"\n[{'x' if g['enabled'] else ' '}] {g['name']}: {g['title']} ({g['attrs']})")
        for p in g['paths']:
            print('      ' + p)
    print('\nExcluidos:')
    for p in c['exclude']:
        print('      ' + p)
    return 0


def change_config(change):
    with open(config_path(), encoding='utf-8') as f:
        try:
            data = json.load(f)          # a broken file must be fixed by hand, never overwritten
        except json.JSONDecodeError as e:
            raise ValueError(f'aide.json: JSON mal escrito en la línea {e.lineno}: {e.msg}')
    validate(data)
    change(data)
    validate(data)
    write(config_path(), json.dumps(data, ensure_ascii=False, indent=2) + '\n', 0o640)


def find_group(data, name):
    for g in data['groups']:
        if g['name'] == name:
            return g
    raise ValueError(f'no existe el grupo {name}')


def edit_list(items, action, value):
    if action == 'add':
        if value in items:
            raise ValueError(f'ya está en la lista: {value}')
        items.append(value)
    else:
        if value not in items:
            raise ValueError(f'no está en la lista: {value}')
        items.remove(value)


def set_pairs(items):
    """`clave=valor ...` (varios a la vez) o la forma antigua `clave valor`. Devuelve [(clave, valor)]."""
    if '=' in items[0]:
        pairs = [x.partition('=') for x in items]
        if any(not sep or not k for k, sep, _ in pairs):
            raise ValueError('cada cambio va como clave=valor')
        pairs = [(k, v) for k, _, v in pairs]
    elif len(items) == 2:
        pairs = [tuple(items)]
    else:
        raise ValueError('use clave=valor (uno o varios) o clave valor')
    if len({k for k, _ in pairs}) != len(pairs):
        raise ValueError('una clave está repetida')
    return pairs


def set_value(data, key, value):
    if key == 'check_in_wv_check':
        value = {'true': True, 'false': False}.get(value, value)
    elif key == 'random_delay_minutes' and value.isdigit():
        value = int(value)
    elif key != 'daily_time':
        raise ValueError('claves: check_in_wv_check, daily_time, random_delay_minutes')
    data[key] = value


def cmd_edit(a):
    """Edit aide.json (all changes together or none). With --apply the new settings are applied right away;
    if applying fails, aide.json goes back to what it was."""
    old = read_text(config_path())
    pairs = set_pairs(a.items) if a.cmd == 'set' else []

    def change(data):
        if a.cmd == 'set':
            for key, value in pairs:
                set_value(data, key, value)
        elif a.cmd == 'group':
            find_group(data, a.name)['enabled'] = a.state == 'on'
        elif a.cmd == 'path':
            edit_list(find_group(data, a.name)['paths'], a.action, a.path)
        else:
            edit_list(data['exclude'], a.action, a.path)
    change_config(change)
    log(' '.join(str(getattr(a, k)) for k in ('cmd', 'name', 'action', 'state', 'path') if getattr(a, k, None))
        + ''.join(f' {k}={v}' for k, v in pairs) + (' (con apply)' if a.aplicar else ''))
    print('ok: aide.json actualizado' + ('' if a.aplicar else ' (falta aplicar: wv-aide apply)'))
    if a.aplicar:
        try:
            return cmd_apply(a)
        except (ValueError, OSError) as e:
            write(config_path(), old, 0o640)
            try:
                cmd_apply(a)         # leave AIDE's own files as aide.json says again
            except (ValueError, OSError):
                pass
            raise ValueError(f'no se cambió nada: {e}')
    return 0


def remember(differ, found, c):
    """What the last comparison found, kept so screen headers (health --cached) can repeat it without comparing again."""
    if differ and found['changed'] == [WEBMIN_CONF] and not found['added'] and not found['removed']:
        lines = [WEBMIN_NOTE]       # only the file that Webmin itself rewrites: a note, not a problem
    else:
        lines = ['cambios respecto de la base. ' + x for x in summary(found, c)] + [ADVICE] if differ else []
    state = load_state()
    state['last'] = {'at': now().isoformat(timespec='seconds'), 'lines': lines}
    save_state(state)
    return lines


def health(cached=False):
    """cached: do not compare now, repeat what the last comparison found (for screen headers)."""
    try:
        c = read_config()
    except ValueError as e:
        return [str(e)]
    bad = []
    if read_text(CONFIG) != render(c):
        return ['aide.json cambió y no se ha aplicado (sudo wv-aide apply)']
    if read_text(TIMER_DROPIN) != timer_dropin(c):
        bad.append('el horario diario no coincide con aide.json (sudo wv-aide apply)')
    if read_text(DAILY_SERVICE) != daily_service() or read_text(DAILY_TIMER_FILE) != daily_timer(c):
        bad.append('la tarea diaria que guarda el resultado no coincide con aide.json (sudo wv-aide apply)')
    for unit in (TIMER, DAILY_TIMER):
        if run(['systemctl', 'is-active', unit]).stdout.strip() != 'active':
            bad.append(f'{unit} no está activo (sudo wv-aide apply)')
    if os.path.isdir(os.path.dirname(KEY_RULES)) and read_text(KEY_RULES) != key_rules():
        bad.append('hay carpetas .ssh sin vigilar en auditd (sudo wv-aide apply)')
    if not os.path.exists(database()):
        return bad + ['no hay base (sudo wv-aide init)']
    if load_state().get('baseline') != sha(CONFIG):
        bad.append('las rutas vigiladas cambiaron desde que se creó la base (revisar y aceptar)')
    if not c['check_in_wv_check']:
        return bad
    if cached:
        last = load_state().get('last') or {}
        return bad + [f"{x} [comparado {last['at'][:16].replace('T', ' ')}]" for x in last.get('lines', [])]
    try:
        differ, found = result(aide(['--check']))
    except ValueError as e:
        return bad + [str(e)]
    return bad + remember(differ, found, c)


def cmd_health(a):
    for x in health(a.cached):
        print(x)
    return 0


def json_data(a, text):
    """Structured form of the read commands (None = only the lines)."""
    if a.cmd == 'show-config':
        c, state = read_config(), load_state()
        return {'base': {'creada': state['created'], 'por': state['by']} if state.get('created') else None,
                'comparar_en_check': c['check_in_wv_check'],
                'revision_diaria': {'hora': c['daily_time'], 'retraso_max_min': c['random_delay_minutes']},
                'grupos': [{'nombre': g['name'], 'titulo': g['title'], 'atributos': g['attrs'], 'activo': g['enabled'],
                            'rutas': g['paths']} for g in c['groups']],
                'excluidos': c['exclude']}
    if a.cmd in ('check', 'review'):
        return dict(RESULT) if RESULT else None
    if a.cmd == 'health':
        return {'problemas': text.splitlines()}
    if a.cmd == 'history':
        return {'registros': [x for x in text.splitlines() if x != 'Sin registros.']}
    return None


def main(argv=None):
    ap = argparse.ArgumentParser(prog='wv-aide', description='Integridad de archivos (AIDE)')
    sp = ap.add_subparsers(dest='cmd', required=True)
    shared = argparse.ArgumentParser(add_help=False)
    shared.add_argument('--json', action='store_true', help='un solo objeto JSON (para la app): ok, datos, salida')
    simple = {'apply': (cmd_apply, 'aplicar aide.json'), 'init': (cmd_init, 'crear la primera base'),
              'review': (cmd_review, 'comparar y preparar una base candidata'),
              'accept': (cmd_accept, 'aceptar la base candidata revisada'),
              'history': (cmd_history, 'quién creó o actualizó la base'),
              'show-config': (cmd_show, 'mostrar qué se vigila')}
    for name, (fn, text) in simple.items():
        sp.add_parser(name, help=text, parents=[shared]).set_defaults(fn=fn)
    p = sp.add_parser('health', help='problemas (para wv-vpn check)', parents=[shared])
    p.add_argument('--cached', action='store_true', help='usar la última comparación')
    p.set_defaults(fn=cmd_health)
    p = sp.add_parser('check', help='comparar con la base (no cambia nada)', parents=[shared])
    p.add_argument('--summary', action='store_true')
    p.set_defaults(fn=cmd_check)
    p = sp.add_parser('set', help='cambiar un valor de aide.json', parents=[shared])
    p.add_argument('items', nargs='+', help='clave=valor (varios) o clave valor')
    p.set_defaults(fn=cmd_edit)
    p = sp.add_parser('group', help='activar o desactivar un grupo', parents=[shared])
    p.add_argument('name')
    p.add_argument('state', choices=('on', 'off'))
    p.set_defaults(fn=cmd_edit)
    p = sp.add_parser('path', help='agregar o quitar una ruta de un grupo', parents=[shared])
    p.add_argument('action', choices=('add', 'del'))
    p.add_argument('name')
    p.add_argument('path')
    p.set_defaults(fn=cmd_edit)
    p = sp.add_parser('exclude', help='agregar o quitar una exclusión', parents=[shared])
    p.add_argument('action', choices=('add', 'del'))
    p.add_argument('path')
    p.set_defaults(fn=cmd_edit)
    for name in ('set', 'group', 'path', 'exclude'):
        sp.choices[name].add_argument('--apply', dest='aplicar', action='store_true', help='aplicar enseguida (todo o nada)')
    a = ap.parse_args(argv)
    changes = a.cmd in ('apply', 'init', 'review', 'accept', 'set', 'group', 'path', 'exclude')
    fn = a.fn

    def run_command(a):
        try:
            rc = fn(a)
        except (ValueError, KeyError, OSError) as e:
            die(str(e))
        if rc:
            sys.exit(rc)
    a.fn = run_command
    common.start(a.json, lock=changes)
    try:
        for d in (LOG_DIR, STATE_DIR):
            os.makedirs(d, mode=0o750, exist_ok=True)
    except OSError as e:
        die(str(e))
    if a.json:
        common.run_json(a, json_data)
    a.fn(a)


if __name__ == '__main__':
    main()
