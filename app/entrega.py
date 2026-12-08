"""Entrega de claves y QR dentro de la app, a pantalla completa (cabe en 80x24)."""
from rich.text import Text
from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical
from textual.screen import ModalScreen
from textual.widgets import Static

from ventanas import boton


def qr_texto(filas, margen=4):
    """Dos filas de módulos por línea. Negro sobre blanco fijo, sin depender del tema."""
    ancho = len(filas[0]) + 2 * margen
    vacia = [False] * ancho
    m = [vacia] * margen + [[False] * margen + f + [False] * margen for f in filas] + [vacia] * margen
    if len(m) % 2:
        m.append(vacia)
    lineas = [''.join(' ▄▀█'[2 * a + b] for a, b in zip(m[i], m[i + 1])) for i in range(0, len(m), 2)]
    return Text('\n'.join(lineas), style='#000000 on #ffffff', no_wrap=True)


class Entrega(ModalScreen):
    """Se muestra una sola vez. `datos`: líneas de texto (claves); `qr`: filas de módulos o None."""
    BINDINGS = [Binding('escape', 'nada', show=False)]  # no se cierra sin querer

    def __init__(self, persona, datos, qr=None):
        super().__init__()
        self.persona, self.datos, self.qr = persona, datos, qr

    def compose(self) -> ComposeResult:
        yield Static(f' Entregar a {self.persona} · se muestra una sola vez', id='entrega-titulo')
        with Horizontal(id='entrega-cuerpo'):
            if self.qr:
                yield Static(qr_texto(self.qr), id='qr')
            with Vertical(id='entrega-datos'):
                for linea in self.datos:
                    yield Static(linea, markup=False, classes='dato')
                if self.qr:
                    yield Static('\n1. Abrir la app de códigos\n2. Escanear el cuadro' +
                                 ('\n3. Anotar la clave' if self.datos else ''), classes='nota')
                yield Static('')
                yield Horizontal(boton('Ya lo entregué', 'listo', 'primary'), classes='fila')
                yield Static('')
                yield Horizontal(boton('Mostrar en consola', 'consola'), classes='fila')

    def action_nada(self):
        pass

    def on_button_pressed(self, e):
        e.stop()
        self.dismiss(e.button.name)
