"""Hacer una pregunta: Esc o Ctrl+C vuelven un paso, F5 o Ctrl+R piden datos nuevos y el abandono cierra la app."""
import asyncio
import time

from prompt_toolkit.application import run_in_terminal
from prompt_toolkit.key_binding import KeyBindings, merge_key_bindings

import constantes as K

AVISO_CIERRE = min(60, max(1, K.INACTIVIDAD // 4))
RECARGAR = object()     # respuesta de un menú cuando se pide actualizar


class Atras(Exception):
    """Esc o Ctrl+C en una pregunta."""


class Inactivo(Exception):
    """Pasó el plazo sin tocar nada."""


def preguntar(q, recarga=False):
    app = q.application
    teclas = KeyBindings()
    teclas.add('escape', eager=True)(lambda e: e.app.exit(exception=Atras()))
    if recarga:     # Ctrl+R es el respaldo: hay terminales que se quedan con F5
        for tecla in ('f5', 'c-r'):
            teclas.add(tecla)(lambda e: e.app.exit(result=RECARGAR))
    app.key_bindings = merge_key_bindings([app.key_bindings, teclas])
    ultimo, avisado = [time.monotonic()], [False]

    def tocado(_):
        ultimo[0], avisado[0] = time.monotonic(), False
    app.key_processor.before_key_press += tocado

    async def vigilar():
        while True:
            await asyncio.sleep(1)
            ocioso = time.monotonic() - ultimo[0]
            if ocioso > K.INACTIVIDAD:
                app.exit(exception=Inactivo())
                return
            if ocioso > K.INACTIVIDAD - AVISO_CIERRE and not avisado[0]:
                avisado[0] = True
                await run_in_terminal(lambda: print(f'La app se cerrará en {AVISO_CIERRE} segundos. Pulse una tecla para seguir.'))
    app.pre_run_callables.append(lambda: app.create_background_task(vigilar()))
    try:
        return q.unsafe_ask()
    except KeyboardInterrupt:
        raise Atras
