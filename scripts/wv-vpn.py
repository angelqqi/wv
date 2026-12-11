#!/usr/bin/env python3
"""wv-vpn: Watchtower Vault account admin (one account per person: Samba + optional OpenVPN).
Install on VM: /usr/local/sbin/wv-vpn (root:root 750). Run as root. No password ever goes in argv.
Account = Linux user (nologin, GECOS 'wv role=<r>') in the role's group + Samba entry.
Role = one of the fixed roles (sistemas, direccion; always with VPN) or an area created by the company
(`area-add`; shared folder of the same name; no VPN unless asked for, then from the common `remotos` blocks).
Role name = Linux group = share = folder. Definitions in /etc/wv-vpn/roles.json.
VPN adds: unix password (PAM) + TOTP + fixed IP in its block (ccd) + personal tls-crypt-v2 key.
Firewall = fixed UFW rules per block (sistemas, direccion, remotos); per-IP rules only for exceptions (`fw`).
Person data lives in a root-only registry; logs carry usernames only.
It is never passed as an argument (sudo logs the whole command line): `add` and `edit` ask for it,
or read it from stdin, one line each: full name, email (optional in `add`; `edit`: empty line = keep, "-" removes the email).
`add` records by itself which account ran it (registered_by); `edit` never changes it.
Server admins get a second account adm-<user> (shell, sudo via wv-admin, own SSH key, own Webmin user;
no Samba, no VPN), only for people with role sistemas, linked to the same registry record.
"""
import argparse, base64, datetime, glob, grp, ipaddress, itertools, json, os, pwd, re, socket
import secrets, shutil, signal, stat, subprocess, sys, time, unicodedata

sys.dont_write_bytecode = True      # sin carpeta __pycache__ junto al programa (AIDE la vigilaria)
sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))
import wv_common as common  # noqa: E402
from wv_common import die, log, read, who, write  # noqa: E402

CCD = '/etc/openvpn/ccd'
# check compares the clock with this server by itself (UDP 123 out): the time daemon can be wrong
NTP_SERVER = ('ntp.ubuntu.com', 123)
CLOCK_MAX_OFF = 30        # seconds (one TOTP step)
OTPDIR = '/etc/openvpn/otp'
KEYDIR = '/etc/openvpn/client-keys'
# not in /etc/openvpn: systemd starts every *.conf found there as a VPN (openvpn@<name>)
ROLES = '/etc/wv-vpn/roles.json'
OVPN_ROOT = '/etc/openvpn'
TEMPLATE = '/etc/openvpn/client-template.ovpn'
SERVERCONF = '/etc/openvpn/server/server.conf'
TC2_SERVER = '/etc/openvpn/server/tls-crypt-v2-server.key'
SERVER_CRT = '/etc/openvpn/server/server.crt'
# defaults; /etc/wv-vpn/cert.json (validated by wv-cert-policy) replaces them
CERT_POLICY = '/usr/local/sbin/wv-cert-policy'
CERT_VALIDITY = 825       # days of the NEXT certificate
CERT_JSON = '/etc/wv-vpn/cert.json'
CERT_WARN = 90            # days before expiry: warn and start preparing the next one
# renewal without a cut: the NEXT certificate waits here (root only) while profiles carry both fingerprints
CERT_NEXT_DIR = '/etc/openvpn/server/next'
CERT_NEXT_STATE = '/var/lib/wv-vpn/cert-next.json'   # fingerprint, date prepared, who already got the new profile
CERT_PREV_DIR = '/etc/openvpn/server/previous'       # copy of the certificate/key that was in use before the switch
CERT_PREV_STATE = '/var/lib/wv-vpn/cert-prev.json'   # fingerprint of that old certificate and the switch date
REVOKED = '/etc/openvpn/tls-revoked.list'
REGISTRY = '/var/lib/wv-vpn/registry.json'
WORDS = '/usr/local/share/wv-vpn/wordlist-es.txt'
OUT = '/root/wv-vpn-out'
SHARES = '/srv/samba'
FSTAB = '/etc/fstab'
DISK_MIN_FREE = 0.10        # below this free share of the data disk, `check` reports it
ARCHIVE = '_archivo'        # inside SHARES: folders of deleted areas (root only, never shared)
AREAS_CONF = '/etc/samba/wv-areas.conf'  # share sections of the areas; written only by wv-vpn
# pam_pwhistory: old password hashes per user name; userdel leaves them behind
HISTORY = ('/etc/security/opasswd', '/etc/security/opasswd.old')
SUDOERS = ('/etc/sudoers', '/etc/sudoers.d')
WEBMIN_DIR = '/etc/webmin'
WEBMIN_USERS = '/etc/webmin/miniserv.users'
WEBMIN_ACL = '/etc/webmin/webmin.acl'
WEBMIN_CONF = '/etc/webmin/miniserv.conf'
WEBMIN_PAM = '/etc/pam.d/webmin'
WEBMIN_GCONF = '/etc/webmin/config'
WEBMIN_ROTATE = '/etc/logrotate.d/wv-webmin'
WEBMIN_ERRLOG = '/var/webmin/miniserv.error'
WEBMIN_PAM_TESTUSER = 'wv-pamtest'  # must not exist (see wv-webmin-no-root)
# allowed modules and permissions of every admin (versioned in configs/wv-vpn/)
WEBMIN_POLICY = '/etc/wv-vpn/webmin-modules.list'
WEBMIN_MODDIR = '/usr/share/webmin'
LOGROTATE_DIR = '/etc/logrotate.d'
SAMBA_AUDIT_RSYSLOG = '/etc/rsyslog.d/30-wv-samba-audit.conf'
SAMBA_AUDIT_LOG = '/var/log/samba-audit.log'
SAMBA_AUTH_LOG = '/var/log/samba/log.smbd'
SAMBA_CONF = '/etc/samba/smb.conf'
# `reload` returns before miniserv is up again; a second HUP in that window kills it
WEBMIN_SETTLE = 8         # seconds (start seen to take ~3 s)
SUDOERS_ADMIN = '/etc/sudoers.d/wv-admin'
PAM_SU = '/etc/pam.d/su'
SU_GROUP = 'sugroup'      # must stay empty: nobody uses su (CIS 5.2.7)
HOMES = '/home'
NET = ipaddress.ip_network('10.8.0.0/24')
MASK = '255.255.255.0'
NOLOGIN = '/usr/sbin/nologin'
TAG = 'wv role='          # GECOS mark of managed accounts
ADMIN_ROLE = 'sistemas'   # last active person with VPN in this role: risky ops need --force
BOSS_ROLE = 'direccion'   # may be given access to area folders
FIXED_ROLES = (ADMIN_ROLE, BOSS_ROLE)  # created by the installer, always with VPN
LEVELS = {'ro': 'solo ver', 'rw': 'edita'}   # access of another group to the folder of an area
ACL_SET = {'ro': 'r-X', 'rw': 'rwX'}          # the same levels as setfacl writes them (X: x only on folders)
REMOTE_BLOCK = 'remotos'  # common block of area people with remote access
AREA_RESERVED = ('sistemas', 'direccion', 'remotos', 'admin', 'sudo', 'root', 'users', 'global', 'homes',
                 'printers', 'ipc', 'print')
SITECONF = '/etc/wv-vpn/wv.conf'
AUDIT_RULES_DIR = '/etc/audit/rules.d'
AUDITD_CONF = '/etc/audit/auditd.conf'
WVACCESS = '/usr/local/sbin/wv-access'
WVAIDE = '/usr/local/sbin/wv-aide'
AUDITD_SETTINGS = (('max_log_file', '32'), ('num_logs', '20'), ('max_log_file_action', 'ROTATE'),
                   ('space_left_action', 'SYSLOG'), ('admin_space_left_action', 'SUSPEND'),
                   ('disk_full_action', 'SUSPEND'), ('disk_error_action', 'SYSLOG'))
ADMIN_PREFIX = 'adm-'
ADMIN_GROUP = 'wv-admin'  # sudo + SSH
ADMIN_TAG = 'wv admin of='  # GECOS mark of admin accounts
ADMIN_SHELL = '/bin/bash'
KEY_TYPES = ('ssh-ed25519', 'sk-ssh-ed25519@openssh.com')
PRIVILEGED = ('root', 'sudo', 'admin', 'adm', 'shadow', 'lpadmin', ADMIN_GROUP)
SMB_LOCKOUT = '3'
# password aging for every Linux password (CIS 5.4.1.1-3, 5.4.1.5) + default umask (5.4.3.3); set by wv-pw-aging
SHADOW = '/etc/shadow'
LOGIN_DEFS = '/etc/login.defs'
# values below are the defaults; /etc/wv-vpn/passwords.json (validated by wv-pw-policy) replaces them
PW_POLICY = '/usr/local/sbin/wv-pw-policy'
PW_MAX = 365              # days a password is valid
PW_MIN = 1                # days before it can be changed again by its owner
PW_WARN = 30              # days of notice in `check`
PW_INACTIVE = 45          # days after expiry until the account is locked
PW_JSON = '/etc/wv-vpn/passwords.json'
PW_AGING = '/usr/local/sbin/wv-pw-aging'   # applies passwords.json to the accounts
UMASK = '027'
NAME_RE = re.compile(r'^[a-z][a-z0-9]{2,19}$')
EMAIL_RE = re.compile(r'^[A-Za-z0-9._%+-]{1,64}@[A-Za-z0-9-]+(\.[A-Za-z0-9-]+)+$')


def say(text):
    """Command results and secrets."""
    print(text)


def sh(cmd, inp=None, check=True):
    try:
        r = subprocess.run(cmd, input=inp, capture_output=True, text=True)
    except FileNotFoundError:
        # a program that is not installed (yet): `check` reports what depends on it instead of crashing
        if check:
            raise RuntimeError(f'{cmd[0]}: no está instalado')
        return ''
    if check and r.returncode:
        raise RuntimeError(f"{' '.join(cmd)}: {(r.stderr or r.stdout).strip()}")
    return r.stdout


def remove(path):
    if os.path.exists(path):
        os.remove(path)


def rename(src, dst):
    os.rename(src, dst)


def mkdir(path):
    os.makedirs(path, mode=0o700, exist_ok=True)


class Tx:
    """Undo stack: if a step fails, previous steps are reverted."""
    def __init__(self):
        self.undo = []

    def do(self, fn, undo=None):
        fn()
        if undo:
            self.undo.append(undo)

    def rollback(self):
        for fn in reversed(self.undo):
            try:
                fn()
            except Exception as e:  # keep rolling back
                print('aviso al deshacer: ' + str(e), file=sys.stderr)


# ---------- roles ----------
def area_name_error(name):
    """Why `name` cannot be an area, from the name alone (existing users and groups are checked apart)."""
    if not isinstance(name, str) or not NAME_RE.fullmatch(name):
        return 'use de 3 a 20 letras minúsculas o números, empezando por una letra, sin tildes ni espacios'
    if name in AREA_RESERVED or name.startswith('adm'):
        return 'ese nombre está reservado'
    return None


def config():
    try:
        text = read(ROLES)
    except OSError:
        die(f'no se puede leer {ROLES}')
    return parse_config(text)


def parse_config(text):
    """The only validator of roles.json (used when reading it and before writing it)."""
    def bad(what):
        die(f'{ROLES} no es válido: {what}')

    def need_keys(value, keys, where):
        if not isinstance(value, dict) or set(value) != set(keys):
            bad(f'{where} debe tener exactamente: {", ".join(keys)}')

    try:
        data = json.loads(text)
    except ValueError as e:
        bad(e)
    need_keys(data, ('fixed', 'remote', 'areas'), 'el archivo')
    need_keys(data['fixed'], FIXED_ROLES, '"fixed"')
    for name in FIXED_ROLES:
        need_keys(data['fixed'][name], ('net', 'ports'), f'"{name}"')
    need_keys(data['remote'], ('nets', 'ports'), '"remote"')
    nets = [(name, data['fixed'][name]['net']) for name in FIXED_ROLES]
    if not isinstance(data['remote']['nets'], list) or not data['remote']['nets']:
        bad('"remote" necesita una lista de bloques en "nets"')
    nets += [(REMOTE_BLOCK, n) for n in data['remote']['nets']]
    seen = []
    for name, value in nets:
        try:
            net = ipaddress.ip_network(value)
        except (ValueError, TypeError):
            bad(f'{name}: bloque no válido {value!r}')
        if net.version != 4 or not net.subnet_of(NET) or NET[0] in net or NET[1] in net or net.num_addresses < 4:
            bad(f'{name}: el bloque {value} debe estar dentro de {NET}, sin .0 ni .1')
        for other, o in seen:
            if net.overlaps(o):
                bad(f'los bloques de {other} y {name} se superponen')
        seen.append((name, net))
    for name, entry in [(n, data['fixed'][n]) for n in FIXED_ROLES] + [(REMOTE_BLOCK, data['remote'])]:
        ports = entry['ports']
        if not isinstance(ports, list) or not all(isinstance(p, str) and valid_port(p) for p in ports):
            bad(f'{name}: "ports" debe ser una lista como ["445/tcp"]')
    if not isinstance(data['areas'], dict):
        bad('"areas" debe ser un objeto')
    for name, area in data['areas'].items():
        why = area_name_error(name)
        if why:
            bad(f'área {name!r}: {why}')
        if isinstance(area, dict) and set(area) == {'direccion_reads'}:   # earlier format: read, never written again
            if not isinstance(area['direccion_reads'], bool):
                bad(f'área {name}: "direccion_reads" debe ser true o false')
            area = data['areas'][name] = {'access': {BOSS_ROLE: 'ro'} if area['direccion_reads'] else {}}
        need_keys(area, ('access',), f'área {name}')
        if not isinstance(area['access'], dict):
            bad(f'área {name}: "access" debe ser un objeto como {{"{BOSS_ROLE}": "ro"}}')
        for group, level in area['access'].items():
            if group not in grantees(data, name):
                bad(f'área {name}: no se puede dar acceso a {group!r} (pueden recibirlo: {", ".join(grantees(data, name))})')
            if level not in LEVELS:
                bad(f'área {name}: el nivel de {group} debe ser "ro" (solo ver) o "rw" (edita)')
    return data


def grantees(data, name):
    """Groups that may be given access to the folder of area `name`. Its own group always edits; sistemas never appears:
    its administrators already reach every file with sudo."""
    return [BOSS_ROLE] + sorted(n for n in data['areas'] if n != name)


def by_group(access):
    """(group, level) pairs, direccion first."""
    return sorted(access.items(), key=lambda x: (x[0] != BOSS_ROLE, x[0]))


def access_text(access):
    return ','.join(f'{g}:{level}' for g, level in by_group(access)) or '-'


def folders_of(data, role):
    """{folder: level} that a person of `role` reaches."""
    out = {role: 'rw'}
    out.update((n, a['access'][role]) for n, a in sorted(data['areas'].items()) if role in a['access'])
    return out


def blocks(data):
    """{block name: {'nets': [...], 'ports': [...]}}: what the firewall knows."""
    out = {n: {'nets': [ipaddress.ip_network(data['fixed'][n]['net'])], 'ports': data['fixed'][n]['ports']}
           for n in FIXED_ROLES}
    out[REMOTE_BLOCK] = {'nets': [ipaddress.ip_network(n) for n in data['remote']['nets']],
                         'ports': data['remote']['ports']}
    return out


def roles():
    """{role: {'block', 'nets', 'ports', 'vpn' (always has VPN), 'access' (areas only)}}"""
    data = config()
    net = blocks(data)
    out = {n: dict(net[n], block=n, vpn=True) for n in FIXED_ROLES}
    for n, area in sorted(data['areas'].items()):
        out[n] = dict(net[REMOTE_BLOCK], block=REMOTE_BLOCK, vpn=False, access=area['access'])
    return out


def nets_text(nets):
    return ','.join(str(n) for n in nets)


def in_nets(ip, nets):
    a = ipaddress.ip_address(ip)
    return any(a in n.hosts() for n in nets)


# ---------- registry ----------
def registry():
    if not os.path.exists(REGISTRY):
        return {}
    return json.loads(read(REGISTRY))


def reg_save(u, rec):
    data = registry()
    if rec is None:
        data.pop(u, None)
    else:
        data[u] = rec
    mkdir(os.path.dirname(REGISTRY))
    write(REGISTRY, json.dumps(data, indent=1, ensure_ascii=False, sort_keys=True) + '\n', 0o600)


def reg_set(u, **kw):
    rec = registry().get(u, {})
    rec.update(kw)
    reg_save(u, rec)


# ---------- state readers ----------
def managed_users():
    return sorted(p.pw_name for p in pwd.getpwall() if p.pw_gecos.startswith(TAG))


def breakglass_info():
    """(name, '') or ('', why). No default: the account name differs on every installation."""
    if not os.path.exists(SITECONF):
        return '', f'falta {SITECONF} (línea: breakglass = <cuenta inicial>)'
    found = re.findall(r'^\s*breakglass\s*=\s*(\S+)\s*$', read(SITECONF), re.M)
    if len(found) != 1:
        return '', f'{SITECONF}: necesita exactamente una línea "breakglass = <cuenta>"'
    name = found[0]
    try:
        p = pwd.getpwnam(name)
    except KeyError:
        return '', f'{SITECONF}: la cuenta {name} no existe'
    if not 1000 <= p.pw_uid < 65000 or name.startswith(ADMIN_PREFIX) or p.pw_gecos.startswith((TAG, ADMIN_TAG)):
        return '', f'{SITECONF}: {name} no puede ser la cuenta de emergencia (de sistema, de una persona o de administración)'
    return name, ''


def breakglass():
    name, why = breakglass_info()
    if why:
        die(why)
    return name


