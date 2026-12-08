#!/usr/bin/env python3
"""Datos de la instalacion (install.json): preguntar, validar y leer.

Uso: config.py ARCHIVO preguntar | validar | get CLAVE | red | subred | en-red IP
El archivo se puede editar a mano; 'validar' dice que esta mal.
"""
import ipaddress
import json
import os
import pwd
import re
import subprocess
import sys

ZONES = os.environ.get('WV_ZONES', '/usr/share/zoneinfo')


def out(*cmd):
    try:
        return subprocess.run(cmd, capture_output=True, text=True).stdout
    except OSError:
        return ''


def check_interface(v):
    if not re.fullmatch(r'[a-zA-Z0-9._-]{1,15}', v) or v == 'lo':
        return 'nombre de interfaz no valido'
    if not os.environ.get('WV_TEST') and not os.path.exists(f'/sys/class/net/{v}'):
        return f'la interfaz {v} no existe en este equipo'


def check_address(v):
    try:
        if '/' not in v:
            return 'falta la mascara, por ejemplo 192.168.1.15/24'
        i = ipaddress.IPv4Interface(v)
    except ValueError:
        return 'no es una direccion IPv4 valida'
    n = i.network
    if not 16 <= n.prefixlen <= 30:
        return 'la mascara debe estar entre /16 y /30'
    if i.ip in (n.network_address, n.broadcast_address):
        return 'es la direccion de red o de difusion, no la de un equipo'
    if not n.is_private:
        return 'se espera una direccion privada de la red local'
    if n.overlaps(ipaddress.IPv4Network('10.8.0.0/24')):
        return 'choca con la red de la VPN (10.8.0.0/24)'


def check_ip(v):
    try:
        ipaddress.IPv4Address(v)
    except ValueError:
        return 'no es una direccion IPv4 valida'


def check_dns(v):
    if not isinstance(v, list) or not 1 <= len(v) <= 3:
        return 'indique entre 1 y 3 servidores DNS'
    for x in v:
        if check_ip(str(x)):
            return f'DNS no valido: {x}'


def check_timezone(v):
    if '..' in v or v.startswith('/') or not os.path.isfile(os.path.join(ZONES, v)):
        return 'zona horaria desconocida (ejemplo: America/Santiago)'


def check_account(v):
    if not re.fullmatch(r'[a-z_][a-z0-9_-]{0,31}', v) or v == 'root':
        return 'nombre de cuenta no valido (no puede ser root)'
    if not os.environ.get('WV_TEST'):
        try:
            pwd.getpwnam(v)
        except KeyError:
            return f'la cuenta {v} no existe'


def check_admin_pc(v):
    if v:
        return check_ip(v)


def default_interface(c):
    m = re.search(r'^default .*\bdev (\S+)', out('ip', '-4', 'route'), re.M)
    return m.group(1) if m else ''


def default_address(c):
    m = re.search(r'\binet (\S+)', out('ip', '-4', 'addr', 'show', 'dev', c.get('interface', '')))
    return m.group(1) if m else ''


def default_gateway(c):
    m = re.search(r'^default via (\S+)', out('ip', '-4', 'route'), re.M)
    return m.group(1) if m else ''


FIELDS = [
    ('interface', 'Interfaz de red', default_interface, check_interface),
    ('address', 'Direccion IP fija del servidor, con mascara', default_address, check_address),
    ('gateway', 'Puerta de enlace (IP del router)', default_gateway, check_ip),
    ('dns', 'Servidores DNS, separados por coma', lambda c: '1.1.1.1,1.0.0.1', check_dns),
    ('timezone', 'Zona horaria', lambda c: 'America/Santiago', check_timezone),
    ('initial_account', 'Cuenta creada al instalar Ubuntu', lambda c: os.environ.get('SUDO_USER', ''), check_account),
    ('admin_pc', 'IP del PC de administracion, que nunca se bloquea (opcional, - para ninguna)',
     lambda c: '', check_admin_pc),
]


def problems(c):
    bad = []
    for key, _, _, check in FIELDS:
        if key not in c:
            bad.append(f'{key}: falta')
            continue
        v = c[key]
        if key != 'dns' and not isinstance(v, str):
            bad.append(f'{key}: debe ser un texto')
            continue
        why = check(v)
        if why:
            bad.append(f'{key}: {why}')
    if not bad:
        i = ipaddress.IPv4Interface(c['address'])
        g = ipaddress.IPv4Address(c['gateway'])
        if g not in i.network or g == i.ip:
            bad.append('gateway: debe ser otra direccion de la misma red que el servidor')
    return bad


def load(path):
    try:
        with open(path) as f:
            c = json.load(f)
    except FileNotFoundError:
        sys.exit(f'ERROR: no existe {path}')
    except ValueError as e:
        sys.exit(f'ERROR: {path} esta mal escrito: {e}')
    if not isinstance(c, dict):
        sys.exit(f'ERROR: {path} no tiene el formato esperado')
    return c


