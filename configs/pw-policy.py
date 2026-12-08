#!/usr/bin/env python3
"""wv-pw-policy: read and validate the password expiry settings (/etc/wv-vpn/passwords.json).

Prints "max min warn inactive". Single validator for wv-pw-aging, wv-vpn and the future app.
No file = project defaults. Install: /usr/local/sbin/wv-pw-policy (root:root 750).
"""
import json
import os
import sys

PATH = os.environ.get('WV_PW_JSON', '/etc/wv-vpn/passwords.json')
# key: (default, lowest, highest); limits keep CIS 5.4.1 and avoid locking people out by mistake
FIELDS = {'max_days': (365, 30, 365), 'min_days': (1, 1, 7),
          'warn_days': (30, 7, 60), 'inactive_days': (45, 7, 45)}


def load(path):
    try:
        with open(path, encoding='utf-8') as f:
            data = json.load(f)
    except FileNotFoundError:
        return {k: v[0] for k, v in FIELDS.items()}
    except (OSError, ValueError) as e:
        sys.exit(f'ERROR: {path} no se puede leer o esta mal escrito: {e}')
    if not isinstance(data, dict) or set(data) != set(FIELDS):
        sys.exit(f'ERROR: {path} debe tener exactamente estos datos: {", ".join(FIELDS)}')
    for key, (_, low, high) in FIELDS.items():
        v = data[key]
        if type(v) is not int or not low <= v <= high:
            sys.exit(f'ERROR: {path}: {key} debe ser un numero entre {low} y {high}')
    if data['warn_days'] >= data['max_days']:
        sys.exit(f'ERROR: {path}: warn_days debe ser menor que max_days')
    return data


if __name__ == '__main__':
    c = load(PATH)
    print(*(c[k] for k in FIELDS))
