#!/usr/bin/env python3
"""wv-cert-policy: read and validate the VPN server certificate settings (/etc/wv-vpn/cert.json).

Prints "validity_days warn_days". Single validator for install stage 07, wv-vpn and the future app.
No file = project defaults. Install: /usr/local/sbin/wv-cert-policy (root:root 750).
validity_days only applies to the NEXT certificate that is created; the current one keeps its own date.
"""
import json
import os
import sys

PATH = os.environ.get('WV_CERT_JSON', '/etc/wv-vpn/cert.json')
# key: (default, lowest, highest). 825 = longest validity that common clients (Apple) still accept
FIELDS = {'validity_days': (825, 365, 825), 'warn_days': (90, 30, 180)}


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
    if data['warn_days'] >= data['validity_days']:
        sys.exit(f'ERROR: {path}: warn_days debe ser menor que validity_days')
    return data


if __name__ == '__main__':
    c = load(PATH)
    print(*(c[k] for k in FIELDS))