def save(path, c):
    bad = problems(c)
    if bad:
        sys.exit('ERROR: ' + '; '.join(bad) + '\nVuelva a ejecutar: install.sh --datos')
    os.makedirs(os.path.dirname(path), mode=0o750, exist_ok=True)
    with open(path + '.tmp', 'w') as f:
        json.dump(c, f, indent=2)
        f.write('\n')
    os.chmod(path + '.tmp', 0o640)
    os.replace(path + '.tmp', path)
    print(f'\nDatos guardados en {path}')


def parse(key, v):
    """Texto escrito -> valor del dato (dns es lista; '-' en admin_pc = ninguna)."""
    if key == 'admin_pc' and v == '-':
        return ''
    return [x.strip() for x in v.split(',') if x.strip()] if key == 'dns' else v


def shown(v):
    return ','.join(v) if isinstance(v, list) else v


def ask_text(path):
    old = load(path) if os.path.exists(path) else {}
    c = {}
    print('Responda cada dato. Enter acepta el valor entre corchetes.\n')
    for key, label, default, check in FIELDS:
        d = shown(old.get(key, default(c)))
        while True:
            try:
                v = input(f'{label} [{d}]: ').strip() or d
            except EOFError:
                sys.exit('\nERROR: se interrumpieron las preguntas')
            value = parse(key, v)
            why = check(value)
            if not why:
                break
            print(f'  {why}')
        c[key] = value
    save(path, c)


# ---- version con cuadros (whiptail): mismas preguntas y mismas validaciones que la de texto ----
TITLE = 'Watchtower Vault - instalacion'


def whiptail_box(kind, text, init=(), opts=()):
    """Un cuadro. Devuelve (codigo, respuesta). whiptail responde por stderr; teclado y pantalla siguen en la terminal."""
    height = text.count('\n') + 8 + (2 if kind == 'inputbox' else 0)
    cmd = ['whiptail', '--title', TITLE, *opts, '--' + kind, text, str(height), '76', *init]
    r = subprocess.run(cmd, stderr=subprocess.PIPE, text=True)
    return r.returncode, r.stderr.strip()


def usable_whiptail():
    return (not os.environ.get('WV_TEXTO') and sys.stdin.isatty() and sys.stdout.isatty()
            and subprocess.run(['which', 'whiptail'], capture_output=True).returncode == 0)


def ask_whiptail(path):
    old = load(path) if os.path.exists(path) else {}
    cur = {}
    for key, _, default, _ in FIELDS:
        cur[key] = old.get(key, default(cur))
    while True:
        for key, label, _, check in FIELDS:
            why = ''
            while True:
                rc, v = whiptail_box('inputbox', (why + '\n\n' if why else '') + label + '\n(Enter acepta; Cancelar sale sin guardar)',
                                     [shown(cur[key])])
                if rc:
                    sys.exit('\nInstalacion cancelada: no se guardo nada.')
                value = parse(key, v.strip())
                why = check(value)
                if not why:
                    break
                why = 'DATO NO VALIDO: ' + why
            cur[key] = value
        bad = problems(cur)
        if bad:
            whiptail_box('msgbox', 'Hay que corregir:\n' + '\n'.join(bad), opts=['--ok-button', 'Corregir'])
            continue
        summary = '\n'.join(f'{label}: {shown(cur[key]) or "(ninguna)"}' for key, label, _, _ in FIELDS)
        rc, _ = whiptail_box('yesno', 'Revise los datos:\n\n' + summary, opts=['--yes-button', 'Guardar', '--no-button', 'Corregir'])
        if rc == 0:
            return save(path, cur)


def ask(path):
    return ask_whiptail(path) if usable_whiptail() else ask_text(path)


def main():
    if len(sys.argv) < 3:
        sys.exit(__doc__)
    path, action = sys.argv[1], sys.argv[2]
    if action == 'preguntar':
        return ask(path)
    c = load(path)
    bad = problems(c)
    if bad:
        sys.exit(f'ERROR en {path}:\n  ' + '\n  '.join(bad))
    if action == 'get':
        v = c[sys.argv[3]]
        print(' '.join(v) if isinstance(v, list) else v)
    elif action == 'subred':
        print(ipaddress.IPv4Interface(c['address']).network)
    elif action == 'en-red':
        try:
            ip = ipaddress.IPv4Address(sys.argv[3])
        except ValueError:
            sys.exit(1)
        sys.exit(0 if ip in ipaddress.IPv4Interface(c['address']).network else 1)
    elif action == 'red':
        dns = ', '.join(c['dns'])
        print('# Escrito por el instalador de Watchtower Vault. Para cambiar la red mas tarde use: wv-setip\n'
              'network:\n  version: 2\n  ethernets:\n'
              f'    {c["interface"]}:\n      dhcp4: false\n'
              f'      addresses: [{c["address"]}]\n'
              f'      routes: [{{to: default, via: {c["gateway"]}}}]\n'
              f'      nameservers: {{addresses: [{dns}]}}')
    elif action != 'validar':
        sys.exit(__doc__)


if __name__ == '__main__':
    main()
