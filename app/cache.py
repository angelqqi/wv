"""Caché de lecturas: un dato se lee cuando una pantalla lo pide por primera vez y se guarda hasta que pase
una de estas cosas: un cambio hecho desde la app, F5 o Ctrl+R, o (solo lo de Inicio) que venza su vigencia.
Una lectura que falla no se guarda. Las lecturas siguen siendo una a la vez."""
import functools
import time

_datos = {}    # (lectura, argumentos) -> (valor, (instante, «HH:MM»))
_usados = []   # cuándo se leyó cada dato usado desde la última pantalla


def cacheada(fn):
    @functools.wraps(fn)
    def leer(*args):
        clave = (fn.__name__, args)
        if clave not in _datos:
            _datos[clave] = (fn(*args), (time.monotonic(), time.strftime('%H:%M')))
        valor, cuando = _datos[clave]
        _usados.append(cuando)
        return valor

    def fresco(*args):      # para decidir algo delicado: nunca sobre un dato guardado
        _datos.pop((fn.__name__, args), None)
        return leer(*args)
    leer.fresco = fresco
    return leer


def limpiar():
    _datos.clear()


def caducar(vigencia, *lecturas):
    """Olvida de esas lecturas lo que tenga más de `vigencia` segundos."""
    nombres, limite = {f.__name__ for f in lecturas}, time.monotonic() - vigencia
    for clave in [c for c, (_, (t, _hora)) in _datos.items() if c[0] in nombres and t < limite]:
        del _datos[clave]


def leido_a_las():
    """Hora del dato más antiguo usado desde la última llamada ('' si no se usó ninguno)."""
    hora = min(_usados)[1] if _usados else ''
    _usados.clear()
    return hora
