#!/usr/bin/env python3
"""wv-access: access records, reports and off-hours alerts. It never blocks anybody.
Install on VM: /usr/local/sbin/wv-access (root:root 750). Run as root.
Sources: journal (SSH, console, Webmin, OpenVPN) + Samba authentication log.
Settings (JSON, editable by hand): /etc/wv-vpn/access.json, mail.json, holidays.json.
An invalid file never stops the alerts: the last valid copy is used and a warning is raised.
Mail is sent by wv-mail (separate tool). After changing the frequency, mail port or enabling mail: `wv-access apply`.
"""
import argparse, datetime as dt, getpass, gzip, glob, json, os, re, shutil, socket, string, subprocess, sys, syslog

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))
import wv_common as common  # noqa: E402
from wv_common import die, log, write  # noqa: E402

common.TOOL = 'wv-access'

ETC = '/etc/wv-vpn'
STATE_DIR = '/var/lib/wv-access'
EVENT_LOG = '/var/log/wv-access.log'
SAMBA_LOG = '/var/log/samba/log.smbd'
SECRET = '/etc/wv-vpn/mail.secret'
WVMAIL = '/usr/local/sbin/wv-mail'
WVVPN = '/usr/local/sbin/wv-vpn'
REPORT_DIR = '/root/wv-access-reports'
UNIT_DIR = '/etc/systemd/system'
AUDIT_DIR = '/var/log/audit'
AUDITD_CONF = '/etc/audit/auditd.conf'
SPACE_LEFT_MB = 75                      # used if auditd.conf has no numeric space_left
QUEUE_MAX = 200
MAIL_LINES = 100
STUCK_HOURS = 1

SOURCES = {'ssh': 'SSH', 'console': 'Consola', 'webmin': 'Webmin', 'vpn': 'VPN', 'samba': 'Samba'}
DAYS = ('lun', 'mar', 'mie', 'jue', 'vie', 'sab', 'dom')
ACCESS_DEFAULTS = {'interval_minutes': 5, 'workdays': ['lun', 'mar', 'mie', 'jue', 'vie'],
                   'start': '08:00', 'end': '19:00', 'daily_time': '08:00',
                   'daily_summary': False, 'daily_check': True}
HOLIDAY_DEFAULTS = {'holidays': {}}
# Every mail text lives in /etc/wv-vpn/mail-messages.json (the shipped copy is configs/access/mail-messages.json).
# Fields allowed in each template ({host} and {fecha} are always available). These defaults only apply
# to a key missing from the file or when the file has never been valid.
MESSAGE_FIELDS = {
    'fuera_de_horario': {'n', 'lineas'}, 'resumen_diario': {'informe'}, 'revision_diaria': {'detalle'},
    'error_configuracion': {'errores'}, 'poco_espacio': {'libre', 'limite', 'carpeta'},
    'cert_vence': {'estado', 'dias', 'vence'}, 'claves_vencen': {'lista'}, 'prueba_correo': set(), 'pie': set()}
MESSAGE_DEFAULTS = {
    'fuera_de_horario': {'asunto': '[{host}] {n} acceso(s) fuera de horario',
                         'cuerpo': ['Accesos fuera de horario en este servidor:', '', '{lineas}', '',
                                    'Aviso informativo: no se bloqueó nada. Informe completo: sudo wv-app > Vigilancia > Accesos.']},
    'resumen_diario': {'asunto': '[{host}] Resumen diario de accesos', 'cuerpo': ['{informe}']},
    'revision_diaria': {'asunto': '[{host}] Revisión diaria: hay avisos', 'cuerpo': ['{detalle}']},
    'error_configuracion': {'asunto': '[{host}] Error de configuración o lectura',
                            'cuerpo': ['{errores}', '', 'Se sigue usando la última configuración válida.']},
    'poco_espacio': {'asunto': '[{host}] Queda poco espacio en disco para la auditoría',
                     'cuerpo': ['Quedan {libre} MB libres donde auditd guarda sus registros ({carpeta}); el aviso es bajo {limite} MB.',
                                'Libera espacio: si sigue bajando, la auditoría se suspende.']},
    'cert_vence': {'asunto': '[{host}] Certificado de la VPN: {estado}',
                   'cuerpo': ['Certificado del servidor VPN: {estado}. Fecha de vencimiento: {vence} (días restantes: {dias}).',
                              'Si vence, nadie podrá conectarse. Para renovarlo sin cortar a nadie:',
                              'sudo wv-app > Servidor > Certificado de la VPN (o la guía de renovación).']},
    'claves_vencen': {'asunto': '[{host}] Claves por vencer',
                      'cuerpo': ['Claves que vencen pronto o ya vencieron (usuario, tipo, fecha, días restantes):', '', '{lista}', '',
                                 'Avisa a la persona y entrégale una clave nueva antes de la fecha. Este aviso se repite cada semana',
                                 'mientras la clave no se renueve: sudo wv-app > Personas.']},
    'prueba_correo': {'asunto': '[{host}] Prueba de correo', 'cuerpo': ['Prueba de Watchtower Vault, {fecha}.']},
    'pie': {'cuerpo': ['Generado: {fecha}']}}