def admin_accounts():
    return sorted(p.pw_name for p in pwd.getpwall() if p.pw_gecos.startswith(ADMIN_TAG))


def has_admin(u):
    return ADMIN_PREFIX + u in admin_accounts()


def role_of(u):
    return pwd.getpwnam(u).pw_gecos[len(TAG):].split(',')[0]


def groups_of(u):
    gid = pwd.getpwnam(u).pw_gid
    return {g.gr_name for g in grp.getgrall() if u in g.gr_mem or g.gr_gid == gid}


def ccd_path(u):
    for p in (f'{CCD}/{u}', f'{CCD}/{u}.disabled'):
        if os.path.exists(p):
            return p
    return None


def ip_in(path):
    m = re.search(r'^\s*ifconfig-push\s+(\S+)', read(path), re.M)
    return m.group(1) if m else None


def user_ip(u):
    p = ccd_path(u)
    return ip_in(p) if p else None


def has_vpn(u):
    return ccd_path(u) is not None


def is_disabled(u):
    return registry().get(u, {}).get('status') == 'disabled'


def locked(u):
    parts = sh(['passwd', '-S', u], check=False).split()
    return len(parts) > 1 and parts[1] == 'L'


def smb_users():
    return {x.split(':')[0] for x in sh(['pdbedit', '-L']).splitlines() if ':' in x}


def flags_state(text):
    """State according to the "Account Flags" line of one pdbedit record."""
    m = re.search(r'Account Flags:\s*\[([^\]]*)\]', text)
    flags = m.group(1) if m else ''
    return 'disabled' if 'D' in flags else ('locked' if 'L' in flags else 'active')


def smb_state(u):
    if u not in smb_users():
        return 'none'
    return flags_state(sh(['pdbedit', '-v', '-u', u]))


def smb_states():
    """{user: state} of every Samba account with a single call (for lists; smb_state asks about one)."""
    records = re.split(r'^(?=Unix username:)', sh(['pdbedit', '-L', '-v']), flags=re.M)
    found = ((re.match(r'Unix username:\s*(\S+)', r), r) for r in records)
    return {m.group(1): flags_state(r) for m, r in found if m}


def ufw_rules():
    """{source: [port/proto]} for 'on tun0' allow rules."""
    out, rx = {}, re.compile(r'^(\d+)/(tcp|udp)\s+on tun0\s+ALLOW(?: IN)?\s+(\S+)')
    for line in sh(['ufw', 'status']).splitlines():
        m = rx.match(line)
        if m:
            out.setdefault(m.group(3), []).append(f'{m.group(1)}/{m.group(2)}')
    return out


def used_ips():
    return {ip for ip in (user_ip(u) for u in managed_users()) if ip}


def revoked_ids():
    return set(read(REVOKED).split()) if os.path.exists(REVOKED) else set()


# ---------- validators ----------
def valid_port(p):
    return bool(re.fullmatch(r'\d{1,5}/(tcp|udp)', p)) and 1 <= int(p.split('/')[0]) <= 65535


def check_port(p):
    if not valid_port(p):
        die(f'puerto no válido {p!r} (use 445/tcp)')
    return p


def need_user(u):
    if u not in managed_users():
        die(f'no existe la persona {u!r} entre las administradas')


def need_active(u):
    need_user(u)
    if is_disabled(u):
        die(f'{u} está desactivada; ejecute `enable` primero')


def need_vpn(u):
    need_user(u)
    if not has_vpn(u):
        die(f'{u} no tiene acceso VPN (vea `vpn-add`)')


def check_new_name(u):
    if u.startswith(ADMIN_PREFIX):
        die('el prefijo adm- está reservado para cuentas de administración')
    if not NAME_RE.match(u):
        die(f'nombre no válido {u!r}: inicial + apellido, en minúsculas, sin tildes, de 3 a 20 letras (mperez, mperez2)')
    if u in registry():
        die(f'{u} está en el registro: los nombres de usuario no se reutilizan')
    if u in {p.pw_name for p in pwd.getpwall()} or u in {g.gr_name for g in grp.getgrall()}:
        die(f'{u} ya existe como usuario o grupo del sistema')
    if u in AREA_RESERVED:
        die(f'{u} es un nombre reservado')


def clean_person(label, value):
    v = ' '.join(unicodedata.normalize('NFC', value).split())
    if not 3 <= len(v) <= 80 or not v[0].isalpha() or not all(c.isalpha() or c in " .'-" for c in v):
        die(f"{label} no válido: solo letras, espacios y . ' - (de 3 a 80 caracteres)")
    return v


def clean_email(value):
    v = value.strip()
    if len(v) > 254 or not EMAIL_RE.match(v):
        die('correo no válido')
    return v


PERSON_FIELDS = (('name', 'Full name', 'name'), ('email', 'Institutional email', 'email'))


def read_person(required):
    """Ask on a terminal, else read 2 lines from stdin. Returns only the validated non-empty fields.
    The email is optional; when editing, "-" removes it (returned as '')."""
    tty, out = sys.stdin.isatty(), {}
    for key, prompt, label in PERSON_FIELDS:
        if tty:
            nota = (' (opcional)' if key == 'email' else '') if required else ' (vacío = mantener)'
            print(f'{prompt}{nota}: ', end='', file=sys.stderr, flush=True)
        try:
            line = sys.stdin.readline()
        except UnicodeError:
            die(f'{label} no válido: la entrada no es UTF-8')
        if not line:
            die('faltan los datos de la persona por la entrada estándar (2 líneas: nombre completo y correo)')
        if key == 'email' and not required and line.strip() == '-':
            out[key] = ''
        elif line.strip():
            out[key] = clean_email(line) if key == 'email' else clean_person(label, line)
        elif required and key != 'email':
            die(f'{label} es obligatorio')
    return out


def check_ip(ip, nets, allow=None):
    try:
        ipaddress.ip_address(ip)
    except ValueError:
        die(f'IP no válida {ip}')
    if not in_nets(ip, nets):
        die(f'la IP {ip} debe ser una dirección de equipo dentro del bloque {nets_text(nets)}')
    if ip in used_ips() and ip != allow:
        die(f'la IP {ip} ya está en uso')
    return str(ipaddress.ip_address(ip))


def free_ip(nets):
    used = used_ips()
    for net in nets:
        for a in net.hosts():
            if str(a) not in used:
                return str(a)
    die(f'no quedan IP libres en el bloque {nets_text(nets)}')


def last_admin(u):
    def works(x):
        return role_of(x) == ADMIN_ROLE and has_vpn(x) and not is_disabled(x)
    return works(u) and not any(works(x) for x in managed_users() if x != u)


def guard(u, what, args):
    if last_admin(u) and not args.force:
        die(f"{u} es la última persona activa de {ADMIN_ROLE} con VPN (acceso a Webmin); '{what}' requiere --force")


def need_no_admin(u, what):
    if has_admin(u):
        die(f"{u} tiene la cuenta de administración {ADMIN_PREFIX}{u}; '{what}' rechazado: ejecute primero `admin-del {u}`")


def confirm(args, text):
    if args.yes:
        return
    if not sys.stdin.isatty():
        die('requiere --yes (sin terminal para preguntar)')
    if input(f'{text} [s/N] ').strip().lower() not in ('s', 'si', 'sí', 'y', 'yes'):
        die('cancelado', 2)


# ---------- password ----------
def gen_password():
    """4 BIP39-es words + '-' + 3 digits; 2..4 caps, each on first or last letter of a word (~61 bits)."""
    words = [w.strip() for w in read(WORDS).splitlines() if w.strip()]
    while True:
        ch = [secrets.choice(words) for _ in range(4)]
        if len(set(ch)) == 4:
            break
    combos = [c for k in (2, 3, 4) for c in itertools.combinations(range(8), k)]
    for idx in secrets.choice(combos):
        w, last = divmod(idx, 2)
        s = ch[w]
        ch[w] = s[:-1] + s[-1].upper() if last else s[0].upper() + s[1:]
    return '-'.join(ch) + f'-{secrets.randbelow(1000):03d}'


def set_unix_password(u, pw):
    sh(['chpasswd'], inp=f'{u}:{pw}\n')


def lock_unix_password(u):
    """SMB-only accounts keep no usable unix password."""
    sh(['usermod', '-p', '!', u])


def set_smb_password(u, pw, new=False):
    sh(['smbpasswd', '-s'] + (['-a'] if new else []) + [u], inp=f'{pw}\n{pw}\n')


def two_passwords(first):
    """A second passphrase different from the first (VPN and Samba never share one)."""
    while True:
        pw = gen_password()
        if pw != first:
            return pw


# ---------- OTP / key / profile / ufw helpers ----------
def make_otp(u):
    path = f'{OTPDIR}/{u}'
    remove(path)
    sh(['google-authenticator', '-t', '-d', '-f', '-q', '-r', '3', '-R', '30', '-w', '3', '-s', path])
    # 400 as the PAM module leaves it on first use: no later permission change (integrity check)
    os.chmod(path, 0o400)
    secret = read(path).splitlines()[0].strip()
    url = f'otpauth://totp/{u}@watchtower?secret={secret}&issuer=WatchtowerVault'
    mkdir(OUT)
    png = f'{OUT}/{u}-otp.png'
    sh(['qrencode', '-o', png, '-t', 'PNG', url])
    os.chmod(png, 0o600)
    return url


def show_otp(u, url):
    if common.JSON:
        common.SECRETS['otp_url'] = url
        common.SECRETS['otp_qr_png'] = f'{OUT}/{u}-otp.png'
        return
    say(f'Secreto/URL del OTP (ingrese en la app de autenticación): {url}')
    say(sh(['qrencode', '-t', 'ansiutf8', url]))
    say(f'QR en PNG: {OUT}/{u}-otp.png (solo root; borre tras el registro)')


def make_key(u):
    """New tls-crypt-v2 client key. Returns its id (kept in the registry, used to revoke)."""
    kid = secrets.token_hex(8)
    meta = base64.b64encode(f'{u}:{kid}'.encode()).decode()
    mkdir(KEYDIR)
    path = f'{KEYDIR}/{u}.key'
    remove(path)
    sh(['openvpn', '--tls-crypt-v2', TC2_SERVER, '--genkey', 'tls-crypt-v2-client', path, meta])
    os.chmod(path, 0o600)
    return kid


def revoke(kid):
    if kid:
        # 644: the verify hook runs as nobody; the list holds random ids only
        write(REVOKED, ''.join(f'{k}\n' for k in sorted(revoked_ids() | {kid})), 0o644)


def profile_text(u):
    """The .ovpn of one person: template + the person's own tls-crypt-v2 key. Same text for file, screen and --print."""
    if not os.path.exists(TEMPLATE):
        raise RuntimeError(f'falta {TEMPLATE}')
    tpl = read(TEMPLATE)
    if re.search(r'^\s*(<tls-crypt>|tls-crypt\s|<tls-auth>|tls-auth\s)', tpl, re.M):
        raise RuntimeError(f'{TEMPLATE} aún tiene la antigua llave tls compartida: quítela primero')
    key = f'{KEYDIR}/{u}.key'
    if not os.path.exists(key):
        raise RuntimeError(f'falta la llave de cliente de {u}: ejecute `key-rotate`')
    return (f'# wv-vpn profile for {u}; login user={u}, pass+OTP typed at connect\n'
            + tpl.rstrip('\n') + f'\n<tls-crypt-v2>\n{read(key).strip()}\n</tls-crypt-v2>\n')


def make_profile(u):
    dst = f'{OUT}/{u}.ovpn'
    text = profile_text(u)
    mkdir(OUT)
    write(dst, text, 0o600)
    return dst


def offer_profile(u):
    """With --json the profile travels in the envelope's `secretos` (shown once by the app); in text mode it is not printed."""
    common.SECRETS['perfil_vpn'] = profile_text(u)


def ufw_add(source, port, comment):
    n, proto = port.split('/')
    sh(['ufw', 'allow', 'in', 'on', 'tun0', 'from', source, 'to', 'any', 'port', n, 'proto', proto,
        'comment', comment])


def ufw_del(source, port):
    n, proto = port.split('/')
    sh(['ufw', '--force', 'delete', 'allow', 'in', 'on', 'tun0', 'from', source, 'to', 'any', 'port', n,
        'proto', proto])


def exceptions(ip):
    return ufw_rules().get(ip, []) if ip else []


def drop_exceptions(ip):
    for p in exceptions(ip):
        ufw_del(ip, p)


# ---------- VPN grant / withdraw ----------
def vpn_grant(tx, u, ip):
    """Returns (unix password, otp url, key id). The caller records the key id and builds the profile."""
    pw = gen_password()
    tx.do(lambda: set_unix_password(u, pw), lambda: lock_unix_password(u))
    # file cleanups are registered up front: a step failing halfway must not leave secrets behind
    for path in (f'{OTPDIR}/{u}', f'{OUT}/{u}-otp.png', f'{KEYDIR}/{u}.key', f'{CCD}/{u}', f'{OUT}/{u}.ovpn'):
        tx.undo.append(lambda path=path: remove(path))
    url = make_otp(u)
    kid = make_key(u)
    write(f'{CCD}/{u}', f'ifconfig-push {ip} {MASK}\n', 0o644)
    make_profile(u)
    offer_profile(u)
    return pw, url, kid


def vpn_withdraw(u):
    """Cut VPN access first (revoke key, exceptions, ccd), then remove secrets."""
    revoke(registry().get(u, {}).get('key_id'))
    drop_exceptions(user_ip(u))
    for p in (ccd_path(u), f'{OTPDIR}/{u}', f'{KEYDIR}/{u}.key', f'{OUT}/{u}.ovpn', f'{OUT}/{u}-otp.png'):
        if p:
            remove(p)


def deliver(label, pw):
    """Only place where a new password leaves wv-vpn (console today; e-mail would be added here)."""
    if common.JSON:
        common.SECRETS[{'CLAVE VPN': 'clave_vpn', 'CLAVE SAMBA': 'clave_samba'}.get(label, 'clave_admin')] = pw
        return
    say(f'{label} (se muestra una sola vez): {pw}')


def show_vpn(u, pw, url):
    deliver('CLAVE VPN', pw)
    show_otp(u, url)
    say(f'perfil: {OUT}/{u}.ovpn')


