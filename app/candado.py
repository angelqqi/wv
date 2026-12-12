"""Una sola app abierta a la vez, y `--forzar` para cerrar la que quedó abierta sin romper lo que esté haciendo.
Dos candados de archivo (flock): el sistema los suelta solo cuando el proceso termina, aunque lo maten.
 - principal (K.CANDADO): quien lo tiene es «la app abierta». El archivo dice su PID, quién es y desde cuándo.
 - ocupado (K.CANDADO_OCUPADO): la app lo tiene mientras aplica un cambio o muestra claves que no se pueden volver a ver.
   `--forzar` no toca una app ocupada: espera a que lo suelte."""
import contextlib
import fcntl
import os
import signal
import sys
import time

import constantes as K

_principal = None       # descriptores abiertos mientras dure el proceso: cerrarlos soltaría el candado
_ocupado = None
_anidado = 0


def _abrir(ruta):
    try:
        return os.open(ruta, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
    except OSError as e:
        sys.exit(f'ERROR: no se pudo abrir {ruta}: {e.strerror}')


def _tomar(fd):
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return True
    except BlockingIOError:
        return False


def _esperar(fd, segundos):
    """Intenta tomar `fd` durante `segundos`. True si lo consiguió."""
    fin = time.monotonic() + segundos
    while not _tomar(fd):
        if time.monotonic() > fin:
            return False
        time.sleep(0.1)
    return True


def _quien(fd):
    """(pid, texto) de quien tiene el candado principal. El PID es None si el archivo aún no lo dice."""
    for _ in range(10):     # quien acaba de tomarlo todavía puede no haber escrito
        os.lseek(fd, 0, os.SEEK_SET)
        pid, _, texto = os.read(fd, 200).decode(errors='replace').strip().partition(' ')
        if pid.isdigit():
            return int(pid), texto
        time.sleep(0.1)
    return None, ''


def _es_la_app(pid, fd):
    """¿Ese proceso tiene abierto el archivo del candado? Así no se le envía una señal a otro proceso que reutilizó el PID."""
    if pid is None:
        return False
    nuestro = os.fstat(fd)
    try:
        abiertos = os.listdir(f'/proc/{pid}/fd')
    except OSError:
        return False
    for n in abiertos:
        try:
            if os.path.samestat(os.stat(f'/proc/{pid}/fd/{n}'), nuestro):
                return True
        except OSError:     # un descriptor que se cerró mientras se miraba
            pass
    return False


def _cerrar_la_otra(fd, pid, texto):
    """Pide cerrar la app que tiene el candado y espera a que lo suelte. Si está ocupada, antes espera a que termine."""
    if not _es_la_app(pid, fd):
        sys.exit('ERROR: no se pudo identificar la app abierta. Pídale a quien la tiene que la cierre.')
    print(f'La app está abierta por {texto}.')
    signal.signal(signal.SIGINT, signal.default_int_handler)     # un proceso lanzado en segundo plano hereda SIGINT ignorado: Ctrl+C no cancelaría la espera
    print('Se cerrará su sesión. Si está aplicando un cambio o mostrando claves de un solo uso, se espera a que termine.')
    try:
        if input('¿Cerrarla? [s/N] ').strip().lower() not in ('s', 'si', 'sí'):
            sys.exit('No se cerró nada.')
        ocupado, avisado = _abrir(K.CANDADO_OCUPADO), False
        while not _tomar(ocupado):
            if not avisado:
                print('Esperando a que termine lo que está haciendo (Ctrl+C cancela, sin cerrar nada)…')
                avisado = True
            time.sleep(0.2)
    except (KeyboardInterrupt, EOFError):
        sys.exit('\nNo se cerró nada.')
    # Desde aquí la otra app no puede empezar un cambio: se quedaría esperando este candado hasta recibir la señal.
    for senal, plazo in ((signal.SIGTERM, 10), (signal.SIGKILL, 5)):
        if _es_la_app(pid, fd):
            try:
                os.kill(pid, senal)
            except ProcessLookupError:
                pass
        if _esperar(fd, plazo):
            break
    else:
        sys.exit('ERROR: la app abierta no se cerró.')
    os.close(ocupado)


def tomar(forzar=False):
    """Deja una sola app abierta. Con `forzar`, cierra antes la que esté."""
    global _principal, _ocupado
    fd = _abrir(K.CANDADO)
    if not _tomar(fd):
        pid, texto = _quien(fd)
        if not forzar:
            sys.exit('ERROR: la app ya está abierta' + (f' por {texto}' if texto else '')
                     + '.\nSi hace falta cerrarla: sudo wv-app --forzar')
        _cerrar_la_otra(fd, pid, texto)
    usuario = os.environ.get('SUDO_USER') or os.environ.get('USER') or 'root'
    os.ftruncate(fd, 0)
    os.lseek(fd, 0, os.SEEK_SET)
    os.write(fd, f'{os.getpid()} {usuario} en {os.ttyname(0)} desde las {time.strftime("%H:%M")}'.encode())
    _principal, _ocupado = fd, _abrir(K.CANDADO_OCUPADO)


@contextlib.contextmanager
def ocupado():
    """Mientras dura, `--forzar` espera. Se puede anidar. Sin candado tomado (pruebas sueltas) no hace nada."""
    global _anidado
    if _ocupado is None:
        yield
        return
    if not _anidado:
        fcntl.flock(_ocupado, fcntl.LOCK_EX)       # si otra app lo tiene tomado para cerrarnos, aquí llega su señal
    _anidado += 1
    try:
        yield
    finally:
        _anidado -= 1
        if not _anidado:
            fcntl.flock(_ocupado, fcntl.LOCK_UN)