MESSAGES = MESSAGE_DEFAULTS             # replaced by scan() / test-mail with the file's content


def now():
    return dt.datetime.now().astimezone()


def run(cmd, inp=None):
    try:
        return subprocess.run(cmd, input=inp, capture_output=True, text=True, errors='replace')
    except OSError as e:
        return subprocess.CompletedProcess(cmd, 127, '', str(e))


def note(msg):
    syslog.openlog('wv-access')
    syslog.syslog(msg)


# ---------- configuration ----------
def valid_time(v):
    return isinstance(v, str) and re.fullmatch(r'([01]\d|2[0-3]):[0-5]\d', v) is not None


def validate_access(data):
    if not isinstance(data, dict):
        raise ValueError('access.json: debe ser un objeto { ... }')
    unknown = sorted(set(data) - set(ACCESS_DEFAULTS))
    if unknown:
        raise ValueError('access.json: claves desconocidas: ' + ', '.join(unknown))
    c = {**ACCESS_DEFAULTS, **data}
    if type(c['interval_minutes']) is not int or not 1 <= c['interval_minutes'] <= 1440:
        raise ValueError('access.json: "interval_minutes" debe ser un número de 1 a 1440')
    if not isinstance(c['workdays'], list) or not all(x in DAYS for x in c['workdays']):
        raise ValueError('access.json: "workdays" admite: ' + ', '.join(DAYS))
    for key in ('start', 'end', 'daily_time'):
        if not valid_time(c[key]):
            raise ValueError(f'access.json: "{key}" debe tener la forma "HH:MM"')
    if c['start'] >= c['end']:
        raise ValueError('access.json: "start" debe ser anterior a "end"')
    for key in ('daily_summary', 'daily_check'):
        if not isinstance(c[key], bool):
            raise ValueError(f'access.json: "{key}" debe ser true o false')
    return c


def template_fields(text):
    """Field names used by a template; ValueError on anything but plain {name} (no {a.b}, {a[0]}, {a!r}, {a:>5})."""
    names = set()
    try:
        parts = list(string.Formatter().parse(text))
    except ValueError as e:
        raise ValueError('llaves {} mal escritas (' + str(e) + ')')
    for _, name, spec, conv in parts:
        if name is None:
            continue
        if not re.fullmatch(r'[a-z_]+', name) or spec or conv:
            raise ValueError(f'solo se admite {{nombre}}, no {{{name}{"!" + conv if conv else ""}{":" + spec if spec else ""}}}')
        names.add(name)
    return names


def validate_messages(data):
    """Complete set of mail templates (missing keys take the defaults) or ValueError for the admin."""
    if not isinstance(data, dict):
        raise ValueError('mail-messages.json: debe ser un objeto { ... }')
    unknown = sorted(set(data) - set(MESSAGE_FIELDS))
    if unknown:
        raise ValueError('mail-messages.json: mensajes desconocidos: ' + ', '.join(unknown))
    out = {}
    for key, default in MESSAGE_DEFAULTS.items():
        entry = data.get(key, default)
        if not isinstance(entry, dict) or set(entry) - set(default) or set(default) - set(entry):
            raise ValueError(f'mail-messages.json: "{key}" debe tener exactamente: ' + ', '.join(default))
        allowed = MESSAGE_FIELDS[key] | {'host', 'fecha'}
        item = {}
        for part, text in entry.items():
            if isinstance(text, list) and all(isinstance(x, str) for x in text):
                text = '\n'.join(text)
            if not isinstance(text, str) or not text.strip():
                raise ValueError(f'mail-messages.json: "{key}.{part}" debe ser texto (o una lista de líneas) y no estar vacío')
            if part == 'asunto' and '\n' in text:
                raise ValueError(f'mail-messages.json: "{key}.asunto" debe ser una sola línea')
            try:
                bad = template_fields(text) - allowed
            except ValueError as e:
                raise ValueError(f'mail-messages.json: "{key}.{part}": {e}')
            if bad:
                raise ValueError(f'mail-messages.json: "{key}.{part}" usa {{{sorted(bad)[0]}}}; se admite: '
                                 + ', '.join('{' + x + '}' for x in sorted(allowed)))
            item[part] = text
        out[key] = item
    return out


def render(key, **values):
    """(subject, body) of the template `key` filled in; {host}/{fecha} always available. Body ends with a newline."""
    t = MESSAGES[key]
    values = {'host': socket.gethostname(), 'fecha': stamp(now().isoformat()), **{k: str(v) for k, v in values.items()}}
    subject = ' '.join(t['asunto'].format_map(values).split()) if 'asunto' in t else ''
    return subject, t['cuerpo'].format_map(values).rstrip('\n') + '\n'


def validate_holidays(data):
    if not isinstance(data, dict) or set(data) != {'holidays'} or not isinstance(data['holidays'], dict):
        raise ValueError('holidays.json: la forma es {"holidays": {"AAAA-MM-DD": "nombre"}}')
    for day, name in data['holidays'].items():
        try:
            if not re.fullmatch(r'\d{4}-\d\d-\d\d', day) or not isinstance(name, str):
                raise ValueError
            dt.date.fromisoformat(day)
        except ValueError:
            raise ValueError(f'holidays.json: entrada no válida: {day!r}')
    return data