# ---------- password aging ----------
def today():
    return int(time.time() // 86400)


def shadow():
    return {f[0]: f for f in (x.split(':') for x in read(SHADOW).splitlines()) if len(f) >= 8}


def pw_left(f):
    """Days until the password expires (negative = expired); None = it never does."""
    if not f[2].isdigit() or not f[4].isdigit() or int(f[4]) >= 99999:
        return None
    return 0 - today() + int(f[2]) + int(f[4])


def pw_expiry(f):
    """Short text for list/show. Samba passwords are stored apart and are not covered."""
    if not f or not re.match(r'!*\$', f[1]):
        return '-'
    if f[2] == '0':
        return 'CHANGE-NOW'
    left = pw_left(f)
    if left is None:
        return 'never'
    date = time.strftime('%F', time.gmtime((today() + left) * 86400))
    return f'{date}(EXPIRED)' if left < 0 else date


def load_pw_policy():
    """Replace the PW_* defaults with the configured values. Returns the problems found."""
    global PW_MAX, PW_MIN, PW_WARN, PW_INACTIVE
    if not os.access(PW_POLICY, os.X_OK):
        return []
    values = sh([PW_POLICY], check=False).split()
    if len(values) != 4 or not all(v.isdigit() for v in values):
        return ['la configuración de vencimiento de claves no es válida; se usan los valores por defecto (ejecute: sudo wv-pw-policy)']
    PW_MAX, PW_MIN, PW_WARN, PW_INACTIVE = map(int, values)
    return []


def aging_defaults_problems():
    """Values new accounts and new sessions get."""
    bad, text = [], read(LOGIN_DEFS)
    for key, want in (('PASS_MAX_DAYS', str(PW_MAX)), ('PASS_MIN_DAYS', str(PW_MIN)),
                      ('PASS_WARN_AGE', str(PW_WARN)), ('UMASK', UMASK)):
        if re.findall(rf'^[ \t]*{key}[ \t]+(\S+)', text, re.M) != [want]:
            bad.append(f'{LOGIN_DEFS}: necesita {key} {want} (ejecute wv-pw-aging)')
    if f'INACTIVE={PW_INACTIVE}' not in sh(['useradd', '-D'], check=False).split():
        bad.append(f'useradd -D: necesita INACTIVE={PW_INACTIVE} (ejecute wv-pw-aging)')
    return bad


def aging_problems():
    bad = load_pw_policy()
    bad += aging_defaults_problems()
    for u, f in sorted(shadow().items()):
        if not re.match(r'!*\$', f[1]):
            continue  # no password at all
        limits = ((f[4], 1, PW_MAX, 'max days'), (f[3], PW_MIN, 99999, 'min days'),
                  (f[5], PW_WARN, 99999, 'warn days'), (f[6], 0, PW_INACTIVE, 'inactive days'))
        wrong = [what for v, low, high, what in limits if not (v.isdigit() and low <= int(v) <= high)]
        if wrong:
            bad.append(f'{u}: el vencimiento de la clave no cumple la política: {", ".join(wrong)} (ejecute wv-pw-aging)')
        if f[1].startswith('!'):
            continue  # locked: expiry does not matter until it is enabled again
        if f[2] == '0':
            bad.append(f'{u}: la clave debe cambiarse antes de poder usarse')
            continue
        if f[2].isdigit() and int(f[2]) > today():
            bad.append(f'{u}: la fecha de cambio de la clave está en el futuro (revise el reloj)')
        left = pw_left(f)
        if left is None:
            continue
        if left < 0:
            locked_too = f[6].isdigit() and -left > int(f[6])
            bad.append(f'{u}: la clave venció hace {-left} día(s)'
                       + (', cuenta bloqueada por inactividad (un administrador debe poner una nueva)' if locked_too else ''))
        elif left <= PW_WARN:
            bad.append(f'note: {u}: la clave vence en {left} día(s) ({pw_expiry(f)})')
    return bad


# ---------- commands ----------
def cmd_roles(a):
    for r, v in roles().items():
        extra = '' if r in FIXED_ROLES else f" access={access_text(v['access'])}"
        print(f"{r:22}group={r:22}block={nets_text(v['nets']):30}ports={','.join(v['ports']):19} "
              f"vpn={'always' if v['vpn'] else 'only with --vpn'}{extra}")


def cmd_names(a):
    print('\n'.join(managed_users()))


def cmd_used_names(a):
    """Every name ever registered (active or deleted); names are never reused. Names only, no personal data."""
    print('\n'.join(sorted(registry())))


def cmd_rolenames(a):
    print('\n'.join(roles()))


def cmd_list(a):
    print(f"{'USER':22}{'ROLE':22}{'VPN IP':14}{'STATE':10}{'SMB':10}{'PW EXPIRES':22}EXCEPTIONS")
    users = managed_users()
    # read once for the whole list, not once per person (the app asks for this list all the time)
    sh_db, reg = shadow(), registry()
    smb, rules = (smb_states(), ufw_rules()) if users else ({}, {})
    for u in users:
        ip = user_ip(u)
        st = 'disabled' if reg.get(u, {}).get('status') == 'disabled' else 'active'
        vip = ip or ('NO-IP' if has_vpn(u) else '-')
        print(f"{u:22}{role_of(u):22}{vip:14}{st:10}{smb.get(u, 'none'):10}{pw_expiry(sh_db.get(u)):22}"
              f"{','.join(rules.get(ip, []) if ip else []) or '-'}")


def cmd_show(a):
    need_user(a.user)
    u, ip, rec = a.user, user_ip(a.user), registry().get(a.user, {})
    r = roles().get(role_of(u))
    print(f'user={u} role={role_of(u)} status={rec.get("status", "NOT-IN-REGISTRY")}')
    for k in ('name', 'email', 'registered_by', 'created'):
        print(f'{k}={rec.get(k, "-")}')
    if 'authorized_by' in rec:  # typed by hand in older records: kept as it was written
        print(f'authorized_by={rec["authorized_by"]}')
    print(f'admin={ADMIN_PREFIX + u if has_admin(u) else "no"}')
    if r:
        print(f'folders={access_text(folders_of(config(), role_of(u)))}')
    sh_db = shadow()
    print(f'vpn_password_expires={pw_expiry(sh_db.get(u))}')
    if has_admin(u):
        print(f'admin_password_expires={pw_expiry(sh_db.get(ADMIN_PREFIX + u))}')
    print(f'vpn={"yes" if has_vpn(u) else "no"} ip={ip or "-"} smb={smb_state(u)}')
    if has_vpn(u):
        print(f"role ports={','.join(r['ports']) if r else '?'} exceptions={','.join(exceptions(ip)) or '-'}")
        print(f"otp={'yes' if os.path.exists(f'{OTPDIR}/{u}') else 'MISSING'} "
              f"key={rec.get('key_id', 'MISSING')} "
              f"profile={'yes' if os.path.exists(f'{OUT}/{u}.ovpn') else 'no'}")


def cmd_add(a):
    u, rl = a.user, roles()
    check_new_name(u)
    if a.role not in rl:
        die(f'rol desconocido {a.role}; roles: {", ".join(rl)}')
    r = rl[a.role]
    if a.role not in {g.gr_name for g in grp.getgrall()}:
        die(f"el grupo {a.role} no existe (vea shares-sync)")
    if r['vpn'] and a.vpn == 'no':
        die(f'{a.role} siempre tiene acceso VPN')
    vpn = r['vpn'] or a.vpn == 'yes'
    if a.ip and not vpn:
        die('--ip solo tiene sentido con acceso VPN')
    ip = (check_ip(a.ip, r['nets']) if a.ip else free_ip(r['nets'])) if vpn else None
    person = read_person(required=True)  # last: ask only when everything else is valid
    tx, got = Tx(), None
    try:
        tx.do(lambda: sh(['useradd', '-M', '-s', NOLOGIN, '-c', f'{TAG}{a.role}', u]),
              lambda: remove_account(u))
        tx.do(lambda: sh(['usermod', '-aG', a.role, u]))
        if vpn:
            got = vpn_grant(tx, u, ip)
        smb_pw = two_passwords(got[0] if got else None)
        tx.do(lambda: set_smb_password(u, smb_pw, new=True), lambda: sh(['smbpasswd', '-x', u]))
        rec = dict(person, role=a.role, status='active', created=time.strftime('%F'), registered_by=who())
        if got:
            rec['key_id'] = got[2]
        reg_save(u, rec)
    except (Exception, SystemExit) as e:
        tx.rollback()
        die(f'falló el alta y se deshizo: {e}')
    log(f'add {u} role={a.role} vpn={"yes ip=" + ip if vpn else "no"}')
    say(f'creada {u} rol={a.role} vpn={ip or "no (solo red local)"}')
    deliver('CLAVE SAMBA', smb_pw)
    if got:
        show_vpn(u, got[0], got[1])


def cmd_edit(a):
    need_user(a.user)
    new = read_person(required=False)
    if not new:
        die('no hay nada que cambiar')
    reg_set(a.user, **new)
    log(f'edit {a.user} fields={",".join(sorted(new))}')
    say(f'{a.user}: actualizado {", ".join(sorted(new))}')


def cmd_del(a):
    need_user(a.user)
    u = a.user
    need_no_admin(u, 'del')
    guard(u, 'del', a)
    confirm(a, f'¿eliminar a {u} (VPN, Samba y cuenta de Linux)?')
    if has_vpn(u):
        vpn_withdraw(u)
    if u in smb_users():
        sh(['smbpasswd', '-x', u])
    sh(['pkill', '-KILL', '-u', u], check=False)  # open Samba sessions would block userdel
    moved = reassign_files(u)
    remove_account(u)
    reg_set(u, status='deleted', deleted=time.strftime('%F'))  # minimal record, name never reused
    log(f'del {u} files_to_root={moved}')
    say(f'eliminada {u}; {moved} archivo(s) en {SHARES} pasan a root (el grupo no cambia)')
    say('nota: una sesión VPN abierta sigue hasta que se desconecte (no hay socket de gestión)')


def purge_history(u):
    """Drop the old password hashes of one account (only its own lines)."""
    for path in HISTORY:
        if not os.path.exists(path):
            continue
        lines = read(path).splitlines(True)
        keep = [x for x in lines if x.split(':', 1)[0] != u]
        if keep != lines:
            write(path, ''.join(keep), 0o600)


def history_users(path):
    return {x.split(':', 1)[0] for x in read(path).splitlines() if x} if os.path.exists(path) else set()


def remove_account(u, home=False):
    sh(['userdel'] + (['-r'] if home else []) + [u])
    purge_history(u)


def reassign_files(u):
    """Avoid ownerless files (CIS 7.1.12): files in the shares pass to root, keeping their group."""
    uid, n = pwd.getpwnam(u).pw_uid, 0
    for base, dirs, files in os.walk(SHARES):
        for name in dirs + files:
            p = os.path.join(base, name)
            if os.lstat(p).st_uid == uid:
                n += 1
                os.chown(p, 0, -1, follow_symlinks=False)
    return n


def cmd_passwd(a):
    need_vpn(a.user)
    need_active(a.user)  # chpasswd would silently unlock a disabled account
    pw = gen_password()
    set_unix_password(a.user, pw)
    log(f'passwd {a.user}')
    deliver('CLAVE VPN', pw)


def cmd_smb_passwd(a):
    need_active(a.user)
    pw = gen_password()
    set_smb_password(a.user, pw, new=a.user not in smb_users())
    log(f'smb-passwd {a.user}')
    deliver('CLAVE SAMBA', pw)


def cmd_smb_disable(a):
    need_user(a.user)
    sh(['smbpasswd', '-d', a.user])
    log(f'smb-disable {a.user}')
    say(f'{a.user}: Samba desactivado (`enable` lo restaura)')


def cmd_vpn_add(a):
    need_active(a.user)
    u = a.user
    if has_vpn(u):
        die(f'{u} ya tiene acceso VPN')
    r = roles()[role_of(u)]
    ip = check_ip(a.ip, r['nets']) if a.ip else free_ip(r['nets'])
    what = 'acceso VPN' if r['vpn'] else 'acceso REMOTO (desde fuera de la oficina, solo carpetas compartidas)'
    confirm(a, f'¿dar {what} a {u} ({ip})?')
    tx = Tx()
    try:
        pw, url, kid = vpn_grant(tx, u, ip)
        reg_set(u, key_id=kid)
    except (Exception, SystemExit) as e:
        tx.rollback()
        die(f'falló vpn-add y se deshizo: {e}')
    log(f'vpn-add {u} ip={ip}')
    show_vpn(u, pw, url)


def cmd_vpn_del(a):
    need_vpn(a.user)
    u = a.user
    if role_of(u) in FIXED_ROLES:
        die(f'{role_of(u)} siempre tiene acceso VPN; pase primero a {u} a un área (setrole) o use disable')
    confirm(a, f'¿quitar el acceso VPN de {u} (Samba se mantiene)?')
    vpn_withdraw(u)
    lock_unix_password(u)
    reg_set(u, key_id=None)
    log(f'vpn-del {u}')
    say(f'{u}: VPN quitada; Samba sin cambios (una sesión VPN abierta sigue hasta que se desconecte)')


def setrole_vpn(old, new, rl, had_vpn, asked):
    """Will the person have VPN after the change. asked = 'yes' | 'no' | None."""
    if rl[new]['vpn']:
        if asked == 'no':
            die(f'{new} siempre tiene acceso VPN')
        return True
    if old in FIXED_ROLES:
        # never silently: leaving a fixed role must not keep or drop remote access by default
        if asked is None:
            die(f'{old} -> {new}: indique si se mantiene el acceso remoto: --vpn yes o --vpn no')
        return asked == 'yes'
    if asked is None:
        return had_vpn
    return asked == 'yes'


def cmd_setrole(a):
    need_active(a.user)
    u, rl, old = a.user, roles(), role_of(a.user)
    if a.role not in rl:
        die(f'rol desconocido {a.role}; roles: {", ".join(rl)}')
    if a.role == old:
        die(f'{u} ya tiene el rol {old}')
    if a.role not in {g.gr_name for g in grp.getgrall()}:
        die(f"el grupo {a.role} no existe (vea shares-sync)")
    need_no_admin(u, 'setrole')
    guard(u, 'setrole', a)
    r = rl[a.role]
    had_vpn = has_vpn(u)
    keep_vpn = setrole_vpn(old, a.role, rl, had_vpn, a.vpn)
    old_ip = user_ip(u) if had_vpn else None
    stays = bool(old_ip) and keep_vpn and in_nets(old_ip, r['nets'])  # area -> area: same address
    ip = (old_ip if stays else free_ip(r['nets'])) if keep_vpn else None
    note = '' if stays or not old_ip else ' (se quitan las excepciones del firewall)'
    confirm(a, f'¿cambiar a {u}: {old} -> {a.role}, vpn={ip or "no"}{note}?')
    # leave the old access first, so a failure never leaves both roles
    if had_vpn and not stays:
        drop_exceptions(old_ip)
        if not keep_vpn:
            vpn_withdraw(u)
            lock_unix_password(u)
            reg_set(u, key_id=None)
    for g in groups_of(u) & set(rl):
        sh(['gpasswd', '-d', u, g])
    sh(['usermod', '-c', f'{TAG}{a.role}', u])
    sh(['usermod', '-aG', a.role, u])
    reg_set(u, role=a.role)
    got = None
    if keep_vpn and had_vpn:
        if not stays:
            write(ccd_path(u), f'ifconfig-push {ip} {MASK}\n', 0o644)
    elif keep_vpn:
        tx = Tx()
        try:
            got = vpn_grant(tx, u, ip)
            reg_set(u, key_id=got[2])
        except (Exception, SystemExit) as e:
            tx.rollback()
            die(f'el rol cambió, pero falló la configuración de la VPN (se deshizo): {e}; reintente con vpn-add')
    log(f'setrole {u} {old}->{a.role} vpn={ip or "no"}')
    say(f'{u}: {old} -> {a.role}; vpn={ip or "no"}')
    say('nota: las sesiones Samba/VPN abiertas conservan el acceso anterior hasta que se reconecten')
    if got:
        show_vpn(u, got[0], got[1])


def cmd_setip(a):
    need_vpn(a.user)
    u, old = a.user, user_ip(a.user)
    guard(u, 'setip', a)
    new = check_ip(a.ip, roles()[role_of(u)]['nets'], allow=old)
    confirm(a, f'¿mover a {u} de {old} a {new} (las excepciones lo acompañan)?')
    ports = exceptions(old)
    drop_exceptions(old)
    write(ccd_path(u), f'ifconfig-push {new} {MASK}\n', 0o644)
    for p in ports:
        ufw_add(new, p, f'vpn:{u}')
    log(f'setip {u} {old}->{new}')
    say(f'{u}: {old} -> {new}; se aplica en la próxima conexión')


def cmd_fw(a):
    need_vpn(a.user)
    u, ip, port = a.user, user_ip(a.user), check_port(a.port)
    if not ip:
        die(f'{u} no tiene IP fija en su archivo ccd')
    if port in roles()[role_of(u)]['ports']:
        die(f'{port} viene del bloque del rol; cambie el rol en su lugar')
    if a.action == 'add':
        if port in exceptions(ip):
            die(f'{port} ya está permitido para {u}')
        ufw_add(ip, port, f'vpn:{u}')
    else:
        if port not in exceptions(ip):
            die(f'no hay excepción {port} para {u}')
        ufw_del(ip, port)
    log(f'fw {a.action} {u} {ip} {port}')
    say(f'ok: {a.action} excepción {port} para {u} ({ip})')


def cmd_fw_sync(a):
    """Add missing block rules (never deletes)."""
    cur = ufw_rules()
    for name, b in blocks(config()).items():
        for net in b['nets']:
            for p in b['ports']:
                if p not in cur.get(str(net), []):
                    ufw_add(str(net), p, f'vpn-role:{name}')
                    log(f'fw-sync add {name} {net} {p}')
                    say(f'agregada {p} desde {net} ({name})')
    say('reglas de los roles sincronizadas')


def cmd_otp_reset(a):
    need_vpn(a.user)
    guard(a.user, 'otp-reset', a)
    url = make_otp(a.user)
    log(f'otp-reset {a.user}')
    show_otp(a.user, url)


def cmd_key_rotate(a):
    need_vpn(a.user)
    need_active(a.user)
    u = a.user
    guard(u, 'key-rotate', a)
    confirm(a, f'¿revocar el perfil actual de {u} y crear uno nuevo?')
    old = registry().get(u, {}).get('key_id')
    revoke(old)  # first: a leaked profile stops working even if a later step fails
    kid = make_key(u)
    reg_set(u, key_id=kid)
    prof = make_profile(u)
    offer_profile(u)
    log(f'key-rotate {u} revoked={old or "-"}')
    say(f'perfil nuevo: {prof} (el anterior se rechaza en su próxima conexión)')
    say('si la clave o el OTP también pudieron quedar expuestos: ejecute passwd y otp-reset')


def cmd_profile(a):
    need_vpn(a.user)
    path = make_profile(a.user)
    log(f'profile {a.user} ' + ('print' if a.print else 'file'))
    if a.print:
        sys.stdout.write(profile_text(a.user))   # only the profile: `wv-vpn profile u --print > u.ovpn`
        return
    offer_profile(a.user)
    say(f'perfil: {path}')


def smb_unlock(u):
    """Re-enable and clear the automatic lockout. `smbpasswd -e` alone leaves the L flag set."""
    sh(['smbpasswd', '-e', u])
    sh(['pdbedit', '-r', '-u', u, '-z'])        # failed password counter
    sh(['pdbedit', '-r', '-u', u, '-c', '[]'])  # clears D and L, leaves a plain [U] account
    if smb_state(u) != 'active':
        raise RuntimeError(f'la cuenta Samba {u} sigue {smb_state(u)}')


def cmd_disable(a):
    need_user(a.user)
    u = a.user
    need_no_admin(u, 'disable')
    guard(u, 'disable', a)
    if has_vpn(u):
        sh(['usermod', '-L', u])
        if os.path.exists(f'{CCD}/{u}'):
            rename(f'{CCD}/{u}', f'{CCD}/{u}.disabled')
    if u in smb_users():
        sh(['smbpasswd', '-d', u])
    reg_set(u, status='disabled')
    log(f'disable {u}')
    say(f'{u} desactivada (VPN y Samba); las sesiones abiertas siguen hasta que se desconecten')


def cmd_enable(a):
    need_user(a.user)
    u = a.user
    if os.path.exists(f'{CCD}/{u}.disabled'):
        rename(f'{CCD}/{u}.disabled', f'{CCD}/{u}')
        sh(['usermod', '-U', u])
    if u in smb_users():
        smb_unlock(u)
    reg_set(u, status='active')
    log(f'enable {u}')
    say(f'{u} activada; ejecute `passwd` / `smb-passwd` si necesita claves nuevas')


# ---------- admin accounts ----------
def key_blobs(path):
    """Base64 part of every key in an authorized_keys file."""
    if not os.path.exists(path):
        return set()
    return {m.group(1) for m in re.finditer(r'(?:ssh|ecdsa|sk)-\S+\s+(AAAA\S+)', read(path))}


def read_pubkey(path):
    """One bare public key line (no options), not used by any other admin account."""
    try:
        lines = [x.strip() for x in read(path).splitlines() if x.strip()]
    except (OSError, UnicodeError) as e:
        die(f'no se puede leer la llave pública {path}: {e}')
    parts = lines[0].split() if len(lines) == 1 else []
    if len(parts) < 2 or parts[0] not in KEY_TYPES:
        die(f'{path}: se esperaba una línea con una llave pública de tipo {" o ".join(KEY_TYPES)}, sin opciones')
    try:
        sh(['ssh-keygen', '-l', '-f', '-'], inp=lines[0] + '\n')
    except RuntimeError:
        die(f'{path}: no es una llave pública válida')
    for other in [breakglass()] + admin_accounts():
        if parts[1] in key_blobs(f'{HOMES}/{other}/.ssh/authorized_keys'):
            die(f'esa llave ya pertenece a {other}: cada administrador necesita la suya')
    return lines[0]


def lines_of(path):
    return [x for x in read(path).splitlines() if x]


def webmin_users():
    return {x.split(':')[0] for x in lines_of(WEBMIN_USERS)}


def webmin_policy():
    """{module: [permission lines]} from the versioned list. Fails closed: no list, no admin."""
    try:
        text = read(WEBMIN_POLICY)
    except OSError:
        raise RuntimeError(f'no se puede leer {WEBMIN_POLICY}')
    out = {}
    for line in text.splitlines():
        parts = line.split('#', 1)[0].split()
        if not parts:
            continue
        mod, perms = parts[0], parts[1:]
        if not re.match(r'^[a-z0-9][a-z0-9-]*$', mod) or mod in out:
            raise RuntimeError(f'{WEBMIN_POLICY}: módulo no válido o repetido: {mod}')
        if not all(re.match(r'^[a-z_]+=[A-Za-z0-9*_-]+$', x) for x in perms):
            raise RuntimeError(f'{WEBMIN_POLICY}: {mod}: los permisos deben ser nombre=valor')
        if not os.path.isfile(f'{WEBMIN_MODDIR}/{mod}/module.info'):
            raise RuntimeError(f'{WEBMIN_POLICY}: el módulo {mod} no está instalado')
        out[mod] = perms
    if not out:
        raise RuntimeError(f'{WEBMIN_POLICY}: no hay módulos en la lista')
    return out


def module_acls(name):
    return glob.glob(f'{WEBMIN_DIR}/{name}.acl') + glob.glob(f'{WEBMIN_DIR}/*/{name}.acl')


WEBMIN_NOTE = 'Webmin se recarga: el panel web no responde unos segundos y una terminal abierta en él puede cortarse'


def webmin_reload():
    # not `restart`: it would kill a wv-vpn started from the Webmin terminal
    sh(['systemctl', 'reload-or-restart', 'webmin'])
    time.sleep(WEBMIN_SETTLE)


def webmin_diff(name, policy):
    """How one account differs from the list: modules shown and permission files."""
    line = next((x for x in lines_of(WEBMIN_ACL) if x.split(':', 1)[0] == name), '')
    have = set(line.split(':', 1)[1].split()) if line else set()
    bad = []
    if have - set(policy):
        bad.append('módulos no permitidos: ' + ' '.join(sorted(have - set(policy))))
    if set(policy) - have:
        bad.append('módulos que faltan: ' + ' '.join(sorted(set(policy) - have)))
    want = {f'{WEBMIN_DIR}/{m}/{name}.acl': p for m, p in policy.items() if p}
    for path, perms in want.items():
        if not os.path.isfile(path) or sorted(lines_of(path)) != sorted(perms):
            bad.append(f'archivo de permisos ausente o modificado: {path}')
    bad += [f'archivo de permisos que no está en la lista: {x}' for x in module_acls(name) if x not in want]
    return bad


def webmin_apply(name, policy):
    """Make the modules and permission files of one account match the list (no reload)."""
    keep = [x for x in lines_of(WEBMIN_ACL) if x.split(':', 1)[0] != name]
    write(WEBMIN_ACL, '\n'.join(keep + [f'{name}: {" ".join(policy)}']) + '\n', 0o600)
    want = {f'{WEBMIN_DIR}/{m}/{name}.acl': p for m, p in policy.items() if p}
    for f in module_acls(name):
        if f not in want:
            remove(f)
    for path, perms in want.items():
        mkdir(os.path.dirname(path))
        write(path, ''.join(x + '\n' for x in perms), 0o600)


def webmin_add(name, policy):
    # permissions first: the account never exists with the module defaults
    webmin_apply(name, policy)
    # unix password ('x' = PAM), same format as the existing user
    write(WEBMIN_USERS, '\n'.join(lines_of(WEBMIN_USERS) + [f'{name}:x:0']) + '\n', 0o600)
    webmin_reload()


def cmd_webmin_sync(a):
    """Apply webmin-modules.list to every admin account (after editing the list or a Webmin upgrade)."""
    policy = webmin_policy()
    web = webmin_users()
    todo = {x: d for x in admin_accounts() if x in web for d in [webmin_diff(x, policy)] if d}
    if not todo:
        say('el acceso de los administradores a Webmin coincide con la lista')
        return
    for name, diff in todo.items():
        for x in diff:
            print(f'{name}: {x}')
    confirm(a, f'¿aplicar {WEBMIN_POLICY} a {", ".join(todo)}? {WEBMIN_NOTE}')
    for name in todo:
        webmin_apply(name, policy)
        log(f'webmin-sync {name}')
    webmin_reload()
    say('aplicado; los administradores con una sesión de Webmin abierta deben entrar de nuevo')


def webmin_del(name):
    for path in (WEBMIN_USERS, WEBMIN_ACL):
        keep = [x for x in lines_of(path) if x.split(':', 1)[0] != name]
        write(path, ''.join(x + '\n' for x in keep), 0o600)
    for f in module_acls(name):
        remove(f)
    webmin_reload()


def webmin_problems(admins, final, bg):
    """Everything that depends on how Webmin stores its settings: review here after a big Webmin change."""
    if not os.path.exists(WEBMIN_USERS):
        return []
    bad, web = [], webmin_users()
    expected = set(admins) | ({bg} if bg and not final else set())
    bad += [f'usuario de Webmin {x}: no esperado' for x in sorted(web - expected)]
    bad += [f'usuario de Webmin {x}: falta' for x in sorted(set(admins) - web)]
    # no root login (wv-webmin-no-root re-applies both)
    pam = lines_of(WEBMIN_PAM) if os.path.exists(WEBMIN_PAM) else []
    rule = next((i for i, x in enumerate(pam) if re.match(
        r'\s*auth\s+requisite\s+pam_succeed_if\.so\s+user\s*!=\s*root\s*$', x)), None)
    first = next((i for i, x in enumerate(pam) if re.match(r'\s*(@include|auth)\s', x)), None)
    if rule is None or rule != first:
        bad.append(f'webmin: {WEBMIN_PAM} no rechaza primero a root (ejecute wv-webmin-no-root)')
    conf = lines_of(WEBMIN_CONF) if os.path.exists(WEBMIN_CONF) else []
    if [x for x in conf if x.startswith('sudo=')] != ['sudo=0']:
        bad.append(f'webmin: {WEBMIN_CONF} necesita sudo=0 (ejecute wv-webmin-no-root)')
    bad += webmin_pam_problems(conf)
    try:
        policy = webmin_policy()
        for x in sorted(set(admins) & web):
            bad += [f'webmin {x}: {d} (ejecute wv-vpn webmin-sync)' for d in webmin_diff(x, policy)]
    except RuntimeError as e:
        bad.append(f'webmin: {e}')
    return bad + webmin_log_problems()


def webmin_pam_problems(conf):
    """Webmin must check passwords through PAM, else account lockout (faillock) does not apply to it."""
    bad = []
    for key, value in (('pam_only', '1'), ('pam_test_user', WEBMIN_PAM_TESTUSER)):
        if [x for x in conf if x.startswith(key + '=')] != [f'{key}={value}']:
            bad.append(f'webmin: {WEBMIN_CONF} necesita {key}={value} (ejecute wv-webmin-no-root y recargue webmin)')
    if any(p.pw_name == WEBMIN_PAM_TESTUSER for p in pwd.getpwall()):
        bad.append(f'webmin: la cuenta {WEBMIN_PAM_TESTUSER} no debe existir')
    # last start message; a rotated log may have none, then pam_only=1 is the guarantee
    text = read(WEBMIN_ERRLOG) if os.path.exists(WEBMIN_ERRLOG) else ''
    last = re.findall(r'PAM authentication enabled|PAM test failed|Continuing without|PAM use is mandatory', text)
    if last and last[-1] != 'PAM authentication enabled':
        bad.append(f'webmin: PAM no está en uso ({last[-1]}, vea {WEBMIN_ERRLOG})')
    if sh(['systemctl', 'is-active', 'webmin'], check=False).strip() != 'active':
        bad.append('webmin no está en ejecución')
    return bad


def webmin_log_problems():
    """Logs kept by logrotate, never cleared by Webmin (wv-webmin-logs re-applies)."""
    bad = []
    for path in (WEBMIN_CONF, WEBMIN_GCONF):
        lines = lines_of(path) if os.path.exists(path) else []
        if [x for x in lines if x.startswith('logclear=')] != ['logclear=0']:
            bad.append(f'webmin: {path} necesita logclear=0 (ejecute wv-webmin-logs)')
        if 'logrotate=1' in lines:
            bad.append(f'webmin: {path} tiene logrotate=1 (Webmin borraría datos de las entradas rotadas)')
    rot = read(WEBMIN_ROTATE) if os.path.exists(WEBMIN_ROTATE) else ''
    need = (r'/var/webmin/webmin\.log\s', r'/var/webmin/miniserv\.log\s', r'^\s*weekly\s*$', r'^\s*rotate 13\s*$')
    if not all(re.search(x, rot, re.M) for x in need):
        bad.append(f'webmin: {WEBMIN_ROTATE} ausente o modificado (ejecute wv-webmin-logs)')
    if sh(['systemctl', 'is-enabled', 'logrotate.timer'], check=False).strip() != 'enabled':
        bad.append('logrotate.timer no está activado')
    return bad


def system_log_problems():
    """13 weeks of system logs, Samba audit in its own file (wv-log-retention re-applies)."""
    bad = []
    for name in ('rsyslog', 'ufw', 'wv-samba-audit', 'wv-samba-auth'):
        path = os.path.join(LOGROTATE_DIR, name)
        rot = read(path) if os.path.exists(path) else ''
        need = [r'^\s*weekly\s*$', r'^\s*rotate 13\s*$']
        if name == 'wv-samba-audit':
            need.append('^' + re.escape(SAMBA_AUDIT_LOG) + r'\s')
        if name == 'wv-samba-auth':
            need.append('^' + re.escape(SAMBA_AUTH_LOG) + r'\s')
        if not all(re.search(x, rot, re.M) for x in need):
            bad.append(f'registros: {path} ausente o modificado (ejecute wv-log-retention)')
    conf = lines_of(SAMBA_AUDIT_RSYSLOG) if os.path.exists(SAMBA_AUDIT_RSYSLOG) else []
    if [x for x in conf if not x.startswith('#')] != [f':programname, isequal, "smbd_audit" {SAMBA_AUDIT_LOG}', '& stop']:
        bad.append(f'registros: {SAMBA_AUDIT_RSYSLOG} ausente o modificado (ejecute wv-log-retention)')
    if sh(['systemctl', 'is-active', 'rsyslog'], check=False).strip() != 'active':
        bad.append('registros: rsyslog no está activo')
    # read the file: testparm shows only the numeric level, not the debug classes
    conf = read(SAMBA_CONF) if os.path.exists(SAMBA_CONF) else ''
    if not re.search(r'^\s*log level\s*=.*\bauth_audit:3\b', conf, re.M):
        bad.append('registros: smb.conf necesita "log level = 1 auth_audit:3" (no se registrarían los ingresos rechazados)')
    return bad


def cmd_admin_add(a):
    breakglass()  # stop early without a valid site config
    need_active(a.user)
    u, adm = a.user, ADMIN_PREFIX + a.user
    if role_of(u) != ADMIN_ROLE or not has_vpn(u):
        die(f'las cuentas de administración son solo para el rol {ADMIN_ROLE} con VPN (a Webmin se llega por ella)')
    if adm in {p.pw_name for p in pwd.getpwall()} or adm in {g.gr_name for g in grp.getgrall()}:
        die(f'{adm} ya existe')
    if ADMIN_GROUP not in {g.gr_name for g in grp.getgrall()}:
        die(f'el grupo {ADMIN_GROUP} no existe')
    key = read_pubkey(a.pubkey)
    policy = webmin_policy()  # stop early without the module list
    confirm(a, f'¿crear {adm}? {WEBMIN_NOTE}')
    pw = gen_password()
    sshdir = f'{HOMES}/{adm}/.ssh'
    tx = Tx()
    try:
        tx.do(lambda: sh(['useradd', '-m', '-s', ADMIN_SHELL, '-c', ADMIN_TAG + u, adm]),
              lambda: remove_account(adm, home=True))
        tx.do(lambda: sh(['chmod', '750', f'{HOMES}/{adm}']))
        tx.do(lambda: sh(['usermod', '-aG', ADMIN_GROUP, adm]))
        tx.do(lambda: set_unix_password(adm, pw))
        tx.do(lambda: sh(['install', '-d', '-m', '700', '-o', adm, '-g', adm, sshdir]))
        tx.do(lambda: write(f'{sshdir}/authorized_keys', key + '\n', 0o600))
        tx.do(lambda: sh(['chown', f'{adm}:{adm}', f'{sshdir}/authorized_keys']))
        tx.undo.append(lambda: webmin_del(adm))  # before the step: it may fail halfway
        webmin_add(adm, policy)
        reg_set(u, admin={'user': adm, 'created': time.strftime('%F'), 'created_by': who()})
    except (Exception, SystemExit) as e:
        tx.rollback()
        die(f'falló admin-add y se deshizo: {e}')
    log(f'admin-add {adm} owner={u}')
    say(f'creada {adm} (de {u}): sudo + llave SSH + Webmin; sin Samba y sin VPN')
    deliver('CLAVE DE ADMINISTRACIÓN (sudo y Webmin)', pw)


def cmd_admin_passwd(a):
    """Renew the password of ANOTHER admin (forgotten, expired or locked)."""
    need_user(a.user)
    u, adm = a.user, ADMIN_PREFIX + a.user
    if not has_admin(u):
        die(f'{u} no tiene cuenta de administración')
    if who() == adm:
        die('para cambiar su propia clave de administración ejecute `passwd` (pide la actual)')
    confirm(a, f'¿poner una clave nueva generada a {adm}?')
    pw = gen_password()
    set_unix_password(adm, pw)  # also restarts the aging period
    sh(['faillock', '--user', adm, '--reset'])
    log(f'admin-passwd {adm}')
    deliver('CLAVE DE ADMINISTRACIÓN (sudo y Webmin)', pw)


def cmd_admin_del(a):
    bg = breakglass()
    need_user(a.user)
    u, adm = a.user, ADMIN_PREFIX + a.user
    if not has_admin(u):
        die(f'{u} no tiene cuenta de administración')
    if who() == adm:
        die('no puede eliminar la cuenta de administración que está usando')
    if admin_accounts() == [adm] and not a.force:
        die(f'{adm} es la última cuenta de administración; rechazado (--force solo si funciona la consola de {bg})')
    confirm(a, f'¿eliminar a {adm} (cuenta de Linux, carpeta personal, llave SSH y usuario de Webmin)? {WEBMIN_NOTE}')
    sh(['usermod', '-L', adm])  # no new logins while it is removed
    webmin_del(adm)             # also ends its Webmin sessions
    sh(['pkill', '-KILL', '-u', adm], check=False)
    moved = reassign_files(adm)
    remove_account(adm, home=True)
    rec = registry().get(u, {})
    old = dict(rec.pop('admin', {'user': adm}), deleted=time.strftime('%F'), deleted_by=who())
    rec['admin_history'] = rec.get('admin_history', []) + [old]
    reg_save(u, rec)
    log(f'admin-del {adm} owner={u} files_to_root={moved}')
    say(f'eliminada {adm}; la cuenta diaria {u} no cambia')


# ---------- bloqueos (Fail2ban por IP, faillock por cuenta de administración) ----------
FAILLOCK_DENY = 3        # same values as configs/faillock.conf (deny, unlock_time)
FAILLOCK_UNLOCK = 900


def f2b_ufw_rules():
    """[(jail, ip, action)] of the firewall rules Fail2ban left in ufw (comment «by Fail2Ban after N attempts against JAIL»).
    The ban lives in ufw, but Fail2ban only remembers it in memory: after a restart the rule stays and `fail2ban-client` no longer lists it."""
    rules = []
    for line in sh(['ufw', 'status'], check=False).splitlines():
        m = re.match(r'Anywhere(?: \(v6\))?\s+(REJECT|DENY)(?: IN)?\s+(\S+)\s+#\s*by Fail2Ban after \d+ attempts against (\S+)', line)
        if m:
            rules.append((m.group(3), m.group(2), m.group(1)))
    return rules


def banned_ips():
    """[(jail, ip)] banned now: those Fail2ban lists plus the ones that remain only as a ufw rule (see f2b_ufw_rules).
    Empty if there is neither."""
    jails = re.search(r'Jail list:\s*(.*)', sh(['fail2ban-client', 'status'], check=False))
    out = []
    for jail in re.split(r'[,\s]+', jails.group(1).strip()) if jails else []:
        if not jail:
            continue
        ips = re.search(r'Banned IP list:\s*(.*)', sh(['fail2ban-client', 'status', jail], check=False))
        out += [(jail, ip) for ip in (ips.group(1).split() if ips else [])]
    out += [(j, ip) for j, ip, _ in f2b_ufw_rules() if (j, ip) not in out]
    return out


def admin_failures(adm):
    """(valid failures, minutes left of the lock, 0 if not locked) for one admin account, from `faillock`."""
    times = []
    for line in sh(['faillock', '--user', adm], check=False).splitlines():
        m = re.match(r'(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d)\s.*\sV\s*$', line)
        if m:
            times.append(datetime.datetime.strptime(m.group(1), '%Y-%m-%d %H:%M:%S'))
    if len(times) < FAILLOCK_DENY:
        return len(times), 0
    left = FAILLOCK_UNLOCK - (datetime.datetime.now() - max(times)).total_seconds()
    return len(times), max(0, -(-int(left) // 60))


def cmd_bloqueos(a):
    """wv-vpn bloqueos: IPs blocked by Fail2ban and admin accounts locked by too many wrong passwords.
    Lines: ip|JAIL|IP and cuenta|ADM-ACCOUNT|MINUTES-LEFT."""
    for jail, ip in banned_ips():
        say(f'ip|{jail}|{ip}')
    for adm in admin_accounts():
        _, minutes = admin_failures(adm)
        if minutes:
            say(f'cuenta|{adm}|{minutes}')


def cmd_desbloquear(a):
    """wv-vpn desbloquear IP|USUARIO: lift the Fail2ban ban of an IP (in every jail) or the lock of an admin account."""
    target = a.objetivo.strip()
    try:
        ip = str(ipaddress.ip_address(target))
    except ValueError:
        ip = None
    if ip:
        jails = sorted({j for j, i in banned_ips() if i == ip})
        if not jails:
            die(f'{ip} no está bloqueada (vea `wv-vpn bloqueos`)')
        confirm(a, f'¿levantar el bloqueo de {ip} ({", ".join(jails)})?')
        for j in jails:
            sh(['fail2ban-client', 'set', j, 'unbanip', ip], check=False)   # falla si Fail2ban ya no recuerda el bloqueo: queda la regla de ufw
        for _, rip, action in f2b_ufw_rules():                               # regla que Fail2ban dejó en ufw (o no alcanzó a quitar)
            if rip == ip:
                sh(['ufw', 'delete', action.lower(), 'from', ip])
        log(f'desbloquear ip={ip} jaulas={",".join(jails)}')
        return say(f'ok: {ip} desbloqueada ({", ".join(jails)})')
    adm = target if target.startswith(ADMIN_PREFIX) else ADMIN_PREFIX + target
    if not re.fullmatch(r'[a-z][a-z0-9-]{0,40}', adm) or adm not in admin_accounts():
        die(f'«{target}» no es una dirección IP ni una cuenta de administración (adm-USUARIO)')
    tries, _ = admin_failures(adm)
    if not tries:
        die(f'{adm} no tiene intentos fallidos ni bloqueo')
    confirm(a, f'¿levantar el bloqueo de {adm} ({tries} intento(s) fallido(s))?')
    sh(['faillock', '--user', adm, '--reset'])
    log(f'desbloquear cuenta={adm}')
    say(f'ok: {adm} desbloqueada (podrá entrar con su clave actual)')


OPEN_ACCOUNT = 'initial account'


def admin_problems(sshd):
    """sshd/sudo/su policy, admin accounts and Webmin users."""
    bad = []
    users, admins, reg, smb = managed_users(), admin_accounts(), registry(), smb_users()
    allow = set(re.findall(r'^allowgroups\s+(\S+)', sshd, re.M))
    # the initial account keeps SSH and Webmin until an admin account is tested; pending until then
    bg, why = breakglass_info()
    if why:
        bad.append(why)
    final = bool(bg) and ADMIN_GROUP in allow and bg not in allow
    if ADMIN_GROUP not in allow:
        bad.append(f'sshd: AllowGroups no incluye {ADMIN_GROUP}')
    if re.search(r'^allowusers\s', sshd, re.M):
        bad.append('sshd: AllowUsers sigue definido (el acceso es por AllowGroups)')
    if bg and not final:
        bad.append(f'{OPEN_ACCOUNT} {bg} sigue abierta (SSH): ciérrela desde la app de administración '
                   'o con "sudo wv-install --cerrar-cuenta-inicial"')
    if final and not admins:
        bad.append(f'no hay cuenta de administración y {bg} no tiene SSH')
    groups = {g.gr_name: g for g in grp.getgrall()}
    if ADMIN_GROUP not in groups:
        bad.append(f'el grupo {ADMIN_GROUP} no existe')
    else:
        bad += [f'grupo {ADMIN_GROUP}: el miembro {m} no es una cuenta de administración'
                for m in groups[ADMIN_GROUP].gr_mem if m not in admins]
    rules = read(SUDOERS_ADMIN) if os.path.exists(SUDOERS_ADMIN) else ''
    for rx, what in ((rf'^%{ADMIN_GROUP}\s+ALL=\(root\)\s+WV_TOOLS, WV_INSTALL, WV_POWER, WV_RESTART, WV_APT, WV_FW, NOEXEC: WV_READ\s*$',
                      f'la regla de lista cerrada de %{ADMIN_GROUP} (sudo limitado)'),
                     (r'^Defaults\s+timestamp_timeout=5\s*$', 'timestamp_timeout=5')):
        if not re.search(rx, rules, re.M):
            bad.append(f'sudoers {SUDOERS_ADMIN}: falta {what}')
    if not re.search(rf'^\s*auth\s+required\s+pam_wheel\.so\s+use_uid\s+group={SU_GROUP}\s*$', read(PAM_SU), re.M):
        bad.append(f'su: no está restringido al grupo {SU_GROUP}')
    if SU_GROUP not in groups or groups[SU_GROUP].gr_mem:
        bad.append(f'grupo {SU_GROUP}: debe existir y estar vacío')
    for x in admins:
        p = pwd.getpwnam(x)
        owner = p.pw_gecos[len(ADMIN_TAG):].split(',')[0]
        if x != ADMIN_PREFIX + owner or owner not in users:
            bad.append(f'{x}: no tiene cuenta diaria correspondiente')
        else:
            if role_of(owner) != ADMIN_ROLE or not has_vpn(owner) or is_disabled(owner):
                bad.append(f'{x}: su titular {owner} no es una persona activa de {ADMIN_ROLE} con VPN')
            if reg.get(owner, {}).get('admin', {}).get('user') != x:
                bad.append(f'{x}: no está vinculada en el registro de {owner}')
        if p.pw_shell != ADMIN_SHELL:
            bad.append(f'{x}: el intérprete de comandos no es {ADMIN_SHELL}')
        if groups_of(x) - {x} != {ADMIN_GROUP}:
            bad.append(f'{x}: grupos {sorted(groups_of(x))}, se esperaba solo el propio y {ADMIN_GROUP}')
        if locked(x):
            bad.append(f'{x}: la clave de Linux está bloqueada')
        if x in smb:
            bad.append(f'{x}: tiene una entrada en Samba')
        if has_vpn(x):
            bad.append(f'{x}: tiene archivos de VPN')
        home = f'{HOMES}/{x}'
        if not os.path.isdir(home) or os.stat(home).st_mode & 0o027:
            bad.append(f'{x}: carpeta personal ausente o con permisos más abiertos que 750')
        keys = f'{home}/.ssh/authorized_keys'
        if len(key_blobs(keys)) != 1:
            bad.append(f'{x}: authorized_keys debe tener exactamente una llave')
        elif os.stat(keys).st_mode & 0o077 or os.stat(keys).st_uid != p.pw_uid:
            bad.append(f'{x}: authorized_keys debe ser 600 y pertenecer a {x}')
        for other in ([bg] if bg else []) + [y for y in admins if y > x]:
            if key_blobs(keys) & key_blobs(f'{HOMES}/{other}/.ssh/authorized_keys'):
                bad.append(f'{x}: comparte una llave SSH con {other}')
    for u, r in reg.items():
        if 'admin' in r and r['admin'].get('user') not in admins:
            bad.append(f'{u}: el registro tiene una cuenta de administración que no existe')
    bad += webmin_problems(admins, final, bg)
    return bad


# ---------- check ----------
def time_problems():
    """OTP codes and log times need a synchronized clock. timedatectl works with any time daemon."""
    if sh(['timedatectl', 'show', '-p', 'NTPSynchronized', '--value'], check=False).strip() == 'yes':
        return []
    return ['el reloj no está sincronizado (justo tras arrancar espere 1 min; luego revise chronyc sources '
            'y la salida UFW 123/udp + 4460/tcp)']


def ntp_offset(server=None, timeout=1.0):
    """Seconds the server clock is ahead of ours (one SNTP query, nothing is changed), or None.
    Not authenticated: good enough to warn, never used to set the clock."""
    host, port = server or NTP_SERVER
    try:
        addresses = socket.getaddrinfo(host, port, socket.AF_INET, socket.SOCK_DGRAM)
    except OSError:
        return None
    for *_, address in addresses[:2]:
        sent = os.urandom(8)  # the server echoes it: drops replies that do not answer this query
        try:
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
                sock.settimeout(timeout)
                sock.connect(address)
                t1 = time.time()
                sock.send(b'\x23' + bytes(39) + sent)
                reply = sock.recv(512)
                t4 = time.time()
        except OSError:
            continue
        if (len(reply) < 48 or reply[0] & 7 != 4 or reply[0] >> 6 == 3 or not 1 <= reply[1] <= 15
                or reply[24:32] != sent or not any(reply[40:48])):
            continue
        t2, t3 = (int.from_bytes(reply[i:i + 8], 'big') / 2**32 - 2208988800 for i in (32, 40))
        return ((t2 - t1) + (t3 - t4)) / 2
    return None


def clock_problems():
    """The sync flag stays set after the clock jumps (VM paused with its host): measure it."""
    off = ntp_offset()
    if off is None:
        return [f'note: no se pudo comparar el reloj: sin respuesta NTP válida de {NTP_SERVER[0]}']
    if abs(off) <= CLOCK_MAX_OFF:
        return []
    return [f'el reloj va {abs(off):.0f} s {"atrasado" if off > 0 else "adelantado"}: los códigos OTP pueden fallar '
            '(sudo systemctl restart chrony y vuelva a revisar)']


def smbd_problems():
    """With `bind interfaces only`, smbd stays on old addresses until restarted."""
    def setting(name):
        return sh(['testparm', '-s', f'--parameter-name={name}'], check=False).strip()

    listening = set()
    for line in sh(['ss', '-Hltn', 'sport = :445'], check=False).splitlines():
        if len(line.split()) > 3:
            listening.add(line.split()[3].rsplit(':', 1)[0])
    if not listening:
        return ['samba: nada escucha en 445/tcp (systemctl status smbd)']
    if listening & {'0.0.0.0', '*'} or setting('bind interfaces only').lower() != 'yes':
        return []
    links = json.loads(sh(['ip', '-j', '-4', 'addr', 'show']))
    local = {link['ifname']: [x['local'] for x in link.get('addr_info', []) if 'local' in x] for link in links}
    have = {a for addresses in local.values() for a in addresses}
    ipv4 = {a for a in listening if re.fullmatch(r'[0-9.]+', a)}
    bad = [f'samba: smbd escucha en {a}, que este servidor ya no tiene (sudo systemctl restart smbd)'
           for a in sorted(ipv4 - have) if not a.startswith('127.')]
    for item in setting('interfaces').split():
        address = item.split('/')[0]
        if re.fullmatch(r'[0-9.]+', address):
            wanted = [address]
        elif item in local and local[item]:
            wanted = local[item]
        else:
            bad.append(f'samba: la interfaz {item} de smb.conf no tiene dirección IPv4')
            continue
        bad += [f'samba: smbd no escucha en {a} ({item}) (sudo systemctl restart smbd)'
                for a in wanted if a not in ipv4]
    return bad


def audit_problems():
    """auditd running, project rules loaded and its settings (sudo wv-install --etapa 15 re-applies)."""
    bad = []
    if sh(['systemctl', 'is-active', 'auditd'], check=False).strip() != 'active':
        bad.append('auditoría: auditd no está activo')
    wanted = 0
    for name in ('60-wv.rules', '61-wv-privileged.rules'):
        path = os.path.join(AUDIT_RULES_DIR, name)
        if not os.path.exists(path):
            bad.append(f'auditoría: falta {path} (sudo wv-install --etapa 15)')
            continue
        wanted += sum(x.startswith('-a ') for x in lines_of(path))
    loaded = sum(x.startswith(('-a ', '-w ')) for x in
                 sh(['auditctl', '-l'], check=False).splitlines())
    if loaded < wanted:
        bad.append(f'auditoría: {loaded} reglas cargadas, se esperaban {wanted} (sudo augenrules --load)')
    status = sh(['auditctl', '-s'], check=False).splitlines()
    if not {'enabled 1', 'enabled 2'} & {x.strip() for x in status}:
        bad.append('auditoría: el núcleo no está auditando')
    conf = read(AUDITD_CONF) if os.path.exists(AUDITD_CONF) else ''
    for key, value in AUDITD_SETTINGS:
        if not re.search(rf'^\s*{key}\s*=\s*{value}\s*$', conf, re.M | re.I):
            bad.append(f'auditoría: {AUDITD_CONF} necesita "{key} = {value}"')
    return bad


def tool_report(cmd):
    """Lines printed by another tool's own check, and why it did not run (empty list if it did).
    Those checks exit 0 even when they find problems, so any other code means the check itself failed."""
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, errors='replace')
    except OSError as e:
        return [], [f'no se pudo comprobar: {e}']
    lines = [x for x in r.stdout.splitlines() if x.strip()]
    if not r.returncode:
        return lines, []
    why = (r.stderr.strip().splitlines() or [f'código {r.returncode}'])[-1].removeprefix('ERROR: ')
    return lines, [f'no se pudo comprobar: {why}']


def access_problems():
    """Access records and alerts: wv-access checks itself (timer, settings, mail, firewall)."""
    if not os.access(WVACCESS, os.X_OK):
        return [f'accesos: {WVACCESS} no está instalado (sudo wv-install --etapa 14)']
    lines, failed = tool_report([WVACCESS, 'health'])
    return [f'access: {x}' for x in lines + failed]


def integrity_problems(quick=False):
    """File integrity: wv-aide checks itself (settings, timer, baseline) and compares the files now."""
    if not os.access(WVAIDE, os.X_OK):
        return [f'integridad: {WVAIDE} no está instalado (sudo wv-install --etapa 16)']
    lines, failed = tool_report([WVAIDE, 'health'] + (['--cached'] if quick else []))
    return [('note: integrity: ' + x[6:] if x.startswith('note: ') else f'integrity: {x}') for x in lines + failed]


def internet_problems():
    """Access from the internet is optional and handled by wv-internet; it reports its own problems."""
    prog = '/usr/local/sbin/wv-internet'
    if not os.path.exists(prog):
        return []
    lines, failed = tool_report([prog, 'verificar'])
    return lines + [f'internet: {x}' for x in failed]


# ---------- VPN server certificate ----------
MONTHS = {m: i for i, m in enumerate(('Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'), 1)}


def cert_policy():
    """(validity_days, warn_days, problem). An invalid cert.json gives the defaults plus the message to show."""
    if not os.access(CERT_POLICY, os.X_OK):
        return CERT_VALIDITY, CERT_WARN, None
    try:
        values = sh([CERT_POLICY]).split()
    except RuntimeError as e:
        return CERT_VALIDITY, CERT_WARN, str(e).split('ERROR: ', 1)[-1].strip()
    if len(values) != 2 or not all(v.isdigit() for v in values):
        return CERT_VALIDITY, CERT_WARN, 'cert.json: respuesta inesperada de wv-cert-policy'
    return int(values[0]), int(values[1]), None


def cert_info(path=None):
    """Expiry date (YYYY-MM-DD, UTC), days left and SHA-256 fingerprint of a certificate (default: the server's); None if unreadable."""
    path = path or SERVER_CRT
    if not os.path.exists(path):
        return None
    out = sh(['openssl', 'x509', '-in', path, '-noout', '-enddate', '-fingerprint', '-sha256'], check=False)
    end = re.search(r'notAfter=(\w{3})\s+(\d+)\s+[\d:]+\s+(\d{4})', out)
    fp = re.search(r'Fingerprint=([0-9A-Fa-f:]+)', out)
    if not end or end.group(1) not in MONTHS or not fp:
        return None
    day = datetime.date(int(end.group(3)), MONTHS[end.group(1)], int(end.group(2)))
    return {'date': day.isoformat(), 'left': (day - datetime.date(1970, 1, 1)).days - today(), 'fp': fp.group(1).upper()}


def cert_problems():
    """Expired = problem; near expiry = note (same rule as password expiry); wrong cert.json = problem."""
    _, warn, bad = cert_policy()
    found = [f'cert.json: {bad} (ejecute: sudo wv-cert-policy)'] if bad else []
    info = cert_info()
    if info and info['left'] < 0:
        found.append(f"el certificado del servidor VPN venció el {info['date']}: nadie puede conectarse hasta renovarlo (vea la guía de renovación)")
    elif info and info['left'] <= warn:
        found.append(f"note: el certificado del servidor VPN vence en {info['left']} día(s) ({info['date']}): inicie la renovación (wv-vpn cert estado)")
    if cert_prev():
        found.append('note: el certificado VPN se cambió; el anterior se conserva para deshacer (wv-vpn cert cerrar cuando todo funcione)')
    nxt = cert_next()
    if nxt:
        pend = cert_pending(nxt)
        found.append(f"note: renovación del certificado VPN en curso: {len(pend)} persona(s) aún sin el perfil nuevo"
                     + (f" ({', '.join(pend)})" if pend else ' (listo para cambiar: wv-vpn cert estado)'))
    return found


def cert_next():
    """State of a prepared next certificate, or None."""
    if not os.path.exists(CERT_NEXT_STATE):
        return None
    try:
        data = json.loads(read(CERT_NEXT_STATE))
        return data if isinstance(data, dict) and data.get('huella') else None
    except ValueError:
        return None


def cert_prev():
    """State left by `cert cambiar` (old certificate kept for undo), or None."""
    if not os.path.exists(CERT_PREV_STATE):
        return None
    try:
        data = json.loads(read(CERT_PREV_STATE))
        return data if isinstance(data, dict) and data.get('huella') else None
    except ValueError:
        return None


def cert_key():
    return os.path.join(os.path.dirname(SERVER_CRT), 'server.key')


def cert_pubkey(crt=None, key=None):
    """Public key of a certificate or of a private key (PEM text), to prove that they belong together."""
    if crt:
        return sh(['openssl', 'x509', '-in', crt, '-noout', '-pubkey'], check=False).strip()
    return sh(['openssl', 'pkey', '-in', key, '-pubout'], check=False).strip()


def cert_restart():
    """Restart OpenVPN and wait until the service is active and tun0 has 10.8.0.1 (same test as install stage 07)."""
    sh(['systemctl', 'restart', 'openvpn-server@server'])
    for _ in range(10):
        if sh(['systemctl', 'is-active', 'openvpn-server@server'], check=False).strip() == 'active' and \
                '10.8.0.1' in sh(['ip', '-4', 'addr', 'show', 'dev', 'tun0'], check=False):
            return True
        time.sleep(1)
    return False


def cert_put(src_crt, src_key):
    """Replace the server certificate and key with these files (same owner and mode as the ones replaced)."""
    for src, dst in ((src_key, cert_key()), (src_crt, SERVER_CRT)):
        st = os.stat(dst)
        tmp = dst + '.tmp'
        shutil.copyfile(src, tmp)
        os.chmod(tmp, stat.S_IMODE(st.st_mode))
        os.chown(tmp, st.st_uid, st.st_gid)
        os.replace(tmp, dst)


def cert_people():
    """People who must get the new profile: VPN access and not disabled."""
    return [u for u in managed_users() if has_vpn(u) and not ccd_path(u).endswith('.disabled')]


def cert_pending(nxt):
    return [u for u in cert_people() if u not in nxt.get('entregados', {})]


def cert_template_fps(fps):
    """Put exactly these peer-fingerprint lines in the profile template (first one keeps the place of the old line)."""
    text = read(TEMPLATE)
    lines = text.split('\n')
    first = next((i for i, l in enumerate(lines) if re.match(r'\s*peer-fingerprint\s', l)), None)
    if first is None:
        raise RuntimeError(f'{TEMPLATE} no tiene la línea peer-fingerprint')
    out = lines[:first] + [f'peer-fingerprint {f}' for f in fps] + [l for l in lines[first:] if not re.match(r'\s*peer-fingerprint\s', l)]
    write(TEMPLATE, '\n'.join(out), 0o600)


def cert_regen_profiles():
    """Every profile is rebuilt from the template (same keys). Returns the names; they must be delivered again."""
    done = []
    for u in managed_users():
        if has_vpn(u) and os.path.exists(f'{KEYDIR}/{u}.key'):
            make_profile(u)
            done.append(u)
    return done


def find_problems(quick=False):
    bad = time_problems() + clock_problems() + smbd_problems() + aging_problems() + system_log_problems() + audit_problems() + access_problems() + internet_problems() + cert_problems() + integrity_problems(quick)
    rl, reg, users, smb = roles(), registry(), managed_users(), smb_users()
    role_groups = set(rl)
    bad += area_problems() + disk_problems()
    # server and Samba policy
    bad += [f'{OVPN_ROOT}/{f}: systemd lo ejecutaría como VPN (sáquelo de ahí)'
            for f in sorted(os.listdir(OVPN_ROOT)) if f.endswith('.conf')]
    conf = read(SERVERCONF)
    for rx, what in ((r'^server\s+\S+\s+\S+\s+nopool\s*$', 'nopool'),
                     (r'^client-config-dir\s', 'client-config-dir'), (r'^ccd-exclusive\s*$', 'ccd-exclusive'),
                     (r'^tls-crypt-v2\s', 'tls-crypt-v2'), (r'^tls-crypt-v2-verify\s', 'tls-crypt-v2-verify')):
        if not re.search(rx, conf, re.M):
            bad.append(f'server.conf: falta {what}')
    pol = sh(['pdbedit', '-P', 'bad lockout attempt'])
    if not re.search(rf'value is:\s*{SMB_LOCKOUT}\s*$', pol, re.M):
        bad.append(f'samba: "bad lockout attempt" no es {SMB_LOCKOUT}')
    # firewall: every role rule present, no unknown tun0 rule
    rules = ufw_rules()
    ips = {user_ip(u): u for u in users if user_ip(u)}
    block_ports = {str(n): b['ports'] for b in blocks(config()).values() for n in b['nets']}
    for net, ports in block_ports.items():
        for p in ports:
            if p not in rules.get(net, []):
                bad.append(f'ufw: falta la regla del rol {p} desde {net} (fw-sync)')
    for src, ports in rules.items():
        if src in block_ports:
            bad += [f'ufw: regla de más {p} desde el bloque {src}' for p in ports if p not in block_ports[src]]
        elif src not in ips:
            bad.append(f'ufw: la regla de tun0 desde {src} no pertenece a ninguna cuenta ({",".join(ports)})')
        else:
            bad.append(f'note: excepción de {ips[src]}: {",".join(ports)}')
    # ccd files
    seen = {}
    for f in sorted(os.listdir(CCD)):
        u = f[:-len('.disabled')] if f.endswith('.disabled') else f
        if u not in users:
            bad.append(f'ccd {f}: no hay cuenta administrada')
            continue
        ip = ip_in(f'{CCD}/{f}')
        if not ip:
            bad.append(f'ccd {f}: sin ifconfig-push')
            continue
        if ip in seen:
            bad.append(f'ccd {f}: la IP {ip} también la usa {seen[ip]}')
        seen[ip] = f
        r = rl.get(role_of(u))
        if r and not in_nets(ip, r['nets']):
            bad.append(f'ccd {f}: la IP {ip} está fuera del bloque {nets_text(r["nets"])} del rol {role_of(u)}')
        if f.endswith('.disabled') != (reg.get(u, {}).get('status') == 'disabled'):
            bad.append(f'ccd {f}: el estado del archivo no coincide con el del registro')
    # accounts
    sshd = sh(['sshd', '-T'])
    ssh_allowed = set(re.findall(r'^allowusers\s+(\S+)', sshd, re.M))
    ssh_groups = set(re.findall(r'^allowgroups\s+(\S+)', sshd, re.M))
    sudo_text = ''
    for path in SUDOERS:
        if os.path.isdir(path):
            sudo_text += ''.join(read(os.path.join(path, f)) for f in os.listdir(path))
        elif os.path.exists(path):
            sudo_text += read(path)
    sudo_text = re.sub(r'^\s*#(?!include).*$', '', sudo_text, flags=re.M)
    for p in pwd.getpwall():
        if 1000 <= p.pw_uid < 65000 and p.pw_name != breakglass_info()[0] and p.pw_name not in users + admin_accounts():
            bad.append(f'cuenta {p.pw_name}: no la administra wv-vpn (¿sobrante?)')
    for u in users:
        role, rec = role_of(u), reg.get(u)
        if role not in rl:
            bad.append(f'{u}: rol desconocido {role}')
            continue
        if not rec or rec.get('status') == 'deleted':
            bad.append(f'{u}: no está en el registro (o figura eliminada)')
            rec = rec or {}
        elif rec.get('role') != role:
            bad.append(f'{u}: el rol del registro difiere del de la cuenta')
        if pwd.getpwnam(u).pw_shell != NOLOGIN:
            bad.append(f'{u}: el intérprete de comandos no es {NOLOGIN}')
        mine = groups_of(u)
        if mine & role_groups != {role}:
            bad.append(f'{u}: grupos de rol {sorted(mine & role_groups)}, se esperaba {role}')
        if mine & set(PRIVILEGED):
            bad.append(f'{u}: grupo con privilegios {sorted(mine & set(PRIVILEGED))}')
        if u in ssh_allowed or mine & ssh_groups:
            bad.append(f'{u}: tiene permiso en sshd')
        if re.search(rf'(?<![\w-]){re.escape(u)}(?![\w-])', sudo_text):
            bad.append(f'{u}: aparece en sudoers')
        if u not in smb:
            bad.append(f'{u}: no tiene entrada en Samba')
        if role in FIXED_ROLES and not has_vpn(u):
            bad.append(f'{u}: {role} siempre tiene acceso VPN, pero no lo tiene (vpn-add)')
        if not has_vpn(u):
            if not locked(u):
                bad.append(f'{u}: sin VPN pero la clave de Linux no está bloqueada')
            continue
        if locked(u) != (rec.get('status') == 'disabled'):
            bad.append(f'{u}: el bloqueo de la clave de Linux no coincide con el estado')
        for path, what in ((f'{OTPDIR}/{u}', 'el archivo OTP'), (f'{KEYDIR}/{u}.key', 'la llave de cliente')):
            if not os.path.exists(path):
                bad.append(f'{u}: falta {what}')
        if not rec.get('key_id') or rec.get('key_id') in revoked_ids():
            bad.append(f'{u}: identificador de llave ausente o revocado')
    # leftovers
    vpn = {u for u in users if has_vpn(u)}
    for d, suffix in ((OTPDIR, ''), (KEYDIR, '.key')):
        for f in (os.listdir(d) if os.path.isdir(d) else []):
            if (f[:-len(suffix)] if suffix else f) not in vpn:
                bad.append(f'secreto sobrante {d}/{f}')
    bad += [f'entrada de Samba {u}: no hay cuenta administrada' for u in sorted(smb - set(users))]
    bad += [f'{u}: el registro dice que existe pero no hay cuenta'
            for u, r in reg.items() if r.get('status') != 'deleted' and u not in users]
    existing = {p.pw_name for p in pwd.getpwall()}
    for path in HISTORY:
        bad += [f'historial de claves de la cuenta eliminada {u} en {path}' for u in sorted(history_users(path) - existing)]
    remote = [u for u in users if has_vpn(u) and role_of(u) in rl and role_of(u) not in FIXED_ROLES]
    if remote:
        bad.append(f'note: remote VPN access: {", ".join(remote)}')
    bad += admin_problems(sshd)
    return bad


# ---------- areas: group + folder + share ----------
def apply_all(steps, done_log):
    """All or nothing. A closed terminal or Ctrl-C must not leave it halfway."""
    saved = {s: signal.signal(s, signal.SIG_IGN) for s in (signal.SIGHUP, signal.SIGINT, signal.SIGTERM)}
    tx = Tx()
    try:
        try:
            for do, undo in steps:
                tx.do(do, undo)
        except (Exception, SystemExit) as e:
            tx.rollback()
            log(f'FAILED and undone: {done_log}')
            die(f'el cambio falló y se deshizo (ejecute check): {e}')
        log(done_log)
    finally:
        for s, handler in saved.items():
            signal.signal(s, handler)


def plan_or_confirm(a, plan, question):
    """Shows what would change. Returns False when only the plan was asked."""
    if a.plan:
        print('\n'.join(plan))
        return False
    if not a.yes:
        print('\n'.join(plan))
    confirm(a, question)
    return True


def share_dir(name):
    return f'{SHARES}/{name}'


def at_groups(groups):
    return ' '.join(f'@{g}' for g in groups)


def areas_conf(areas):
    out = ['# Written by wv-vpn from /etc/wv-vpn/roles.json: do not edit by hand (wv-vpn shares-sync).\n']
    for name, area in sorted(areas.items()):
        out += [f'\n[{name}]\n', f'   path = {share_dir(name)}\n']
        access = by_group(area['access'])
        readers = [g for g, level in access if level == 'ro']
        writers = [name] + [g for g, level in access if level == 'rw']
        out += [f'   valid users = {at_groups([name] + [g for g, _ in access])}\n']
        if readers:  # with only editors, "read only = no" already says it all
            out += [f'   read list = {at_groups(readers)}\n', f'   write list = {at_groups(writers)}\n']
        out += ['   read only = no\n', '   create mask = 0660\n', '   directory mask = 2770\n']
    return ''.join(out)


def restart_smbd():
    """Restart, never reload: AppArmor only allows a new folder after smbd starts again, and it only
    rebuilds that list when smb.conf is newer than it."""
    sh(['touch', SAMBA_CONF])
    sh(['systemctl', 'restart', 'smbd'])
    sh(['systemctl', 'is-active', 'smbd'])


def shares_step(areas):
    """(do, undo): write the share sections, check the whole Samba configuration, restart."""
    before = read(AREAS_CONF) if os.path.exists(AREAS_CONF) else None
    text = areas_conf(areas)

    def put(content):
        if content is None:
            remove(AREAS_CONF)
        else:
            write(AREAS_CONF, content, 0o644)

    def do():
        put(text)
        try:
            sh(['testparm', '-s'])
            restart_smbd()
        except Exception:
            put(before)  # the step failed, so its own undo is not registered
            restart_smbd()
            raise

    def undo():
        put(before)
        restart_smbd()

    return do, undo


def config_step(data):
    """(do, undo) for roles.json; the previous file also stays in roles.json.prev."""
    before = read(ROLES)
    text = json.dumps(data, indent=2, sort_keys=False) + '\n'
    parse_config(text)

    def do():
        write(ROLES + '.prev', before, 0o640)
        write(ROLES, text, 0o640)
    return do, lambda: write(ROLES, before, 0o640)


def data_disk():
    """(has its own line in fstab, its mount options)"""
    try:
        lines = read(FSTAB).splitlines()
    except OSError:
        return False, []
    for line in lines:
        fields = line.split()
        if len(fields) >= 4 and not fields[0].startswith('#') and fields[1].rstrip('/') == SHARES:
            return True, fields[3].split(',')
    return False, []


def need_disk():
    """Folders must never be created on the system disk because the data disk is not there."""
    if data_disk()[0] and not os.path.ismount(SHARES):
        die(f'el disco de datos no está montado en {SHARES}; no se cambió nada (vea check)')


def disk_problems():
    configured, options = data_disk()
    bad = []
    if configured and not os.path.ismount(SHARES):
        return [f'disco de datos: {FSTAB} tiene {SHARES} pero no está montado (Samba debe seguir detenido; revise el disco)']
    if configured:
        missing = [x for x in ('nodev', 'nosuid', 'noexec', 'nofail') if x not in options]
        if missing:
            bad.append(f'note: disco de datos: agregue {",".join(missing)} a su línea en {FSTAB}')
    if os.path.isdir(SHARES):
        use = shutil.disk_usage(SHARES)
        if use.free < use.total * DISK_MIN_FREE:
            bad.append(f'disco de {SHARES}: solo queda {use.free * 100 // use.total}% libre')
    return bad


def folder_steps(name):
    """Group and folder of one role (fixed or area). Existing ones are kept as they are."""
    path = share_dir(name)
    steps = []
    if name not in {g.gr_name for g in grp.getgrall()}:
        steps.append((lambda: sh(['groupadd', name]), lambda: sh(['groupdel', name])))
    if not os.path.isdir(path):
        steps.append((lambda: sh(['install', '-d', '-m', '2770', '-o', 'root', '-g', name, path]),
                      lambda: sh(['rmdir', path])))
    else:
        steps.append((lambda: (sh(['chown', f'root:{name}', path]), sh(['chmod', '2770', path])), None))
    return steps


def acl_commands(name, group, level):
    """Give `group` the level ('ro', 'rw') or take its access away (None), for what exists and for what is created later."""
    path = share_dir(name)
    change = ['-m', f'g:{group}:{ACL_SET[level]}'] if level else ['-x', f'g:{group}']
    return [['setfacl', '-R', '-P', *change, path],
            ['find', path, '-type', 'd', '-exec', 'setfacl', '-d', *change, '{}', '+']]


def acl_step(name, group, level, before, undo=True):
    def run(value):
        for cmd in acl_commands(name, group, value):
            sh(cmd)

    def do():
        try:
            run(level)
        except Exception:
            if undo:
                run(before)  # a step that fails halfway has no undo registered
            raise

    return do, (lambda: run(before)) if undo else None


def acl_found(name):
    """{group: {'access': perms, 'default': perms}} of the named group entries on the folder of an area."""
    found = {}
    out = sh(['getfacl', '-p', share_dir(name)], check=False)
    for default, group, perms in re.findall(r'^(default:)?group:([^:\s]+):([rwx-]{3})', out, re.M):
        found.setdefault(group, {})['default' if default else 'access'] = perms
    return found


RESTART_NOTE = 'Samba se reinicia: los archivos abiertos en este momento se desconectan'


def cmd_areas(a):
    users = managed_users()
    for name, area in sorted(config()['areas'].items()):
        members = [u for u in users if role_of(u) == name]
        print(f"{name:22}members={len(members):<4}access={access_text(area['access']):30} {' '.join(members)}".rstrip())


def need_area(data, name):
    if name not in data['areas']:
        die(f'no existe el área {name!r}; áreas: {", ".join(sorted(data["areas"])) or "ninguna"}')


def asked_access(a, data, name):
    """{group: 'none'|'ro'|'rw'} from the repeated --grupo / --nivel pairs."""
    if len(a.grupo) != len(a.nivel):
        die('cada --grupo lleva su --nivel (none, ro o rw)')
    out = {}
    for group, level in zip(a.grupo, a.nivel):
        if group == name:
            die(f'{group} es la dueña de la carpeta: siempre edita y no se puede quitar')
        if group == ADMIN_ROLE:
            die(f'{ADMIN_ROLE} no recibe acceso a carpetas de áreas: sus administradores ya llegan a los archivos con sudo')
        if group not in grantees(data, name):
            die(f'grupo desconocido {group!r}; pueden recibir acceso: {", ".join(grantees(data, name))}')
        if group in out:
            die(f'el grupo {group} está repetido')
        out[group] = level
    return out


def level_text(group, level):
    return f'{group}: {LEVELS.get(level, "sin acceso")}'


def cmd_area_add(a):
    need_disk()
    data, name = config(), a.name
    why = area_name_error(name)
    if why:
        die(f'nombre de área no válido {name!r}: {why}')
    if name in data['areas']:
        die(f'el área {name} ya existe')
    if name in {p.pw_name for p in pwd.getpwall()} or name in {g.gr_name for g in grp.getgrall()} \
            or name in registry():
        die(f'{name} ya es un nombre de usuario o de grupo (también de una persona eliminada)')
    path = share_dir(name)
    if os.path.lexists(path):
        die(f'{path} ya existe; muévalo primero')
    data['areas'][name] = {'access': {}}
    access = {g: level for g, level in asked_access(a, data, name).items() if level != 'none'}
    data['areas'][name]['access'] = access
    plan = [f'crear el área {name}', f'  grupo {name} (edita su carpeta)', f'  carpeta {path}',
            *(f'  {level_text(g, level)}' for g, level in by_group(access)),
            *([] if access else ['  ningún otro grupo tiene acceso']),
            '  VPN: no (las personas de un área trabajan en la oficina salvo que se les dé acceso remoto)', f'  {RESTART_NOTE}']
    if not plan_or_confirm(a, plan, f'¿crear el área {name}?'):
        return
    steps = folder_steps(name) + [acl_step(name, g, level, None) for g, level in by_group(access)]
    apply_all(steps + [config_step(data), shares_step(data['areas'])], f'area-add {name} access={access_text(access)}')
    say(f'ok: área {name} creada')


def cmd_area_set(a):
    need_disk()
    data, name = config(), a.name
    need_area(data, name)
    access = data['areas'][name]['access']
    changes = [(g, access.get(g), None if level == 'none' else level)
               for g, level in by_group(asked_access(a, data, name))]
    changes = [(g, before, level) for g, before, level in changes if before != level]
    if not changes:
        die(f'no hay nada que cambiar en {name}' if a.grupo else 'indique al menos un --grupo con su --nivel')
    for g, _, level in changes:
        if level:
            access[g] = level
        else:
            access.pop(g)
    plan = [f'área {name}: cambiar quién entra a su carpeta',
            *(f'  {g}: {LEVELS.get(before, "sin acceso")} -> {LEVELS.get(level, "sin acceso")}' for g, before, level in changes),
            '  vale para los archivos actuales y los nuevos', f'  {RESTART_NOTE}']
    if not plan_or_confirm(a, plan, f'¿aplicar los permisos de {name}?'):
        return
    apply_all([acl_step(name, g, level, before) for g, before, level in changes] + [config_step(data), shares_step(data['areas'])],
              f'area-set {name} ' + ' '.join(f'{g}={level or "none"}' for g, _, level in changes))
    say(f'ok: permisos de {name} cambiados ({", ".join(level_text(g, level) for g, _, level in changes)})')


def cmd_area_del(a):
    need_disk()
    data, name = config(), a.name
    need_area(data, name)
    members = [u for u in managed_users() if role_of(u) == name]  # disabled ones too
    if members:
        die(f'el área {name} aún tiene personas ({", ".join(members)}); páselas a otra (setrole) o elimínelas primero')
    path, base = share_dir(name), f'{SHARES}/{ARCHIVE}'
    dest = f'{base}/{name}-{time.strftime("%Y%m%d-%H%M%S")}'
    del data['areas'][name]
    granted = [(n, x['access'].pop(name)) for n, x in sorted(data['areas'].items()) if name in x['access']]
    plan = [f'eliminar el área {name}', f'  los archivos NO se borran: {path} -> {dest}',
            *([f'  el grupo {name} deja de entrar a: {", ".join(n for n, _ in granted)}'] if granted else []),
            '  allí solo el administrador (sudo) puede llegar a ellos; no se ven en la red',
            f'  se quitan el recurso compartido y el grupo {name}', f'  {RESTART_NOTE}']
    if not plan_or_confirm(a, plan, f'¿eliminar el área {name}?'):
        return
    if os.path.lexists(dest):
        die(f'{dest} ya existe')

    def lock_down():
        sh(['setfacl', '-R', '-P', '-b', dest])
        sh(['chown', '-R', '-h', 'root:root', dest])
        sh(['chmod', '00700', dest])  # five digits: a plain 700 would keep the setgid bit of a directory

    steps = [shares_step(data['areas']), config_step(data),
             *(acl_step(n, name, None, level) for n, level in granted),  # while the group still exists
             (lambda: sh(['install', '-d', '-m', '700', '-o', 'root', '-g', 'root', base]), None)]
    if os.path.isdir(path):
        steps.append((lambda: sh(['mv', '-T', path, dest]), lambda: sh(['mv', '-T', dest, path])))
    apply_all(steps, f'area-del {name} files={dest}')
    # past this point nothing is undone: the area is gone and the files only need to be closed off
    if os.path.isdir(dest):
        lock_down()
    if name in {g.gr_name for g in grp.getgrall()}:
        sh(['groupdel', name])
    say(f'ok: área {name} eliminada; los archivos quedan en {dest}')


def cmd_shares_sync(a):
    """Rebuild groups, folders, permissions and share sections from roles.json. Never deletes folders or files."""
    need_disk()
    data = config()
    plan = ['reponer grupos, carpetas, permisos y recursos compartidos como dice la configuración de áreas',
            '  no se borra ninguna carpeta ni archivo', f'  {RESTART_NOTE}']
    if not plan_or_confirm(a, plan, '¿reponer las carpetas compartidas?'):
        return
    steps = []
    for name in list(FIXED_ROLES) + sorted(data['areas']):  # every group exists before any permission names it
        steps += folder_steps(name)
    for name, area in sorted(data['areas'].items()):
        extra = set(acl_found(name)) - set(area['access']) if os.path.isdir(share_dir(name)) else set()
        for g, level in [*by_group(area['access']), *((g, None) for g in sorted(extra))]:
            steps.append(acl_step(name, g, level, None, undo=False))
    steps.append(shares_step(data['areas']))
    apply_all(steps, 'shares-sync')
    say('carpetas y recursos compartidos sincronizados')


def area_problems():
    """Every area has its group, folder, permissions and share; nothing extra is shared by wv-areas.conf."""
    data, bad = config(), []
    groups = {g.gr_name: g.gr_gid for g in grp.getgrall()}
    for name in list(FIXED_ROLES) + sorted(data['areas']):
        path = share_dir(name)
        if name not in groups:
            bad.append(f'rol {name}: el grupo {name} no existe (shares-sync)')
            continue
        if not os.path.isdir(path):
            bad.append(f'rol {name}: falta la carpeta {path} (shares-sync)')
            continue
        st = os.stat(path)
        if st.st_uid != 0 or st.st_gid != groups[name] or (st.st_mode & 0o7777) != 0o2770:
            # with an ACL the group bits show the mask, so rwx is still expected there
            bad.append(f'rol {name}: {path} debe ser root:{name} 2770 (shares-sync)')
        if name in data['areas']:
            access, found = data['areas'][name]['access'], acl_found(name)
            for g in sorted(set(access) | set(found)):
                perms = ACL_SET.get(access.get(g), '').lower()
                if found.get(g) != ({'access': perms, 'default': perms} if perms else None):
                    bad.append(f'área {name}: los permisos de {g} sobre {path} no coinciden con la configuración '
                               f'({level_text(g, access.get(g))}) (shares-sync)')
    want = areas_conf(data['areas'])
    have = read(AREAS_CONF) if os.path.exists(AREAS_CONF) else ''
    if have != want:
        bad.append(f'samba: {AREAS_CONF} no coincide con las áreas (shares-sync)')
    listing = sh(['testparm', '-s'], check=False)
    shared = set(re.findall(r'^\[([^\]]+)\]', listing, re.M)) - {'global'}
    wanted = set(FIXED_ROLES) | set(data['areas'])
    bad += [f'samba: el recurso [{x}] no pertenece a ningún rol' for x in sorted(shared - wanted)]
    bad += [f'samba: falta el recurso [{x}]' for x in sorted(wanted - shared)]
    return bad


def cmd_check(a):
    found = find_problems(getattr(a, 'quick', False))
    found.sort(key=lambda x: not x.startswith(OPEN_ACCOUNT))  # first, so it is not lost among others
    problems = [x for x in found if not x.startswith('note: ')]
    for x in found:
        print(x if x.startswith('note: ') else f'PROBLEM: {x}')
    print(f'check: {len(problems)} problem(s)')
    if problems:
        sys.exit(1)


def cmd_claves(a):
    """wv-vpn claves [--todas]: passwords that expire soon, one per line: usuario|tipo|vence|dias|estado (read-only).
    tipo = administrador (adm-*) or usuario. Without --todas only those with <= the warning days left (or already expired).
    Locked accounts and passwords that never expire are not listed (same rule as `check`); Samba passwords do not expire."""
    for problem in load_pw_policy():
        print('note: ' + problem, file=sys.stderr)
    for u, f in sorted(shadow().items()):
        if not re.match(r'\$', f[1]) or f[2] == '0':
            continue  # locked, no password, or must be changed at the next login
        left = pw_left(f)
        if left is None or (left > PW_WARN and not a.todas):
            continue
        kind = 'administrador' if u.startswith(ADMIN_PREFIX) else 'usuario'
        date = time.strftime('%F', time.gmtime((today() + left) * 86400))
        print(f'{u}|{kind}|{date}|{left}|{"vencida" if left < 0 else "por_vencer" if left <= PW_WARN else "vigente"}')


# plazos: the two policy files, edited only through here (the validators wv-pw-policy / wv-cert-policy own the limits)
def plazos_grupos():
    """group -> (json file, validator, its path variable, keys in the validator's order, current values)."""
    problems = load_pw_policy()
    for text in problems + [cert_policy()[2] or '']:
        if text:
            print('note: ' + text, file=sys.stderr)
    return {'claves': (PW_JSON, PW_POLICY, 'WV_PW_JSON', ('max_days', 'min_days', 'warn_days', 'inactive_days'),
                       (PW_MAX, PW_MIN, PW_WARN, PW_INACTIVE)),
            'cert': (CERT_JSON, CERT_POLICY, 'WV_CERT_JSON', ('validity_days', 'warn_days'), cert_policy()[:2])}


def plazos_validar(group, path):
    """Run the group's validator on `path`; returns its complaint or None."""
    _, tool, envvar, _, _ = group
    if not os.access(tool, os.X_OK):
        return f'{tool} no está instalado'
    r = subprocess.run([tool], capture_output=True, text=True, env={**os.environ, envvar: path})
    return (r.stderr or r.stdout).strip().split('ERROR: ', 1)[-1] if r.returncode else None


def cmd_plazos(a):
    """wv-vpn plazos [grupo.dato=días ...]: without values, show the expiry periods (claves.* and cert.*);
    with values, change them all or none. Passwords: the new values are applied to the accounts (wv-pw-aging)."""
    groups = plazos_grupos()
    now = {g: dict(zip(v[3], v[4])) for g, v in groups.items()}
    if not a.valores:
        for g, vals in now.items():
            for key, v in vals.items():
                say(f'{g}.{key}={v}')
        return
    new = {g: dict(v) for g, v in now.items()}
    for item in a.valores:
        name, _, value = item.partition('=')
        g, _, key = name.partition('.')
        if key not in new.get(g, {}) or not value.isdigit():
            die(f'plazos: «{item}» no es válido (use grupo.dato=días, por ejemplo claves.max_days=300; datos: '
                + ', '.join(f'{g}.{k}' for g, v in now.items() for k in v) + ')')
        new[g][key] = int(value)
    diff = [(g, k, now[g][k], v) for g in groups for k, v in new[g].items() if v != now[g][k]]
    if not diff:
        die('no hay nada que cambiar')
    changed = sorted({g for g, *_ in diff})
    summary = ' '.join(f'{g}.{k}={old}->{v}' for g, k, old, v in diff)
    confirm(a, 'cambiar los plazos? ' + summary)
    saved = {}
    for g in changed:
        path = groups[g][0]
        saved[g] = (read(path), stat.S_IMODE(os.stat(path).st_mode)) if os.path.exists(path) else None
        write(path, json.dumps(new[g], indent=2) + '\n', saved[g][1] if saved[g] else 0o640)
    try:
        for g in changed:
            bad = plazos_validar(groups[g], groups[g][0])
            if bad:
                raise RuntimeError(bad)
        if 'claves' in changed:
            sh([PW_AGING])
    except RuntimeError as e:
        for g, old in saved.items():
            if old:
                write(groups[g][0], old[0], old[1])
            else:
                remove(groups[g][0])
        die(f'no se cambió nada: {str(e).split("ERROR: ", 1)[-1]}')
    log(f'plazos {summary}')
    for g, k, old, v in diff:
        say(f'{g}.{k}: {old} -> {v}')
    if 'claves' in changed:
        say('aplicado a las cuentas existentes')


READ_ONLY = ('roles', 'list', 'names', 'rolenames', 'used-names', 'check', 'claves', 'show', 'bloqueos', 'areas')


def reads_only(a):
    """True si la orden solo lee (no toma el candado de las herramientas wv, que sirve para los cambios)."""
    if a.cmd in READ_ONLY:
        return True
    if a.cmd == 'plazos':
        return not a.valores
    return a.cmd == 'cert' and a.accion == 'estado'


def cmd_cert(a):
    """wv-vpn cert estado|preparar|entregado|descartar|cambiar|deshacer|cerrar|plantilla: renewal of the VPN server certificate without a cut."""
    acts = {'estado': cert_estado, 'preparar': cert_preparar, 'entregado': cert_entregado,
            'descartar': cert_descartar, 'plantilla': cert_plantilla, 'cambiar': cert_cambiar,
            'deshacer': cert_deshacer, 'cerrar': cert_cerrar}
    if a.accion not in acts:
        die('uso: wv-vpn cert estado|preparar|entregado USUARIO...|descartar|cambiar|deshacer|cerrar')
    if a.usuarios and a.accion != 'entregado':
        die(f'cert {a.accion}: no lleva nombres')
    acts[a.accion](a)


def cert_estado(a):
    """Read-only report as key=value lines (also read by the app)."""
    info = cert_info()
    if not info:
        die(f'no se pudo leer el certificado del servidor ({SERVER_CRT})')
    validity, warn, bad = cert_policy()
    state = 'vencido' if info['left'] < 0 else 'por_vencer' if info['left'] <= warn else 'vigente'
    print(f"certificado={state}\nvence={info['date']}\ndias_restantes={info['left']}\nhuella={info['fp']}")
    print(f'vigencia_proximo_dias={validity}\naviso_dias={warn}\nplazos={"invalidos" if bad else "validos"}')
    if bad:
        print(f'plazos_error={bad}')
    prev = cert_prev()
    if prev:
        print(f"anterior_huella={prev['huella']}\nanterior_cambiado={prev.get('cambiado', '')}")
    nxt = cert_next()
    if not nxt:
        print('siguiente=no')
        return
    pend = cert_pending(nxt)
    people = cert_people()
    print(f"siguiente={'listo' if not pend else 'preparado'}\nsiguiente_huella={nxt['huella']}\nsiguiente_vence={nxt.get('vence', '')}")
    print(f"siguiente_preparado={nxt.get('preparado', '')}\nentregados={len(people) - len(pend)}/{len(people)}\npendientes={','.join(pend)}")


def cert_preparar(a):
    if cert_next() or os.path.exists(CERT_NEXT_DIR):
        die('ya hay un certificado siguiente preparado (wv-vpn cert estado); para empezar de nuevo: wv-vpn cert descartar')
    cur = cert_info()
    if not cur:
        die(f'no se pudo leer el certificado del servidor ({SERVER_CRT})')
    validity, _, bad = cert_policy()
    if bad:
        die(f'cert.json no es valido, corrijalo antes: {bad}')
    if not os.path.exists(TEMPLATE) or 'peer-fingerprint' not in read(TEMPLATE):
        die(f'falta {TEMPLATE} o no tiene peer-fingerprint')
    mkdir(CERT_NEXT_DIR)
    crt, key = f'{CERT_NEXT_DIR}/server.crt', f'{CERT_NEXT_DIR}/server.key'
    sh(['openssl', 'req', '-x509', '-newkey', 'ec', '-pkeyopt', 'ec_paramgen_curve:secp384r1', '-sha384', '-nodes',
        '-days', str(validity), '-subj', '/CN=wv-server', '-keyout', key, '-out', crt])
    os.chmod(key, 0o600)
    os.chmod(crt, 0o644)
    nxt = cert_info(crt)
    if not nxt:
        raise RuntimeError('no se pudo leer el certificado nuevo')
    # the old certificate and key are untouched: from here profiles trust both, the server still uses the old one
    write(CERT_NEXT_STATE, json.dumps({'huella': nxt['fp'], 'vence': nxt['date'], 'preparado': time.strftime('%F'),
                                       'entregados': {}}, indent=2) + '\n', 0o600)
    cert_template_fps([cur['fp'], nxt['fp']])
    done = cert_regen_profiles()
    log(f"cert preparar next={nxt['fp']} profiles={len(done)}")
    say(f"certificado siguiente creado: vence {nxt['date']}, huella {nxt['fp']}")
    say(f"perfiles regenerados con las dos huellas ({len(done)}): {', '.join(done) or '-'}  (carpeta {OUT})")
    say('el servidor sigue usando el certificado actual; entregue cada perfil y marque: wv-vpn cert entregado USUARIO')


def cert_entregado(a):
    nxt = cert_next()
    if not nxt:
        die('no hay certificado siguiente preparado (wv-vpn cert preparar)')
    if not a.usuarios:
        die('uso: wv-vpn cert entregado USUARIO...')
    people = cert_people()
    for u in a.usuarios:
        if u not in people:
            die(f'{u}: no es una persona con VPN activa')
    nxt.setdefault('entregados', {}).update({u: time.strftime('%F') for u in a.usuarios})
    write(CERT_NEXT_STATE, json.dumps(nxt, indent=2) + '\n', 0o600)
    log(f"cert entregado {','.join(a.usuarios)}")
    pend = cert_pending(nxt)
    say(f"marcado: {', '.join(a.usuarios)}. Faltan {len(pend)}" + (f": {', '.join(pend)}" if pend else ' (ninguno: se puede cambiar el certificado)'))


def cert_descartar(a):
    nxt = cert_next()
    if not nxt and not os.path.exists(CERT_NEXT_DIR):
        die('no hay certificado siguiente preparado')
    confirm(a, 'descartar el certificado siguiente? Los perfiles entregados con dos huellas siguen funcionando; se regeneran con una sola')
    cur = cert_info()
    if not cur:
        die(f'no se pudo leer el certificado del servidor ({SERVER_CRT})')
    cert_template_fps([cur['fp']])
    done = cert_regen_profiles()
    for f in ('server.crt', 'server.key'):
        if os.path.exists(f'{CERT_NEXT_DIR}/{f}'):
            os.remove(f'{CERT_NEXT_DIR}/{f}')
    if os.path.isdir(CERT_NEXT_DIR):
        os.rmdir(CERT_NEXT_DIR)
    if os.path.exists(CERT_NEXT_STATE):
        os.remove(CERT_NEXT_STATE)
    log('cert descartar')
    say(f'certificado siguiente descartado; perfiles regenerados con la huella actual ({len(done)})')


def confirm_typed(a, word, text):
    """Destructive step: the person must type a word (not just y). --yes skips it for scripts and tests."""
    if a.yes:
        return
    if not sys.stdin.isatty():
        die('requiere --yes (sin terminal para preguntar)')
    if input(f'{text}\nEscriba {word} para continuar: ').strip() != word:
        die('cancelado', 2)


def cert_cambiar(a):
    nxt = cert_next()
    if not nxt:
        die('no hay certificado siguiente preparado (wv-vpn cert preparar)')
    if cert_prev() or os.path.exists(CERT_PREV_DIR):
        die('ya hay un cambio anterior sin cerrar: wv-vpn cert cerrar (o cert deshacer)')
    nc, nk = f'{CERT_NEXT_DIR}/server.crt', f'{CERT_NEXT_DIR}/server.key'
    new, cur = cert_info(nc), cert_info()
    if not new or not os.path.exists(nk) or not cur:
        die(f'faltan o no se pueden leer los certificados ({CERT_NEXT_DIR} / {SERVER_CRT})')
    if new['fp'] != nxt['huella']:
        die('el certificado de la carpeta next no coincide con el preparado (huella distinta): wv-vpn cert descartar y vuelva a preparar')
    if not cert_pubkey(crt=nc) or cert_pubkey(crt=nc) != cert_pubkey(key=nk):
        die('la llave de la carpeta next no corresponde a su certificado')
    pend = cert_pending(nxt)
    if pend and not a.force:
        die(f"faltan por recibir el perfil nuevo: {', '.join(pend)}. Esas personas perderian la VPN hasta recibirlo "
            '(entreguelo y marque: wv-vpn cert entregado USUARIO; o use --force)')
    confirm_typed(a, 'CAMBIAR', f"Se pondra en uso el certificado nuevo (huella {new['fp'][:23]}...) y se reiniciara OpenVPN: las sesiones VPN se cortan unos segundos."
                  + (f" Sin el perfil nuevo: {', '.join(pend)}." if pend else ''))
    mkdir(CERT_PREV_DIR)
    shutil.copyfile(SERVER_CRT, f'{CERT_PREV_DIR}/server.crt')
    shutil.copyfile(cert_key(), f'{CERT_PREV_DIR}/server.key')
    os.chmod(f'{CERT_PREV_DIR}/server.key', 0o600)
    os.chmod(f'{CERT_PREV_DIR}/server.crt', 0o644)
    try:
        cert_put(nc, nk)
        if not cert_restart():
            raise RuntimeError('OpenVPN no quedo activo con el certificado nuevo')
        if (cert_info() or {}).get('fp') != new['fp']:
            raise RuntimeError('el servidor no quedo con el certificado nuevo')
    except (RuntimeError, OSError) as e:
        cert_put(f'{CERT_PREV_DIR}/server.crt', f'{CERT_PREV_DIR}/server.key')
        back = cert_restart()
        for f in os.listdir(CERT_PREV_DIR):
            os.remove(f'{CERT_PREV_DIR}/{f}')
        os.rmdir(CERT_PREV_DIR)
        log(f'cert cambiar FAILED ({e}); restored={back}')
        die(f"fallo el cambio ({e}); se restauro el certificado anterior" + ('' if back else ' PERO OpenVPN no arranco: journalctl -u openvpn-server@server'))
    write(CERT_PREV_STATE, json.dumps({'huella': cur['fp'], 'vence': cur['date'], 'cambiado': time.strftime('%F')}, indent=2) + '\n', 0o600)
    for f in ('server.crt', 'server.key'):
        os.remove(f'{CERT_NEXT_DIR}/{f}')
    os.rmdir(CERT_NEXT_DIR)
    os.remove(CERT_NEXT_STATE)
    cert_template_fps([new['fp'], cur['fp']])   # both stay until `cert cerrar`: the delivered profiles and the undo keep working
    log(f"cert cambiar old={cur['fp']} new={new['fp']} pending={','.join(pend)}")
    say(f"certificado cambiado: el servidor usa ahora la huella {new['fp']} (vence {new['date']}); OpenVPN activo")
    say(f"respaldo del anterior en {CERT_PREV_DIR}. Si algo falla: wv-vpn cert deshacer. Cuando todo funcione: wv-vpn cert cerrar")
    say('el administrador debe revisar y aceptar los cambios de integridad: sudo wv-aide review, luego sudo wv-aide accept')


def cert_deshacer(a):
    prev = cert_prev()
    if not prev or not os.path.exists(f'{CERT_PREV_DIR}/server.crt') or not os.path.exists(f'{CERT_PREV_DIR}/server.key'):
        die('no hay un cambio que deshacer (solo es posible hasta cert cerrar)')
    confirm_typed(a, 'DESHACER', 'Se volvera al certificado anterior y se reiniciara OpenVPN (el nuevo se descarta).')
    cert_put(f'{CERT_PREV_DIR}/server.crt', f'{CERT_PREV_DIR}/server.key')
    ok = cert_restart()
    nxt = cert_next()   # a renewal prepared after the switch keeps its fingerprint
    cert_template_fps([prev['huella']] + ([nxt['huella']] if nxt else []))
    done = cert_regen_profiles()
    for f in os.listdir(CERT_PREV_DIR):
        os.remove(f'{CERT_PREV_DIR}/{f}')
    os.rmdir(CERT_PREV_DIR)
    os.remove(CERT_PREV_STATE)
    log(f"cert deshacer restored={prev['huella']} active={ok}")
    if not ok:
        die('se restauro el certificado anterior PERO OpenVPN no quedo activo: journalctl -u openvpn-server@server')
    say(f"certificado anterior restaurado (huella {prev['huella']}); OpenVPN activo; perfiles regenerados con esa huella ({len(done)})")


def cert_cerrar(a):
    prev = cert_prev()
    if not prev:
        die('no hay un cambio abierto (wv-vpn cert cambiar)')
    cur = cert_info()
    if not cur:
        die(f'no se pudo leer el certificado del servidor ({SERVER_CRT})')
    confirm(a, 'cerrar el cambio? Se quita la huella vieja de los perfiles nuevos y se borra la copia de la llave anterior (ya no se podra deshacer)')
    nxt = cert_next()   # a renewal prepared after the switch keeps its fingerprint
    cert_template_fps([cur['fp']] + ([nxt['huella']] if nxt else []))
    done = cert_regen_profiles()
    if os.path.isdir(CERT_PREV_DIR):
        for f in os.listdir(CERT_PREV_DIR):
            os.remove(f'{CERT_PREV_DIR}/{f}')
        os.rmdir(CERT_PREV_DIR)
    remove(CERT_PREV_STATE)
    log('cert cerrar')
    say(f'cambio cerrado: plantilla y perfiles con la huella actual ({len(done)}); copia anterior borrada')


def cert_plantilla(a):
    """Internal (install stage 07): the template must carry the current fingerprint plus the next one, if prepared."""
    cur = cert_info()
    if not cur:
        die(f'no se pudo leer el certificado del servidor ({SERVER_CRT})')
    nxt, prev = cert_next(), cert_prev()
    fps = [cur['fp']] + [x['huella'] for x in (nxt, prev) if x]
    cert_template_fps(fps)
    say('plantilla: ' + ' + '.join(f[:11] + '...' for f in fps))



# ---------- --json: the same commands, one JSON object for the app ----------
def _kv(text):
    """key=value tokens of every line -> dict (first one wins)."""
    d = {}
    for line in text.splitlines():
        for tok in line.split():
            if '=' in tok:
                k, v = tok.split('=', 1)
                d.setdefault(k, v)
    return d


def _levels(text):
    """'a:ro,b:rw' ('-' = none) -> {'a': 'ro', 'b': 'rw'}"""
    return dict(x.split(':', 1) for x in text.split(',') if ':' in x)


def _list_rows(text):
    keys = ('usuario', 'rol', 'ip_vpn', 'estado', 'samba', 'clave_vence', 'excepciones')
    rows = []
    for line in text.splitlines()[1:]:
        f = line.split()
        if len(f) >= 7:
            r = dict(zip(keys, f))
            r['estado'] = 'desactivado' if r['estado'] == 'disabled' else 'activo'
            r['excepciones'] = [] if r['excepciones'] == '-' else r['excepciones'].split(',')
            rows.append(r)
    return rows


def json_data(a, text):
    """Structured form of a read command's printed text (None = no structured form: only the lines)."""
    cmd = a.cmd
    if cmd == 'list':
        return {'personas': _list_rows(text)}
    if cmd in ('names', 'rolenames', 'used-names'):
        return {'nombres': text.split()}
    if cmd == 'roles':
        out = {}
        for line in text.splitlines():
            f = line.split()
            if f:
                d = _kv(line)
                out[f[0]] = {'grupo': d.get('group', f[0]), 'bloque': d.get('block', '-'),
                             'puertos': [x for x in d.get('ports', '').split(',') if x],
                             'vpn': 'siempre' if d.get('vpn') == 'always' else 'con_opcion'}
        return {'roles': out}
    if cmd == 'areas':
        out = {}
        for line in text.splitlines():
            f = line.split()
            if f:
                out[f[0]] = {'acceso': _levels(_kv(line).get('access', '-')),
                             'miembros': [x for x in f[1:] if '=' not in x]}
        return {'areas': out}
    if cmd == 'show':
        d = _kv(text)
        for line in text.splitlines():      # the person's data may hold spaces: the whole rest of the line
            k, _, v = line.partition('=')
            if k in ('name', 'email', 'registered_by', 'authorized_by', 'created'):
                d[k] = v
        d['puertos'] = [x for x in d.pop('ports', '').split(',') if x] if 'ports' in d else []
        d['carpetas'] = _levels(d.pop('folders', '-'))
        return {'persona': d}
    if cmd == 'check':
        lines = text.splitlines()
        return {'problemas': [x[9:] for x in lines if x.startswith('PROBLEM: ')],
                'avisos': [x[6:] for x in lines if x.startswith('note: ')],
                'revisado': any(x.startswith('check: ') for x in lines)}
    if cmd == 'claves':
        keys = ('usuario', 'tipo', 'vence', 'dias', 'estado')
        rows = [dict(zip(keys, x.split('|'))) for x in text.splitlines() if x.count('|') == 4]
        for r in rows:
            r['dias'] = int(r['dias'])
        return {'claves': rows}
    if cmd == 'plazos' and not a.valores:
        out = {}
        for line in text.splitlines():
            name, _, value = line.partition('=')
            group, _, key = name.partition('.')
            out.setdefault(group, {})[key] = int(value)
        return out
    if cmd == 'bloqueos':
        rows = [x.split('|') for x in text.splitlines() if x.count('|') == 2]
        return {'ips': [{'jaula': j, 'ip': v} for k, j, v in rows if k == 'ip'],
                'cuentas': [{'cuenta': j, 'minutos': int(v)} for k, j, v in rows if k == 'cuenta']}
    if cmd == 'cert' and a.accion == 'estado':
        d = _kv(text)
        d['pendientes'] = [x for x in d.get('pendientes', '').split(',') if x]
        return {'certificado': d}
    return None


def main():
    shared = argparse.ArgumentParser(add_help=False)
    shared.add_argument('--force', action='store_true', help='allow protected ops (administration access)')
    shared.add_argument('--yes', action='store_true', help='no confirmation prompt')
    shared.add_argument('--json', action='store_true', help='one JSON object on stdout (for the app): ok, datos, secretos, salida')
    ap = argparse.ArgumentParser(prog='wv-vpn', description='Watchtower Vault account admin (Samba + VPN)',
                                 epilog='add/edit ask for the person data (or read 2 lines from stdin)')
    sp = ap.add_subparsers(dest='cmd', required=True)

    def add(name, fn, *pos):
        p = sp.add_parser(name, parents=[shared])
        for x in pos:
            p.add_argument(x)
        p.set_defaults(fn=fn)
        return p

    def vpn_flag(p):
        p.add_argument('--vpn', nargs='?', choices=('yes', 'no'), const='yes',
                       help='remote (VPN) access for a person of an area; sistemas and direccion always have it')

    add('roles', cmd_roles)
    add('list', cmd_list)
    add('names', cmd_names)
    add('rolenames', cmd_rolenames)
    add('used-names', cmd_used_names)
    add('cert', cmd_cert, 'accion').add_argument('usuarios', nargs='*')
    add('check', cmd_check).add_argument(
        '--quick', action='store_true', help='file integrity: show the last comparison instead of comparing now')
    add('claves', cmd_claves).add_argument('--todas', action='store_true', help='list every password that expires, not only the ones near expiry')
    add('plazos', cmd_plazos).add_argument('valores', nargs='*', help='grupo.dato=días (sin valores: muestra los actuales)')
    add('fw-sync', cmd_fw_sync)
    add('webmin-sync', cmd_webmin_sync)
    add('show', cmd_show, 'user')
    p = add('add', cmd_add, 'user')
    p.add_argument('--role', required=True)
    p.add_argument('--ip')
    vpn_flag(p)
    add('edit', cmd_edit, 'user')
    add('del', cmd_del, 'user')
    add('disable', cmd_disable, 'user')
    add('enable', cmd_enable, 'user')
    vpn_flag(add('setrole', cmd_setrole, 'user', 'role'))
    add('smb-passwd', cmd_smb_passwd, 'user')
    add('smb-disable', cmd_smb_disable, 'user')
    add('vpn-add', cmd_vpn_add, 'user').add_argument('--ip')
    add('vpn-del', cmd_vpn_del, 'user')
    add('passwd', cmd_passwd, 'user')
    add('otp-reset', cmd_otp_reset, 'user')
    add('key-rotate', cmd_key_rotate, 'user')
    add('profile', cmd_profile, 'user').add_argument(
        '--print', action='store_true', help='write the profile itself to stdout (nothing else), to save it with > file')
    add('admin-add', cmd_admin_add, 'user').add_argument(
        '--pubkey', required=True, help='file with the SSH public key of this person')
    add('admin-passwd', cmd_admin_passwd, 'user')
    add('admin-del', cmd_admin_del, 'user')
    add('bloqueos', cmd_bloqueos)
    add('desbloquear', cmd_desbloquear, 'objetivo')
    add('setip', cmd_setip, 'user', 'ip')
    add('fw', cmd_fw, 'action', 'user', 'port')
    add('areas', cmd_areas)
    add('shares-sync', cmd_shares_sync).add_argument('--plan', action='store_true', help='show what would change and stop')
    for p in (add('area-add', cmd_area_add, 'name'), add('area-set', cmd_area_set, 'name'),
              add('area-del', cmd_area_del, 'name')):
        p.add_argument('--plan', action='store_true', help='show what would change and stop')
        if p.prog.split()[-1] != 'area-del':
            p.add_argument('--grupo', action='append', default=[], help='another group (direccion or an area); repeatable')
            p.add_argument('--nivel', action='append', default=[], choices=('none', 'ro', 'rw'),
                           help='level of the --grupo in the same position: none, ro (read only), rw (read and write)')
    a = ap.parse_args()
    if a.cmd == 'fw' and a.action not in ('add', 'del'):
        die('fw: la acción debe ser add|del  (wv-vpn fw add <usuario> 22/tcp)')
    common.start(a.json, lock=not reads_only(a))   # lecturas sin candado: si no, las de la app (en paralelo) y las tareas se pisaban
    try:
        if a.json:
            common.run_json(a, json_data)
        a.fn(a)
    except (RuntimeError, ValueError, KeyError, OSError) as e:
        die(str(e))


if __name__ == '__main__':
    main()
