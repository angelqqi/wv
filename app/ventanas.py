"""Ventanas emergentes reutilizables. Botones compactos (una línea).
Cambios respecto a la versión anterior: `Switch` para Sí/No, `MaskedInput` para horas y fechas, números con `Input(type='integer')`,
validación por campo (se ve junto al campo), etiqueta junto al campo (cabe un formulario de 5 campos en 24 filas)."""
from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.screen import ModalScreen
from textual.widgets import Button, Input, Label, LoadingIndicator, MaskedInput, OptionList, Select, Static, Switch
from textual.widgets.option_list import Option

PELIGRO = {'remoto-quitar', 'deshabilitar', 'eliminar', 'area-eliminar', 'admin-eliminar', 'cert-descartar', 'internet-apagar',
           'restaurar-quitar'}


def boton(texto, accion, variante='default'):
    clases = 'peligro' if accion in PELIGRO or variante == 'error' else ('volver' if texto.startswith('‹') else '')
    return Button(texto, name=accion, variant='default' if clases == 'peligro' else variante, compact=True, classes=clases)


class Campo:
    """tipo: texto | opciones | marca | secreto | hora | fecha | numero.  `validar(valor)` devuelve un mensaje o None."""
    def __init__(self, clave, etiqueta, valor='', tipo='texto', opciones=(), ayuda='', validar=None, solo_si=None):
        self.solo_si = solo_si   # (clave, valor): el campo queda bloqueado mientras ese otro campo no tenga ese valor
        self.clave, self.etiqueta, self.valor = clave, etiqueta, valor
        self.tipo, self.opciones, self.ayuda, self.validar = tipo, list(opciones), ayuda, validar


class Ventana(ModalScreen):
    VERTICAL_BREAKPOINTS = [(0, '-bajo'), (30, '-alto')]  # en terminales de 24 filas la ventana se compacta y los botones no se pierden
    BINDINGS = [Binding('escape', 'cerrar', 'Volver')]

    def action_cerrar(self):
        self.dismiss(None)

    def ajustar(self):
        # el texto largo se desplaza dentro de la ventana; así los botones de abajo nunca quedan fuera de la pantalla
        for cuerpo in self.query(VerticalScroll):
            cuerpo.styles.max_height = max(3, min(20, self.size.height - 8))

    def on_mount(self):
        self.ajustar()

    def on_resize(self):
        self.ajustar()


class Cargando(ModalScreen):
    """Bloquea la interfaz mientras la herramienta HACE un cambio (no mientras solo lee): se ve que la app no está congelada."""

    def __init__(self, mensaje='Aplicando el cambio… espere, por favor.'):
        super().__init__()
        self.mensaje = mensaje

    def compose(self) -> ComposeResult:
        with Vertical(classes='cargando'):
            yield LoadingIndicator()
            yield Label(self.mensaje, classes='centro')


class Formulario(Ventana):
    """Devuelve {clave: valor} o None. `validar(valores)` (global) devuelve un mensaje de error o None."""

    def __init__(self, titulo, campos, nota='', validar=None, aceptar='Guardar'):
        super().__init__()
        self.titulo, self.campos, self.nota = titulo, campos, nota
        self.validar, self.aceptar = validar, aceptar

    def control(self, c):
        if c.tipo == 'marca':    # interruptor + su estado escrito (no solo por la posición ni el color)
            return Horizontal(Switch(bool(c.valor), id=c.clave), Label('Sí' if c.valor else 'No', id='estado-' + c.clave, classes='estado-marca'),
                              classes='marca')
        if c.tipo == 'opciones':
            return Select([(t, v) for v, t in c.opciones], value=c.valor or c.opciones[0][0], allow_blank=False, id=c.clave, compact=True)
        if c.tipo == 'hora':
            return MaskedInput('00:00', str(c.valor), id=c.clave, compact=True)
        if c.tipo == 'fecha':
            return MaskedInput('0000-00-00', str(c.valor), placeholder='AAAA-MM-DD', id=c.clave, compact=True)
        if c.tipo == 'numero':
            return Input(str(c.valor), type='integer', id=c.clave, compact=True)
        return Input(str(c.valor), placeholder=c.ayuda, password=c.tipo == 'secreto', id=c.clave, compact=True)

    def compose(self) -> ComposeResult:
        with Vertical(classes='caja'):
            yield Label(self.titulo, classes='titulo')
            with VerticalScroll(classes='cuerpo', can_focus=False):
                if self.nota:
                    yield Static(self.nota, classes='nota')
                for c in self.campos:
                    with Horizontal(classes='campo-fila' + (' apilado' if len(c.etiqueta) > 26 else ''), id='g-' + c.clave):
                        yield Label(c.etiqueta, classes='campo')
                        yield self.control(c)
                    if c.ayuda and c.tipo not in ('texto', 'secreto'):
                        yield Static(c.ayuda, classes='ayuda')
                    yield Static('', id='e-' + c.clave, classes='error-campo')
            yield Static('', id='error', classes='error')
            with Horizontal(classes='botones'):
                yield boton(self.aceptar, 'ok', 'primary')
                yield boton('Cancelar', 'no')

    def on_mount(self):
        super().on_mount()
        for c in self.campos:
            self.query_one('#e-' + c.clave, Static).display = False   # el aviso del campo solo ocupa lugar si hay algo que decir
        self.query_one(f'#{self.campos[0].clave}').focus()
        self.bloquear()

    def bloquear(self):
        actual = self.valores()
        for c in self.campos:
            if c.solo_si:
                libre = actual.get(c.solo_si[0]) == c.solo_si[1]
                self.query_one('#' + c.clave).disabled = not libre
                self.query_one('#g-' + c.clave).set_class(not libre, 'bloqueado')

    def on_select_changed(self, e):
        e.stop()
        self.bloquear()

    def on_descendant_focus(self, e):
        # el campo y su etiqueta se muestran juntos (si no, al saltar de campo la etiqueta quedaba fuera de la ventana)
        grupo = e.widget.parent
        if grupo is not None and grupo.id and grupo.id.startswith('g-'):
            grupo.scroll_visible(animate=False)

    def valores(self):
        out = {}
        for c in self.campos:
            v = self.query_one(f'#{c.clave}').value
            out[c.clave] = v.strip() if isinstance(v, str) else v
        return out

    def error_campo(self, c, valor):
        if c.validar is None or valor in ('', None):
            return None
        return c.validar(valor)

    def mostrar_error_campo(self, c, mensaje):
        w = self.query_one('#e-' + c.clave, Static)
        w.update(mensaje or '')
        w.display = bool(mensaje)

    def on_input_changed(self, e):
        c = next((x for x in self.campos if x.clave == e.input.id), None)
        if c is not None and c.validar is not None:   # aviso junto al campo mientras se escribe
            self.mostrar_error_campo(c, self.error_campo(c, e.value.strip()))

    def enviar(self):
        v = self.valores()
        for c in self.campos:
            msg = c.validar(v[c.clave]) if c.validar is not None and v[c.clave] not in ('', None) else None
            self.mostrar_error_campo(c, msg)
            if msg:
                self.query_one('#error', Static).update(msg)
                self.query_one('#' + c.clave).focus()
                return
        error = self.validar(v) if self.validar else None
        if error:
            self.query_one('#error', Static).update(error)
        else:
            self.dismiss(v)

    def on_switch_changed(self, e):
        e.stop()
        self.query_one('#estado-' + e.switch.id, Label).update('Sí' if e.value else 'No')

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
        with Vertical(classes='caja' + (' peligro' if self.escribir else '')):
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
        super().on_mount()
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