def mail_tool(*args, inp=None):
    return run([WVMAIL, *args], inp)


def read_json(path):
    try:
        with open(path, encoding='utf-8') as f:
            return json.load(f)
    except OSError as e:
        raise ValueError(f'{path}: no se puede leer ({e.strerror})')
    except json.JSONDecodeError as e:
        raise ValueError(f'{path}: JSON mal escrito en la línea {e.lineno}: {e.msg}')


def write_json(path, data, mode=0o600):
    write(path, json.dumps(data, ensure_ascii=False, indent=2) + '\n', mode)


def load_config(name, validate, defaults, errors, optional=False):
    """Current file if valid (and keep a copy); otherwise the last valid copy, else the defaults.
    optional: a file that does not exist is not an error (the defaults apply)."""
    good = os.path.join(STATE_DIR, 'good-' + name)
    if optional and not os.path.exists(os.path.join(ETC, name)):
        return validate(dict(defaults))
    try:
        c = validate(read_json(os.path.join(ETC, name)))
        write_json(good, c)
        return c
    except ValueError as e:
        errors.append(str(e))
    try:
        return validate(read_json(good))
    except ValueError:
        return validate(dict(defaults))


def mail_config(errors):
    """(path of the mail settings to use or None, settings as dict)."""
    path, good = os.path.join(ETC, 'mail.json'), os.path.join(STATE_DIR, 'good-mail.json')
    r = mail_tool('check-config', '--config', path)
    if r.returncode == 0:
        data = read_json(path)
        write_json(good, data)
        return path, data
    errors.append((r.stderr or r.stdout).replace('ERROR: ', '').strip() or 'wv-mail no responde')
    try:
        return good, read_json(good)
    except ValueError:
        return None, {}


# ---------- off hours ----------
def off_reason(when, access, holidays):
    """None inside working hours, else why it is outside. Start included, end excluded."""
    when = when.astimezone()
    day = when.date().isoformat()
    if day in holidays['holidays']:
        return 'feriado: ' + holidays['holidays'][day]
    if DAYS[when.weekday()] not in access['workdays']:
        return 'día no laboral'
    if not access['start'] <= when.strftime('%H:%M') < access['end']:
        return 'fuera de horario'
    return None


# ---------- parsers ----------
def event(src, when, user, ip, ok):
    return {'ts': when.astimezone().isoformat(timespec='seconds'), 'src': src, 'user': user, 'ip': ip, 'ok': ok}


JOURNAL_PATTERNS = {
    # identifier: [(regex, ok)] with named groups user (and ip)
    'sshd': [(r'^Accepted \S+ for (?P<user>\S+) from (?P<ip>\S+) port ', True),
             (r'^Failed \S+ for (?:invalid user )?(?P<user>\S+) from (?P<ip>\S+) port ', False),
             (r'^Invalid user (?P<user>\S*) from (?P<ip>\S+)', False)],
    'login': [(r'^pam_unix\(login:session\): session opened for user (?P<user>[^\s(]+)', True),
              (r"^FAILED LOGIN .* FOR '?(?P<user>[^',]+)'?", False)],
    'webmin': [(r'^Successful login as (?P<user>\S+) from (?P<ip>\S+)', True),
               (r'^(?:Invalid|Non-existent|Expired) login as (?P<user>\S+) from (?P<ip>\S+)', False)],
    'openvpn': [(r"(?P<ip>[\d.]+):\d+ TLS: Username/Password authentication succeeded for username '(?P<user>[^']+)'", True),
                (r"AUTH-PAM: BACKGROUND: user '(?P<user>[^']+)' failed to authenticate", False)],
}
JOURNAL_PATTERNS['sshd-session'] = JOURNAL_PATTERNS['sshd']


def parse_journal(entry):
    """One `journalctl -o json` entry -> event or None."""
    ident, msg = entry.get('SYSLOG_IDENTIFIER'), entry.get('MESSAGE')
    if not isinstance(msg, str) or ident not in JOURNAL_PATTERNS:
        return None
    # anybody with a shell can write to the journal with any identifier: accept only the real services
    if ident == 'openvpn':
        if not str(entry.get('_SYSTEMD_UNIT', '')).startswith('openvpn'):
            return None
    elif entry.get('_UID') != '0':
        return None
    for regex, ok in JOURNAL_PATTERNS[ident]:
        m = re.search(regex, msg)
        if m:
            g = m.groupdict()
            when = dt.datetime.fromtimestamp(int(entry['__REALTIME_TIMESTAMP']) / 1e6).astimezone()
            src = {'sshd': 'ssh', 'sshd-session': 'ssh', 'login': 'console', 'webmin': 'webmin', 'openvpn': 'vpn'}[ident]
            return event(src, when, g['user'], g.get('ip') or ('local' if src == 'console' else '-'), ok)
    return None


MONTHS = {n: i % 12 + 1 for i, n in enumerate(
    'ene feb mar abr may jun jul ago sep oct nov dic jan feb mar apr may jun jul aug sep oct nov dec'.split())}
