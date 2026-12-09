"""Ventanas emergentes reutilizables. Todos los botones son compactos (una línea)."""
from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.screen import ModalScreen
from textual.widgets import Button, Input, Label, LoadingIndicator, OptionList, Select, Static
from textual.widgets.option_list import Option


PELIGRO = {'remoto-quitar', 'deshabilitar', 'area-eliminar', 'admin-eliminar', 'cert-descartar', 'internet-apagar', 'restaurar-quitar'}


def boton(texto, accion, variante='default'):
    clases = 'peligro' if accion in PELIGRO or variante == 'error' else ('volver' if texto.startswith('‹') else '')
    return Button(texto, name=accion, variant='default' if clases == 'peligro' else variante, compact=True, classes=clases)


class Campo:
    """tipo: texto | opciones | marca | secreto"""
    def __init__(self, clave, etiqueta, valor='', tipo='texto', opciones=(), ayuda=''):
        self.clave, self.etiqueta, self.valor = clave, etiqueta, valor
        self.tipo, self.opciones, self.ayuda = tipo, list(opciones), ayuda


class Ventana(ModalScreen):
    VERTICAL_BREAKPOINTS = [(0, '-bajo'), (30, '-alto')]  # en terminales de 24 filas el formulario se compacta y los botones no se pierden
    BINDINGS = [Binding('escape', 'cerrar', 'Volver')]

    def action_cerrar(self):
        self.dismiss(None)

    def ajustar(self):
        # el texto largo se desplaza dentro de la ventana; así los botones de abajo nunca quedan fuera de la pantalla
        for cuerpo in self.query(VerticalScroll):
            cuerpo.styles.max_height = max(3, min(20, self.size.height - 9))

    def on_mount(self):
        self.ajustar()

    def on_resize(self):
        self.ajustar()


class Cargando(ModalScreen):
    """Bloquea toda la interfaz mientras la herramienta trabaja: se ve que la app no está congelada. No se cierra a mano."""

    def compose(self) -> ComposeResult:
        with Vertical(classes='cargando'):
            yield LoadingIndicator()
            yield Label('Trabajando… espere, por favor.', classes='centro')


class Formulario(Ventana):
    """Devuelve {clave: valor} o None. `validar(valores)` devuelve un mensaje de error o None."""

    def __init__(self, titulo, campos, nota='', validar=None, aceptar='Guardar'):
        super().__init__()
        self.titulo, self.campos, self.nota = titulo, campos, nota
        self.validar, self.aceptar = validar, aceptar

    def compose(self) -> ComposeResult:
        with Vertical(classes='caja'):
            yield Label(self.titulo, classes='titulo')
            with VerticalScroll(classes='cuerpo', can_focus=False):
                if self.nota:
                    yield Static(self.nota, classes='nota')
                for c in self.campos:
                    yield Label(c.etiqueta, classes='campo')
                    if c.tipo == 'marca':
                        yield Select([('No', False), ('Sí', True)], value=bool(c.valor), allow_blank=False,
                                     id=c.clave, compact=True)
                    else:
                        if c.tipo == 'opciones':
                            yield Select([(t, v) for v, t in c.opciones], value=c.valor or c.opciones[0][0],
                                         allow_blank=False, id=c.clave, compact=True)
                        else:
                            yield Input(str(c.valor), placeholder=c.ayuda, password=c.tipo == 'secreto',
                                        id=c.clave, compact=True)
                    if c.ayuda and c.tipo not in ('texto', 'secreto'):
                        yield Static(c.ayuda, classes='ayuda')
            yield Static('', id='error', classes='error')
            with Horizontal(classes='botones'):
                yield boton(self.aceptar, 'ok', 'primary')
                yield boton('Cancelar', 'no')

    def on_mount(self):
        self.query_one(f'#{self.campos[0].clave}').focus()

    def valores(self):
        out = {}
        for c in self.campos:
            v = self.query_one(f'#{c.clave}').value
            out[c.clave] = v.strip() if isinstance(v, str) else v
        return out

    def enviar(self):
        v = self.valores()
        error = self.validar(v) if self.validar else None
        if error:
            self.query_one('#error', Static).update(error)
        else:
            self.dismiss(v)

    def on_input_submitted(self, _):
        self.enviar()

    def on_button_pressed(self, e):
        e.stop()
        if e.button.name == 'ok':
            self.enviar()
        else:
            self.dismiss(None)


class Confirmar(Ventana):
    """Con `escribir`, hay que teclear ese texto. Devuelve True o None."""

    def __init__(self, titulo, texto, escribir=None, aceptar='Sí, aplicar', persona=None):
        super().__init__()
        self.persona = persona
        self.titulo, self.texto, self.escribir, self.aceptar = titulo, texto, escribir, aceptar

    def compose(self) -> ComposeResult:
        with Vertical(classes='caja'):
            yield Label(self.titulo, classes='titulo')
            with VerticalScroll(classes='cuerpo'):
                if self.persona:
                    yield Static(self.persona, classes='persona')
                yield Static(self.texto)
                if self.escribir:
                    yield Label(f'\nPara confirmar, escribe: {self.escribir}')
                    yield Input(id='texto', compact=True)
            yield Static('', id='error', classes='error')
            with Horizontal(classes='botones'):
                yield boton(self.aceptar, 'ok', 'error' if self.escribir else 'primary')
                yield boton('Cancelar', 'no')

    def on_mount(self):  # el foco queda siempre en la opción segura
        (self.query_one(Input) if self.escribir else self.query(Button).last()).focus()

    def enviar(self):
        if self.escribir and self.query_one(Input).value.strip() != self.escribir:
            self.query_one('#error', Static).update('No coincide. No se hizo ningún cambio.')
        else:
            self.dismiss(True)

    def on_input_submitted(self, _):
        self.enviar()

    def on_button_pressed(self, e):
        e.stop()
        if e.button.name == 'ok':
            self.enviar()
        else:
            self.dismiss(None)


class Texto(Ventana):
    BINDINGS = [Binding('enter', 'cerrar', 'Volver')]

    def __init__(self, titulo, texto):
        super().__init__()
        self.titulo, self.texto = titulo, texto

    def compose(self) -> ComposeResult:
        with Vertical(classes='caja ancha'):
            yield Label(self.titulo, classes='titulo')
            with VerticalScroll(classes='cuerpo'):
                yield Static(self.texto, markup=False)
            with Horizontal(classes='botones'):
                yield boton('Volver', 'no', 'primary')

    def on_button_pressed(self, e):
        e.stop()
        self.dismiss(None)


class Elegir(Ventana):
    def __init__(self, titulo, opciones, nota=''):
        super().__init__()
        self.titulo, self.opciones, self.nota = titulo, opciones, nota

    def compose(self) -> ComposeResult:
        with Vertical(classes='caja'):
            yield Label(self.titulo, classes='titulo')
            if self.nota:
                yield Static(self.nota, classes='nota')
            yield OptionList(*[Option(t, id=k) for k, t in self.opciones], classes='cuerpo')
            yield Static('Enter: elegir · Esc: volver', classes='ayuda')

    def on_option_list_option_selected(self, e):
        e.stop()
        self.dismiss(e.option.id)
