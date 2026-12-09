"""Entrega de claves y QR dentro de la app, a pantalla completa (cabe en 80x24)."""
from rich.text import Text
from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical
from textual.screen import ModalScreen
from textual.widgets import Input, Static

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
    """Se muestra una sola vez. `datos`: líneas de texto (claves); `qr`: filas de módulos o None;
    `perfil`: texto del .ovpn (varias líneas: no cabe en una caja, se copia entero con un botón)."""
    BINDINGS = [Binding('escape', 'nada', show=False)]  # no se cierra sin querer

    def __init__(self, persona, datos, qr=None, perfil=''):
        super().__init__()
        self.persona, self.datos, self.qr, self.perfil = persona, datos, qr, perfil

    def compose(self) -> ComposeResult:
        yield Static(f' Entregar a {self.persona} · se muestra una sola vez' if self.datos or self.qr else f' Perfil VPN de {self.persona}', id='entrega-titulo')
        with Horizontal(id='entrega-cuerpo'):
            if self.qr:
                yield Static(qr_texto(self.qr), id='qr')
            with Vertical(id='entrega-datos'):
                for i, linea in enumerate(self.datos):
                    etiqueta, sep, valor = linea.partition(': ')
                    if not sep:
                        yield Static(linea, markup=False, classes='dato')
                        continue
                    # Cada clave va en una caja de texto: se enfoca con todo seleccionado, Ctrl+C la copia, y «Copiar» la envía al
                    # portapapeles de la terminal (OSC 52). Sin trucos: no hace falta seleccionar con el ratón.
                    yield Horizontal(Static(etiqueta + ':', markup=False, classes='dato etiqueta'), boton('Copiar', f'copiar-{i}'), classes='fila-clave')
                    yield Input(valor, id=f'clave-{i}', compact=True, select_on_focus=True, classes='clave')
                if self.perfil:
                    yield Static(f'Perfil VPN (.ovpn): {len(self.perfil.splitlines())} líneas', markup=False, classes='dato')
                    yield Horizontal(boton('Copiar perfil', 'copiar-perfil'), classes='fila')
                    yield Static('Pegarlo en un archivo con extensión .ovpn en el equipo de la persona.', classes='nota')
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
        if e.button.name == 'copiar-perfil':
            self.app.copy_to_clipboard(self.perfil)
            self.app.notify('Perfil copiado. Si no lo puede pegar, use «Mostrar en consola» y seleccione el texto.')
            return
        if e.button.name.startswith('copiar-'):
            entrada = self.query_one('#clave-' + e.button.name[7:], Input)
            entrada.focus()
            self.app.copy_to_clipboard(entrada.value)
            self.app.notify('Copiada. Si no la puede pegar, use Ctrl+C en la caja o «Mostrar en consola».')
            return
        self.dismiss(e.button.name)

    def on_input_changed(self, e):
        e.stop()
        orig = getattr(self, 'original', {}).get(e.input.id)
        if orig is not None and e.value != orig:
            e.input.value = orig  # la caja es solo para copiar: no se edita

    def on_mount(self):
        self.original = {f'clave-{i}': l.partition(': ')[2] for i, l in enumerate(self.datos) if ': ' in l}
        if self.original:
            self.query_one('#' + next(iter(self.original)), Input).focus()