SAMBA_RE = re.compile(
    r'Auth: \[.*? user \[[^\]]*\]\\\[(?P<user>[^\]]+)\] at \[\S+ (?P<d>\d\d?) (?P<mon>[A-Za-z]{3})\.? (?P<y>\d{4}) '
    r'(?P<time>\d\d:\d\d:\d\d)(?:\.\d+)? (?P<tz>[+-]\d\d(?:\d\d)?)\] .*?status \[(?P<status>\w+)\]'
    r'.*?remote host \[ipv[46]:(?P<ip>.+?):\d+\]')


def parse_samba(line):
    m = SAMBA_RE.search(line)
    if not m or m['mon'].lower() not in MONTHS:
        return None
    tz = m['tz']
    offset = dt.timedelta(hours=int(tz[1:3]), minutes=int(tz[3:] or 0)) * (-1 if tz[0] == '-' else 1)
    h, mi, s = map(int, m['time'].split(':'))
    when = dt.datetime(int(m['y']), MONTHS[m['mon'].lower()], int(m['d']), h, mi, s, tzinfo=dt.timezone(offset))
    return event('samba', when, m['user'], m['ip'], m['status'] == 'NT_STATUS_OK')


def journal_events(state):
    cmd = ['journalctl', '--no-pager', '-o', 'json']
    for ident in JOURNAL_PATTERNS:
        cmd += ['-t', ident]
    cursor = state.get('cursor')
    last = state.get('last_scan')
    since = f'@{int(dt.datetime.fromisoformat(last).timestamp())}' if last else '-10min'
    cmd += ['--after-cursor', cursor] if cursor else ['--since', since]
    r = run(cmd)
    if r.returncode:
        raise RuntimeError('journalctl: ' + r.stderr.strip())
    found = []
    for line in r.stdout.splitlines():
        try:
            entry = json.loads(line)
        except json.JSONDecodeError:
            continue
        state['cursor'] = entry.get('__CURSOR', state.get('cursor'))
        e = parse_journal(entry)
        if e and e not in found:        # Webmin writes some lines twice
            found.append(e)
    return found


def samba_events(state):
    """New complete lines since the last run. First run: start at the end (no alerts about the past)."""
    try:
        f = open(SAMBA_LOG, 'rb')
    except FileNotFoundError:
        return []
    with f:
        st = os.fstat(f.fileno())
        pos = state.get('samba_pos')
        if pos is None:
            state.update(samba_pos=st.st_size, samba_inode=st.st_ino)
            return []
        if st.st_ino != state.get('samba_inode') or st.st_size < pos:    # rotated or truncated
            pos = 0
        f.seek(pos)
        data = f.read()
    end = data.rfind(b'\n') + 1
    state.update(samba_pos=pos + end, samba_inode=st.st_ino)
    lines = data[:end].decode('utf-8', 'replace').splitlines()
    return [e for e in map(parse_samba, lines) if e]


# ---------- records and alerts ----------
def append_events(events):
    fd = os.open(EVENT_LOG, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o640)
    with os.fdopen(fd, 'a', encoding='utf-8') as f:
        for e in events:
            f.write(json.dumps(e, ensure_ascii=False) + '\n')


def group(events):
    """One line per (source, user, address): count, first and last time."""
    out = {}
    for e in sorted(events, key=lambda x: x['ts']):
        g = out.setdefault((e['src'], e['user'], e['ip'], e['ok']), {**e, 'n': 0, 'last': e['ts']})
        g['n'] += 1
        g['last'] = e['ts']
    return list(out.values())


def stamp(ts):
    return ts[:10] + ' ' + ts[11:19]


def line_of(g):
    text = f"{stamp(g['ts'])}  {SOURCES[g['src']]:<8} {g['user']:<16} {g['ip']:<16}"
    if not g['ok']:
        text += ' FALLIDO'
    if g['n'] > 1:
        text += f" x{g['n']} (último {g['last'][11:19]})"
    if g.get('off'):
        text += f" [{g['off']}]"
    return text.rstrip()


def alert_lines(events):
    lines = [line_of(g) for g in group(events)]
    if len(lines) > MAIL_LINES:
        lines = lines[:MAIL_LINES] + [f'... y {len(lines) - MAIL_LINES} líneas más (ver el informe en el servidor)']
    return '\n'.join(lines)


def enqueue(state, key, mail_on, **values):
    """Render the template `key` now (so a later edit of the file does not change what is already waiting)."""
    subject, body = render(key, **values)
    note(subject)
    if mail_on:
        state.setdefault('queue', []).append(
            {'ts': now().isoformat(timespec='seconds'), 'subject': subject, 'body': body + '\n' + render('pie')[1]})
        del state['queue'][:-QUEUE_MAX]


def flush(state, mail_path):
    while state.get('queue'):
        item = state['queue'][0]
        r = mail_tool('send', '--subject', item['subject'], '--config', mail_path, inp=item['body'])
        if r.returncode:
            state['mail_error'] = r.stderr.strip()[-300:]
            note('correo no enviado (se reintentará): ' + state['mail_error'])
            return
        state['queue'].pop(0)
        save_state(state)
    state.pop('mail_error', None)


def state_path():
    return os.path.join(STATE_DIR, 'state.json')


def load_state():
    try:
        return read_json(state_path())
    except ValueError:
        return {}


