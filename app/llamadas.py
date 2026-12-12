"""Ejecuta las herramientas wv-*: sobre JSON, plazos de lectura y cambios que terminan aunque se cierre la terminal.
Aquí no se sabe qué se pide; eso está en datos.py."""
import json
import os
import signal
import subprocess
import time

import candado
import constantes as K

BIN_DIR = os.environ.get('WV_BIN_DIR', '/usr/local/sbin')
QRENCODE = os.environ.get('WV_QRENCODE', 'qrencode')

ENV = dict(os.environ)
if 'UTF-8' not in (ENV.get('LC_ALL') or ENV.get('LANG') or '').upper().replace('UTF8', 'UTF-8'):
    ENV['LC_ALL'] = 'C.UTF-8'


class Cerrado(BaseException):
    """Cierre pedido (HUP/TERM) mientras corría una herramienta: la lectura ya se cortó o el cambio ya terminó."""


class Cancelado(BaseException):
    """Ctrl+C durante una lectura. BaseException: pasa por los «except» de las pantallas y llega al menú principal."""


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
        for s in (signal.SIGHUP, signal.SIGTERM):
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


def leer_con_plazo(cmd, opciones, plazo):
    """Como subprocess.run, pero se puede cortar: al vencer el plazo, con Ctrl+C o al cerrarse la terminal (HUP/TERM) se mata
    el grupo entero (la herramienta y lo que ella haya lanzado). Las señales solo se anotan y se miran cada 0,1 s: así no
    pueden interrumpir a medias el arranque ni la limpieza."""
    entrada = opciones.pop('input')
    del opciones['capture_output']
    pedidas = []
    previas = {s: signal.signal(s, lambda n, _: pedidas.append(n)) for s in (signal.SIGINT, signal.SIGHUP, signal.SIGTERM)}
    try:
        limite = time.monotonic() + plazo
        with subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, start_new_session=True, **opciones) as p:
            try:
                while not pedidas:
                    try:
                        salida, error = p.communicate(entrada, timeout=0.1)
                        break
                    except subprocess.TimeoutExpired:
                        entrada = None      # ya se envió: communicate no admite repetirla
                        if time.monotonic() > limite:
                            raise subprocess.TimeoutExpired(cmd, plazo)
                if pedidas:
                    raise Cancelado if set(pedidas) == {signal.SIGINT} else Cerrado
            except BaseException:
                try:
                    os.killpg(p.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                raise
    finally:
        for s, h in previas.items():
            signal.signal(s, h)
    return subprocess.CompletedProcess(cmd, p.returncode, salida, error)


def duracion(segundos):
    return f'{segundos // 60} minutos' if segundos >= 120 and not segundos % 60 else f'{segundos} s'


def llamar(herramienta, *args, stdin='', lectura=False, json_=True, plazo=K.PLAZO_LECTURA):
    """Ejecuta `herramienta args --json`. Devuelve el sobre {"ok", "salida", "datos"?, "secretos"?}.
    Una orden rechazada (sobre con "error") levanta Fallo; `ok` falso con datos (p. ej. check) se devuelve.
    json_=False: órdenes que no tienen --json (wv-internet y wv-setip solo lo tienen en sus lecturas);
    el sobre se arma con su texto y el error es la línea `ERROR: ...`."""
    cmd = [os.path.join(BIN_DIR, herramienta), *args, *(['--json'] if json_ else [])]
    opciones = {'input': stdin, 'capture_output': True, 'text': True, 'errors': 'replace', 'env': ENV}
    try:
        if lectura:
            r = leer_con_plazo(cmd, opciones, plazo)
        else:
            with candado.ocupado():     # un cambio no se corta: `--forzar` de otra app espera
                r = ejecutar_hasta_el_final(cmd, opciones)
    except FileNotFoundError:
        raise Fallo(f'{herramienta} no está instalada en este servidor')
    except subprocess.TimeoutExpired:
        raise Fallo(f'{herramienta} no respondió en {duracion(plazo)}; se cortó la consulta')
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
