"""Piezas comunes de la app: pantalla, preguntas, confirmaciones y lectura/cambio de datos.
Cada pantalla se dibuja entera (se limpia antes). Esc o Ctrl+C en una pregunta vuelve un paso sin cambiar nada."""
import asyncio
import time

import questionary
from prompt_toolkit.application import run_in_terminal
from prompt_toolkit.key_binding import KeyBindings, merge_key_bindings
from rich.console import Console
from rich.markup import escape
from rich.panel import Panel
from rich.text import Text

import constantes as K
import datos as d
import tema

con = Console(highlight=False)
AVISO_CIERRE = min(60, max(1, K.INACTIVIDAD // 4))
_mensajes = []      # resultado de la última acción: se muestra arriba de la pantalla siguiente (la limpieza no lo borra)


class Atras(Exception):
    """Esc o Ctrl+C en una pregunta."""


class Inactivo(Exception):
    """Pasó el plazo sin tocar nada."""


# ------------------------------------------------------------------ pantalla
def pantalla(titulo=''):
    con.clear()
    con.print(f'[{tema.BARRA}] Watchtower Vault [/]' + (f'  [{tema.TITULO}]{escape(titulo)}[/]' if titulo else ''))
    con.rule(style=tema.MARCO)
    for texto, estilo in _mensajes:
        marca = '[!] ' if 'red' in estilo or 'yellow' in estilo else '[OK] '
        con.print(marca + texto, style=estilo, markup=False)
    _mensajes.clear()


def avisar(texto, estilo='bold green'):
    _mensajes.append((texto, estilo))


# ------------------------------------------------------------------ preguntas
def preguntar(q):
    """Hace la pregunta añadiendo Esc = volver y el cierre por inactividad."""
    app = q.application
    teclas = KeyBindings()
    teclas.add('escape', eager=True)(lambda e: e.app.exit(exception=Atras()))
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


def menu(pregunta, opciones, volver='‹ Volver', buscar=False, inicial=None, colores=None):
    """opciones: [(valor, rótulo)] o separadores (None, título). Devuelve el valor, o None si elige volver.
    colores: {valor: color de tema} para filas de datos, cuyo rótulo no dice una acción."""
    elecciones = [questionary.Separator(r) if v is None else questionary.Choice(r, value=v) for v, r in opciones]
    if volver:
        elecciones += [questionary.Separator(' '), questionary.Choice(volver, value='\0')]
    q = questionary.select(pregunta, choices=elecciones, style=tema.ESTILO, default=inicial, use_search_filter=buscar, use_jk_keys=not buscar,
                           instruction='(escriba para buscar)' if buscar else ' ')
    tema.colorear(q, {c.title: (colores or {}).get(c.value) or tema.rol(c.title)
                      for c in elecciones if not isinstance(c, questionary.Separator)})
    try:
        r = preguntar(q)
    except Atras:
        if volver:      # en un menú con «Volver», Esc hace lo mismo
            return None
        raise
    return None if r == '\0' else r


def pedir_texto(rotulo, inicial='', validar=None, ayuda='', secreto=False):
    """validar(x) devuelve el mensaje de error o None."""
    if ayuda:
        con.print(ayuda, style='dim', markup=False)
    tipo = questionary.password if secreto else questionary.text
    return preguntar(tipo(rotulo, default=str(inicial), style=tema.ESTILO,
                          validate=lambda x: (validar(x.strip()) if validar else None) or True)).strip()


def si(pregunta, inicial=False):
    return menu(pregunta, [('si', 'Sí'), ('no', 'No')], volver=None, inicial='si' if inicial else 'no') == 'si'


def confirmar(titulo, texto, escribir=None, aceptar='Sí, aplicar', persona=None):
    """True solo si se acepta. Con `escribir` hay que teclear esa palabra. Esc o dejarlo vacío cancela."""
    lineas = texto.split('\n')
    if len(lineas) > con.height - 14:       # vista previa larga: se lee por páginas antes de decidir
        leer_texto(titulo, texto, salir='Continuar')
        texto = f'{lineas[0]}\n(el detalle se acaba de mostrar)'
    pantalla(titulo)
    if persona:
        con.print(persona, style=tema.TITULO, markup=False)
    color = {'peligro': 'red', 'cuidado': 'yellow'}.get(tema.rol(aceptar), tema.MARCO)     # el marco avisa lo delicado
    con.print(Panel(Text(texto), border_style=color, expand=False, padding=(0, 1)))
    try:
        if escribir:
            return pedir_texto(f'Escriba «{escribir}» para {aceptar.lower()}',
                               validar=lambda x: None if x in ('', escribir) else 'No coincide (vacío o Esc cancela).') == escribir
        return menu('¿Seguir?', [('no', 'No, cancelar'), ('si', aceptar)], volver=None) == 'si'
    except Atras:
        return False


def leer_texto(titulo, texto, salir='‹ Volver'):
    """Texto de cualquier largo, por páginas (la pantalla de la app no tiene barra de desplazamiento)."""
    lineas = texto if isinstance(texto, list) else texto.split('\n')
    pag = 0
    while True:
        alto = max(5, con.height - 9)
        total = max(1, -(-len(lineas) // alto))
        pag = max(0, min(pag, total - 1))
        pantalla(titulo)
        for linea in lineas[pag * alto:(pag + 1) * alto]:
            con.print(linea, markup=False)
        opciones = ([('+', f'Página siguiente ({pag + 1} de {total})')] if pag < total - 1 else []) + ([('-', 'Página anterior')] if pag else [])
        try:
            r = menu(' ', opciones, volver=salir)
        except Atras:
            return
        if r is None:
            return
        pag += 1 if r == '+' else -1


def columnas(filas, titulos):
    """Alinea una lista para usarla como menú: (encabezado, [líneas])."""
    todas = [titulos, *[[str(x) for x in f] for f in filas]]
    anchos = [max(len(f[i]) for f in todas) for i in range(len(titulos))]
    unir = ['  '.join(x.ljust(a) for x, a in zip(f, anchos)).rstrip() for f in todas]
    return unir[0], unir[1:]


# ------------------------------------------------------------------ datos
def leer(fn, *args):
    """Lectura con indicador. Si la herramienta falla, propaga d.Fallo."""
    with con.status('Leyendo…'):
        return fn(*args)


def trabajar(fn, *args, **kw):
    with con.status('Trabajando…'):
        return fn(*args, **kw)


def cambiar(usuario, *args, stdin='', quien='', forzar=None):
    """Cambio con wv-vpn. Si lo protege (--force), segunda confirmación escribiendo el usuario (o la palabra de `forzar`).
    Devuelve el sobre, o None si no se hizo. Las claves que traiga se entregan aquí."""
    try:
        try:
            r = trabajar(d.cambiar, *args, stdin=stdin)
        except d.Fallo as e:
            if not e.forzable:
                raise
            titulo, aviso, palabra = forzar or ('Protección del servidor', 'Si sigue, puede dejar al servidor sin quien lo administre.', usuario)
            if not confirmar(titulo, f'{e}\n\n{aviso}', escribir=palabra, aceptar='Hacerlo de todos modos',
                             persona=None if forzar else quien or usuario):
                return None
            r = trabajar(d.cambiar, *args, '--force', stdin=stdin)
    except d.Fallo as e:
        avisar(f'No se hizo el cambio: {e}', 'bold red')
        return None
    if r.get('secretos'):
        from entrega import entregar    # aquí: entrega.py usa este módulo
        entregar(usuario, r['secretos'])
    avisar('Listo.')
    return r


def aplicar(herramienta, *args, stdin='', json_=True, aviso='Listo.'):
    """Cambio con otra herramienta (aide, access, internet, setip, restaurar, install)."""
    try:
        r = trabajar(d.cambiar, *args, stdin=stdin, herramienta=herramienta, json_=json_)
    except d.Fallo as e:
        avisar(f'No se hizo el cambio: {e}', 'bold red')
        return None
    avisar(aviso)
    return r


def panel(texto, titulo='', color=tema.MARCO):
    con.print(Panel(tema.ficha(texto), title=f'[{tema.TITULO}] {titulo} [/]' if titulo else None,
                    border_style=color, expand=False, padding=(0, 2)))