def save_state(state):
    try:
        write_json(state_path(), state)
    except OSError as e:                # disk full: still try to send what is in memory
        note(f'no se pudo guardar el estado: {e.strerror}')


def space_check(state, mail_on):
    """Free space where auditd writes, against its own `space_left` (MB). At most one notice a day.
    Done here, not by an auditd script: that one is run again for every event while space stays low."""
    try:
        with open(AUDITD_CONF, encoding='utf-8') as f:
            found = re.search(r'^\s*space_left\s*=\s*(\d+)\s*$', f.read(), re.M)
        free = shutil.disk_usage(AUDIT_DIR).free // (1024 * 1024)
    except OSError:
        return                          # auditd itself is checked by `wv-vpn check`
    limit = int(found[1]) if found else SPACE_LEFT_MB
    today = now().date().isoformat()
    if free >= limit or state.get('space_notice') == today:
        return
    state['space_notice'] = today
    enqueue(state, 'poco_espacio', mail_on, libre=free, limite=limit, carpeta=AUDIT_DIR)


# the expiring passwords have their own message (claves_vencen); their `note:` lines are dropped from the daily check mail
PW_LINE = re.compile(r'^note: \S+: la clave vence en ')
CERT_LINE = re.compile(r'^((note|PROBLEM): )?el certificado del servidor VPN (vence|venció)')


def cert_notice(state, mail_on, today):
    """One message a day while the VPN server certificate is near expiry or expired."""
    r = run([WVVPN, 'cert', 'estado'])
    d = dict(x.split('=', 1) for x in r.stdout.splitlines() if '=' in x)
    if r.returncode or d.get('certificado') not in ('por_vencer', 'vencido') or state.get('cert_notice') == today:
        return
    state['cert_notice'] = today
    enqueue(state, 'cert_vence', mail_on, estado='vencido' if d['certificado'] == 'vencido' else 'por vencer',
            dias=d.get('dias_restantes', '?'), vence=d.get('vence', '?'))


def claves_notice(state, mail_on, today):
    """Passwords near expiry (wv-vpn claves): one mail when a new one appears, else again every 7 days while any is left."""
    r = run([WVVPN, 'claves'])
    rows = [x.split('|') for x in r.stdout.splitlines() if x.count('|') == 4]
    if r.returncode or not rows:
        state.pop('claves_notice', None)
        return
    names = sorted(f'{u}|{k}' for u, k, *_ in rows)
    last = state.get('claves_notice') or {}
    age = (dt.date.fromisoformat(today) - dt.date.fromisoformat(last['day'])).days if last.get('day') else 99
    if not set(names) - set(last.get('names', [])) and age < 7:
        return
    state['claves_notice'] = {'day': today, 'names': names}
    lista = '\n'.join(f'{u}  {k}  {date}  ' + (f'{left} días' if int(left) >= 0 else f'VENCIDA hace {-int(left)} días')
                      for u, k, date, left, _ in rows)
    enqueue(state, 'claves_vencen', mail_on, lista=lista)


def daily(state, access, holidays, mail_on):
    t = now()
    today = t.date().isoformat()
    if t.strftime('%H:%M') < access['daily_time'] or state.get('daily') == today:
        return
    state['daily'] = today
    if access['daily_check']:
        r = run([WVVPN, 'check'])
        out = (r.stdout + r.stderr).strip()
        # the certificate has its own message (cert_vence); drop its lines here so it is not told twice
        rest = '\n'.join(x for x in out.splitlines() if not CERT_LINE.match(x) and not PW_LINE.match(x))
        if (r.returncode and rest) or re.search(r'^note: ', rest, re.M):
            enqueue(state, 'revision_diaria', mail_on, detalle=rest)
        cert_notice(state, mail_on, today)
        claves_notice(state, mail_on, today)
    if access['daily_summary']:
        since = t - dt.timedelta(days=1)
        events = [e for e in read_events() if dt.datetime.fromisoformat(e['ts']) >= since]
        enqueue(state, 'resumen_diario', mail_on, informe=report_text(events, 'Últimas 24 horas').rstrip('\n'))


def scan():
    os.makedirs(STATE_DIR, mode=0o700, exist_ok=True)
    state, errors = load_state(), []
    access = load_config('access.json', validate_access, ACCESS_DEFAULTS, errors)
    holidays = load_config('holidays.json', validate_holidays, HOLIDAY_DEFAULTS, errors)
    global MESSAGES
    MESSAGES = load_config('mail-messages.json', validate_messages, MESSAGE_DEFAULTS, errors, optional=True)
    mail_path, mail = mail_config(errors)
    mail_on = bool(mail.get('enabled'))
    if mail and not mail_on:            # switched off on purpose (unreadable settings keep the queue)
        state.pop('queue', None)

    events = []
    for reader in (journal_events, samba_events):
        try:
            events += reader(state)
        except (RuntimeError, OSError) as e:
            errors.append(f'no se pudo leer una fuente de accesos: {e}')
    for e in events:
        e['off'] = off_reason(dt.datetime.fromisoformat(e['ts']), access, holidays)
    if events:
        append_events(events)
    late = [e for e in events if e['ok'] and e['off']]
    if late:
        enqueue(state, 'fuera_de_horario', mail_on, n=len(late), lineas=alert_lines(late))

    text = '\n'.join(errors)
    if text and text != state.get('config_error'):
        enqueue(state, 'error_configuracion', mail_on, errores=text)
    state['config_error'] = text

    space_check(state, mail_on)
    daily(state, access, holidays, mail_on)
    state['last_scan'] = now().isoformat(timespec='seconds')
    save_state(state)                   # events are recorded before trying the network
    if mail_on and mail_path:
        flush(state, mail_path)
        save_state(state)
    return 0


