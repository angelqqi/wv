#!/usr/bin/env python3
"""wv-mail: send-only mail through an external SMTP relay (TLS). Nothing listens on the server.
Install on VM: /usr/local/sbin/wv-mail (root:root 750).
Usage: wv-mail send --subject TEXT [--config PATH]   (body on stdin)
       wv-mail check-config [--config PATH]
Exit: 0 sent / valid, 1 send failed, 2 invalid configuration, 3 mail disabled.
The password lives alone in mail.secret (root 600) and is never an argument.
"""
import argparse, json, os, re, smtplib, socket, ssl, sys
from email.message import EmailMessage
from email.utils import formatdate, make_msgid

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))
import wv_common as common  # noqa: E402
from wv_common import die  # noqa: E402

CONFIG = '/etc/wv-vpn/mail.json'
SECRET = '/etc/wv-vpn/mail.secret'
TIMEOUT = 30
EMAIL_RE = re.compile(r'^[A-Za-z0-9._%+-]{1,64}@[A-Za-z0-9-]+(\.[A-Za-z0-9-]+)+$')
PRESETS = {'google': {'host': 'smtp.gmail.com', 'port': 587, 'security': 'starttls'}}
DEFAULTS = {'enabled': False, 'preset': 'google', 'host': '', 'port': 587, 'security': 'starttls',
            'user': '', 'recipients': []}


def validate(data):
    """Complete configuration (preset applied) or ValueError with a message for the admin."""
    if not isinstance(data, dict):
        raise ValueError('mail.json: debe ser un objeto { ... }')
    unknown = sorted(set(data) - set(DEFAULTS))
    if unknown:
        raise ValueError('mail.json: claves desconocidas: ' + ', '.join(unknown))
    c = {**DEFAULTS, **data}
    if not isinstance(c['enabled'], bool):
        raise ValueError('mail.json: "enabled" debe ser true o false')
    if c['preset'] not in ('google', 'other'):
        raise ValueError('mail.json: "preset" debe ser "google" u "other"')
    c.update(PRESETS.get(c['preset'], {}))
    if not isinstance(c['recipients'], list) or \
            not all(isinstance(x, str) and EMAIL_RE.match(x) for x in c['recipients']):
        raise ValueError('mail.json: "recipients" debe ser una lista de direcciones válidas')
    if type(c['port']) is not int or not 0 < c['port'] < 65536:
        raise ValueError('mail.json: "port" debe ser un número de puerto')
    if c['security'] not in ('starttls', 'ssl'):
        raise ValueError('mail.json: "security" debe ser "starttls" o "ssl" (nunca sin cifrar)')
    if not isinstance(c['host'], str) or not isinstance(c['user'], str):
        raise ValueError('mail.json: "host" y "user" deben ser texto')
    if c['enabled']:
        if not re.fullmatch(r'[A-Za-z0-9.-]+', c['host']):
            raise ValueError('mail.json: falta un "host" válido')
        if not EMAIL_RE.match(c['user']):
            raise ValueError('mail.json: "user" debe ser la dirección de la cuenta que envía')
        if not c['recipients']:
            raise ValueError('mail.json: falta al menos un destinatario')
    return c


def load(path):
    try:
        with open(path, encoding='utf-8') as f:
            return validate(json.load(f))
    except OSError as e:
        raise ValueError(f'{path}: no se puede leer ({e.strerror})')
    except json.JSONDecodeError as e:
        raise ValueError(f'{path}: JSON mal escrito en la línea {e.lineno}: {e.msg}')


def password():
    with open(SECRET, encoding='utf-8') as f:
        return f.read().rstrip('\n')


def send(c, pw, subject, body):
    msg = EmailMessage()
    msg['From'] = c['user']
    msg['To'] = ', '.join(c['recipients'])
    msg['Subject'] = ' '.join(subject.split())
    msg['Date'] = formatdate(localtime=True)
    msg['Message-ID'] = make_msgid(domain=socket.gethostname() or 'localhost')
    msg.set_content(body)
    tls = ssl.create_default_context()      # verifies certificate and host name
    if c['security'] == 'ssl':
        server = smtplib.SMTP_SSL(c['host'], c['port'], timeout=TIMEOUT, context=tls)
    else:
        server = smtplib.SMTP(c['host'], c['port'], timeout=TIMEOUT)
    with server:
        if c['security'] == 'starttls':
            server.starttls(context=tls)    # raises if not offered: no clear-text fallback
        server.login(c['user'], pw)
        refused = server.send_message(msg)
    if refused:
        print('aviso: destinatarios rechazados: ' + ', '.join(refused), file=sys.stderr)


def main():
    ap = argparse.ArgumentParser(prog='wv-mail', description='Envío de correo (solo salida)')
    ap.add_argument('cmd', choices=('send', 'check-config'))
    ap.add_argument('--subject', default='Watchtower Vault')
    ap.add_argument('--config', default=CONFIG)
    ap.add_argument('--json', action='store_true', help='check-config: un solo objeto JSON (para la app)')
    a = ap.parse_args()
    common.JSON = a.json
    try:
        c = load(a.config)
    except ValueError as e:
        die(str(e), 2)
    if a.cmd == 'check-config':
        def check(a):
            print('mail: configuración válida' + ('' if c['enabled'] else ' (correo desactivado)'))
        a.fn = check
        if a.json:
            common.run_json(a, lambda a, text: {'valida': True, 'activo': c['enabled']})
        check(a)
        return
    if not c['enabled']:
        die('correo desactivado', 3)
    try:
        send(c, password(), a.subject, sys.stdin.read())
    except (OSError, smtplib.SMTPException, UnicodeError) as e:
        die(f'no se pudo enviar: {type(e).__name__}: {e}')


if __name__ == '__main__':
    main()
