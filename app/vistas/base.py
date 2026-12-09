"""Piezas comunes de las pantallas: Vista (maneja sus propios botones), Maestro (lista + detalle) y Aviso."""
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.widget import Widget
from textual.widgets import Button, DataTable, Input, OptionList, Static

import constantes as K
from ventanas import boton


def fila(rotulo, *botones):
    rot = [Static(rotulo, classes='rotulo')] if rotulo.strip() else []
    return Horizontal(*rot, *[boton(*b) for b in botones], classes='fila')


def volver(texto):
    """Fila con «‹ …». Solo se ve cuando el detalle ocupa toda la pantalla (terminal estrecha); al lado de la lista, sobra."""
    return Horizontal(boton(texto, 'atras'), classes='fila fila-volver')


def bloque(ident, *hijos, titulo=None):
    """Grupo de widgets que se muestra u oculta junto; con `titulo` lleva un encabezado con línea."""
    cab = [Static(titulo, classes='seccion-titulo')] if titulo else []
    return Vertical(*cab, *hijos, id=ident, classes='grupo' + (' seccion' if titulo else ''))


def enfocar_primero(raiz, preferir='boton'):
    """Pone el foco en lo más útil de la pantalla: nunca en «‹ volver» ni en un campo de texto (capturaría 1-5, n y q)."""
    cadena = [w for w in raiz.screen.focus_chain
              if raiz in w.ancestors and not isinstance(w, Input) and not w.has_class('volver')]
    primario = next((w for w in cadena if isinstance(w, Button) and w.has_class('-primary')), None)
    lista = next((w for w in cadena if isinstance(w, (DataTable, OptionList))), None)
    botones = next((w for w in cadena if isinstance(w, Button)), None)
    orden = (lista, primario, botones) if preferir == 'lista' else (primario, lista, botones)
    destino = next((w for w in orden if w is not None), None)
    if destino is not None:
        destino.focus()
    else:
        raiz.screen.set_focus(None)


class Aviso(Horizontal):
    """Una línea de «Pendiente» con su porqué y su propio botón. nivel: aviso | peligro | bien."""

    def __init__(self, nivel, texto, *botones):
        super().__init__(classes=f'aviso {nivel}')
        self.texto, self.botones = texto, botones

    def compose(self):
        yield Static(self.texto, classes='aviso-texto')
        for b in self.botones:
            yield boton(*b)


class Vista(Widget):
    """Una pantalla (o un panel). Sus botones los atiende ella misma: `hacer(accion)` se ejecuta en un worker."""
    ACCIONES = ()      # nombres exactos de acción que maneja
    PREFIJOS = ()      # o prefijos de nombre

    def maneja(self, accion):
        return accion in self.ACCIONES or (bool(self.PREFIJOS) and accion.startswith(self.PREFIJOS))

    def pintar(self):
        pass

    def atras(self):
        """Vuelve un paso (del detalle a la lista). Devuelve True si hizo algo."""
        return False

    def puede_atras(self):
        """¿Esc haría algo ahora? (el pie solo muestra «Atrás» cuando sí)"""
        return False

    def enfocar(self):
        enfocar_primero(self)

    async def hacer(self, accion):
        pass

    def on_button_pressed(self, e):
        n = e.button.name or ''
        e.stop()
        if n == 'atras':
            self.atras()
        elif n.startswith('ir:'):
            self.app.ir_a(n[3:])
        elif n.startswith('ficha:'):
            self.app.abrir_ficha(n[6:])
        else:
            self.app.lanzar(self.hacer(n))


class Maestro(Vista):
    """Lista y detalle. En terminal ancha (>= 100 columnas) se ven a la vez; en una estrecha el detalle ocupa la pantalla y Esc vuelve."""

    def lista(self):
        yield from ()

    def detalle(self):
        yield from ()

    def compose(self):
        with Horizontal(classes='md'):
            with Vertical(classes='md-lista'):
                yield from self.lista()
            with VerticalScroll(classes='md-detalle'):
                yield from self.detalle()

    @property
    def ancho(self):
        return self.app.size.width >= K.ANCHO

    @property
    def en_detalle(self):
        return self.has_class('-detalle')

    def ver_detalle(self):
        self.add_class('-detalle')

    def ver_lista(self):
        self.remove_class('-detalle')

    def enfocar_lista(self):
        pass

    def enfocar_detalle(self):
        enfocar_primero(self.query_one('.md-detalle'))

    def foco_en_detalle(self):
        f = self.app.focused
        return f is not None and self.query_one('.md-detalle') in f.ancestors_with_self

    def puede_atras(self):
        return self.foco_en_detalle() if self.ancho else self.en_detalle

    def atras(self):
        if not self.puede_atras():
            return False
        self.ver_lista()
        if self.ancho:
            self.enfocar_lista()
        else:
            self.call_after_refresh(self.enfocar_lista)
        return True

    def enfocar(self):
        if self.en_detalle:
            self.enfocar_detalle()
        else:
            self.enfocar_lista()