# ---------- reports ----------
def read_events():
    out = []
    for path in glob.glob(EVENT_LOG + '*'):
        opener = gzip.open if path.endswith('.gz') else open
        with opener(path, 'rt', encoding='utf-8', errors='replace') as f:
            for line in f:
                try:
                    e = json.loads(line)
                    e['ts'], e['src'], e['user'], e['ip'], e['ok']
                    out.append(e)
                except (ValueError, KeyError, TypeError):
                    continue
    return sorted(out, key=lambda e: e['ts'])


def report_text(events, title):
    good = [e for e in events if e['ok']]
    bad = [e for e in events if not e['ok']]
    late = [e for e in good if e.get('off')]
    lines = [title, f'Generado: {stamp(now().isoformat())}',
             f'Exitosos: {len(good)}   Fuera de horario: {len(late)}   Fallidos: {len(bad)}', '']
    if not events:
        return '\n'.join(lines + ['Sin accesos registrados.']) + '\n'
    lines.append('Por usuario (exitosos / fuera de horario / fallidos)')
    for user in sorted({e['user'] for e in events}):
        n = [sum(e['user'] == user for e in part) for part in (good, late, bad)]
        lines.append(f'  {user:<16} {n[0]} / {n[1]} / {n[2]}')
    for head, part in (('Fuera de horario', late), ('Fallidos', bad), ('Todos los exitosos', good)):
        if part:
            lines += ['', head] + [line_of({**e, 'n': 1}) for e in part]
    return '\n'.join(lines) + '\n'


def report_events(a):
    since = (now() - dt.timedelta(days=a.days - 1)).date().isoformat()
    return since, [e for e in read_events() if e['ts'][:10] >= since
                   and (not a.user or e['user'] == a.user) and (not a.off_hours or (e['ok'] and e.get('off')))]


def cmd_report(a):
    a.found = since, events = report_events(a)      # kept for --json: the logs are read only once
    title = f'Informe de accesos desde {since}' + (f', usuario {a.user}' if a.user else '') + \
        (', solo fuera de horario' if a.off_hours else '')
    text = report_text(events, title)
    print(text, end='')
    if a.save:
        os.makedirs(REPORT_DIR, mode=0o700, exist_ok=True)
        path = os.path.join(REPORT_DIR, f"accesos-{now():%Y%m%d-%H%M%S}.txt")
        write(path, text, 0o600)
        print(f'\nGuardado en {path}')
    return 0


# ---------- settings ----------
def change_json(name, validate, change):
    path = os.path.join(ETC, name)
    data = read_json(path)          # a broken file must be fixed by hand, never overwritten
    change(data)
    validate(data)
    write_json(path, data, 0o640)


def parse_value(key, value):
    if key in ('interval_minutes', 'port'):
        return int(value) if value.isdigit() else value
    if key in ('enabled', 'daily_summary', 'daily_check'):
        return {'true': True, 'false': False}.get(value, value)
    if key in ('recipients', 'workdays'):
        return [x for x in re.split(r'[,;\s]+', value) if x]
    return value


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


def cmd_set(a):
    """Change values (all or none). With --apply the new settings are applied right away; if applying fails,
    the file goes back to what it was (so the app never leaves "saved but not applied")."""
    pairs = set_pairs(a.items)      # all values change in memory and are checked once: no half-saved state
    name = 'access.json' if a.file == 'access' else 'mail.json'
    old = open(os.path.join(ETC, name), encoding='utf-8').read() if a.aplicar else None

    def change(data):
        for key, value in pairs:
            data[key] = parse_value(key, value)
    if a.file == 'access':
        change_json('access.json', validate_access, change)
    else:
        path = os.path.join(ETC, 'mail.json')
        data = read_json(path)
        change(data)
        tmp = path + '.new'
        write_json(tmp, data, 0o640)
        r = mail_tool('check-config', '--config', tmp)
        if r.returncode:
            os.remove(tmp)
            raise ValueError(r.stderr.replace('ERROR: ', '').strip())
        os.replace(tmp, path)
    log(f"set {a.file}.json {' '.join(k for k, _ in pairs)}" + (' (con apply)' if a.aplicar else ''))
    for key, value in pairs:
        print(f'ok: {a.file}.json: {key} = {value}')
    if a.aplicar:
        try:
            return cmd_apply(a)
        except (ValueError, OSError) as e:
            with open(os.path.join(ETC, name), 'w', encoding='utf-8') as f:
                f.write(old)
            raise ValueError(f'no se cambió nada: {e}')
    return 0


def cmd_holiday(a):
    def change(data):
        if a.action == 'add':
            data['holidays'][a.date] = ' '.join(a.name) or 'feriado'
        elif data['holidays'].pop(a.date, None) is None:
            raise ValueError(f'no hay un feriado el {a.date}')
        data['holidays'] = dict(sorted(data['holidays'].items()))
    if a.action == 'list':
        for day, name in sorted(read_json(os.path.join(ETC, 'holidays.json'))['holidays'].items()):
            print(f'{day}  {name}')
        return 0
    if not a.date:
        raise ValueError('falta la fecha AAAA-MM-DD')
    change_json('holidays.json', validate_holidays, change)
    log(f'holiday {a.action} {a.date}')
    print(f'ok: feriado {a.date} {"agregado" if a.action == "add" else "quitado"}')
    return 0


def cmd_show(a):
    for name in ('access.json', 'mail.json'):
        print(f'== {os.path.join(ETC, name)}')
        print(json.dumps(read_json(os.path.join(ETC, name)), ensure_ascii=False, indent=2))
    print('contraseña de correo: ' + ('guardada' if os.path.exists(SECRET) else 'NO guardada'))
    return 0


def cmd_set_password(a):
    if sys.stdin.isatty():
        pw = getpass.getpass('Contraseña de aplicación (no se muestra): ')
    else:
        pw = sys.stdin.readline()
    pw = pw.strip()
    if re.fullmatch(r'([a-z]{4} ){3}[a-z]{4}', pw):     # Google shows it in groups of four
        pw = pw.replace(' ', '')
    if not pw:
        raise ValueError('contraseña vacía: no se cambió nada')
    write(SECRET, pw + '\n', 0o600)
    log('set-password (contraseña de correo cambiada)')
    print('ok: contraseña guardada en ' + SECRET)
    return 0


def cmd_test_mail(a):
    errors = []
    path, mail = mail_config(errors)
    if errors:
        raise ValueError('; '.join(errors))
    global MESSAGES
    MESSAGES = load_config('mail-messages.json', validate_messages, MESSAGE_DEFAULTS, errors, optional=True)
    if errors:
        raise ValueError('; '.join(errors))
    subject, body = render('prueba_correo')
    r = mail_tool('send', '--subject', subject, '--config', path, inp=body)
    if r.returncode:
        die(r.stderr.strip().removeprefix('ERROR: ') or 'no se pudo enviar el correo de prueba', r.returncode)
    print('ok: correo de prueba enviado')


# ---------- system ----------
def timer_unit(minutes):
    return ('# managed by wv-access apply (interval_minutes in /etc/wv-vpn/access.json)\n'
            '[Unit]\nDescription=Watchtower Vault: revision de accesos\n\n'
            f'[Timer]\nOnBootSec=2min\nOnUnitActiveSec={minutes}min\nAccuracySec=15s\n\n'
            '[Install]\nWantedBy=timers.target\n')


def mail_rule(port):
    return re.compile(rf'^ufw allow out {port}/tcp\b', re.M)


def cmd_apply(a):
    errors = []
    access = load_config('access.json', validate_access, ACCESS_DEFAULTS, errors)
    load_config('holidays.json', validate_holidays, HOLIDAY_DEFAULTS, errors)
    _, mail = mail_config(errors)
    if errors:
        raise ValueError('corrige antes de aplicar:\n' + '\n'.join(errors))
    write(os.path.join(UNIT_DIR, 'wv-access.timer'), timer_unit(access['interval_minutes']), 0o644)
    steps = [['systemctl', 'daemon-reload'], ['systemctl', 'enable', 'wv-access.timer'],
             ['systemctl', 'restart', 'wv-access.timer']]
    if mail.get('enabled'):
        port = {'google': 587}.get(mail.get('preset', 'google'), mail.get('port', 587))
        steps.append(['ufw', 'allow', 'out', f'{port}/tcp', 'comment', 'wv-mail'])
    for cmd in steps:
        r = run(cmd)
        if r.returncode:
            raise ValueError(f"{' '.join(cmd)}: {(r.stderr or r.stdout).strip()}")
    log(f"apply: revisión cada {access['interval_minutes']} min, correo {'activo' if mail.get('enabled') else 'desactivado'}")
    print(f"ok: revisión cada {access['interval_minutes']} min" +
          (f'; salida de correo abierta (puerto {port})' if mail.get('enabled') else '; correo desactivado'))
    return 0


def uptime():
    with open('/proc/uptime', encoding='ascii') as f:
        return float(f.read().split()[0])


def health():
    bad, errors = [], []
    for name, validate in (('access.json', validate_access), ('holidays.json', validate_holidays)):
        try:
            validate(read_json(os.path.join(ETC, name)))
        except ValueError as e:
            errors.append(str(e))
    r = mail_tool('check-config', '--config', os.path.join(ETC, 'mail.json'))
    if r.returncode:
        errors.append((r.stderr or r.stdout).replace('ERROR: ', '').strip())
    bad += errors
    if run(['systemctl', 'is-active', 'wv-access.timer']).stdout.strip() != 'active':
        bad.append('wv-access.timer no está activo (sudo wv-access apply)')
    if errors:
        return bad
    access = validate_access(read_json(os.path.join(ETC, 'access.json')))
    try:
        with open(os.path.join(UNIT_DIR, 'wv-access.timer'), encoding='utf-8') as f:
            unit = f.read()
    except OSError:
        unit = ''
    if unit != timer_unit(access['interval_minutes']):
        bad.append('la frecuencia del temporizador no coincide con access.json (sudo wv-access apply)')
    state = load_state()
    limit = now() - dt.timedelta(minutes=3 * access['interval_minutes'] + 5)
    # right after boot the last scan is from before the shutdown: give the timer time to run
    if state.get('last_scan') and dt.datetime.fromisoformat(state['last_scan']) < limit \
            and uptime() > (3 * access['interval_minutes'] + 5) * 60:
        bad.append(f"la última revisión de accesos fue {stamp(state['last_scan'])}")
    mail = read_json(os.path.join(ETC, 'mail.json'))
    if mail.get('enabled'):
        try:
            if os.stat(SECRET).st_mode & 0o077:
                bad.append(f'{SECRET} debe tener permisos 600')
        except OSError:
            bad.append('falta la contraseña de correo (sudo wv-access set-password)')
        port = {'google': 587}.get(mail.get('preset', 'google'), mail.get('port', 587))
        if not mail_rule(port).search(run(['ufw', 'show', 'added']).stdout):
            bad.append(f'el cortafuegos no permite la salida por {port}/tcp (sudo wv-access apply)')
        old = (now() - dt.timedelta(hours=STUCK_HOURS)).isoformat(timespec='seconds')
        if any(m['ts'] < old for m in state.get('queue', [])):
            bad.append(f"hay correos sin enviar: {state.get('mail_error', 'motivo desconocido')}")
    return bad


def cmd_health(a):
    for x in health():
        print(x)
    return 0


def json_data(a, text):
    """Structured form of the read commands (None = only the lines)."""
    if a.cmd == 'health':
        return {'problemas': text.splitlines()}
    if a.cmd == 'show-config':
        return {'acceso': read_json(os.path.join(ETC, 'access.json')), 'correo': read_json(os.path.join(ETC, 'mail.json')),
                'clave_correo_guardada': os.path.exists(SECRET)}
    if a.cmd == 'holiday' and a.action == 'list':
        return {'feriados': read_json(os.path.join(ETC, 'holidays.json'))['holidays']}
    if a.cmd == 'report':
        since, events = a.found
        return {'desde': since, 'eventos': events}
    return None


def main(argv=None):
    ap = argparse.ArgumentParser(prog='wv-access', description='Accesos: registro, informes y avisos')
    sp = ap.add_subparsers(dest='cmd', required=True)
    shared = argparse.ArgumentParser(add_help=False)
    shared.add_argument('--json', action='store_true', help='un solo objeto JSON (para la app): ok, datos, salida')
    for name, text in (('scan', 'revisar accesos nuevos (lo ejecuta el temporizador)'),
                       ('apply', 'aplicar frecuencia y regla de correo'), ('health', 'problemas (para wv-vpn check)'),
                       ('show-config', 'mostrar la configuración'), ('set-password', 'guardar la contraseña de correo'),
                       ('test-mail', 'enviar un correo de prueba')):
        sp.add_parser(name, help=text, parents=[shared])
    p = sp.add_parser('report', help='informe de accesos', parents=[shared])
    p.add_argument('--days', type=int, default=1, choices=range(1, 100), metavar='N')
    p.add_argument('--user')
    p.add_argument('--off-hours', action='store_true')
    p.add_argument('--save', action='store_true', help=f'guardar copia en {REPORT_DIR}')
    p = sp.add_parser('set', help='cambiar valores de access.json o mail.json (todos o ninguno)', parents=[shared])
    p.add_argument('file', choices=('access', 'mail'))
    p.add_argument('items', nargs='+', metavar='clave=valor', help='uno o varios (también vale: clave valor)')
    p.add_argument('--apply', dest='aplicar', action='store_true', help='aplicar enseguida (todo o nada)')
    p = sp.add_parser('holiday', help='feriados', parents=[shared])
    p.add_argument('action', choices=('list', 'add', 'del'))
    p.add_argument('date', nargs='?')
    p.add_argument('name', nargs='*')
    a = ap.parse_args(argv)
    commands = {'scan': scan, 'apply': cmd_apply, 'health': cmd_health, 'report': cmd_report, 'show-config': cmd_show,
                'set': cmd_set, 'holiday': cmd_holiday, 'set-password': cmd_set_password, 'test-mail': cmd_test_mail}
    changes = a.cmd in ('scan', 'apply', 'set', 'set-password') or (a.cmd == 'holiday' and a.action != 'list')

    def run_command(a):
        try:
            if a.cmd == 'apply':
                os.makedirs(STATE_DIR, mode=0o700, exist_ok=True)
            rc = commands[a.cmd](a) if a.cmd != 'scan' else commands['scan']()
        except (ValueError, KeyError, OSError) as e:
            die(str(e))
        if rc:
            sys.exit(rc)
    a.fn = run_command
    common.start(a.json, lock=changes, wait=a.cmd == 'scan')   # the timer's scan waits for the lock, the rest says "busy"
    if a.json:
        common.run_json(a, json_data)
    a.fn(a)


if __name__ == '__main__':
    main()
