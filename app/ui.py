"""Piezas comunes de la app: pantalla, preguntas, confirmaciones y lectura/cambio de datos.
Cada pantalla se dibuja entera (se limpia antes). Esc o Ctrl+C en una pregunta vuelve un paso sin cambiar nada."""
import questionary
from rich.console import Console
from rich.markup import escape
from rich.panel import Panel
from rich.text import Text

import cache
import candado
import datos as d
import tema
from preguntas import RECARGAR, Atras, Inactivo, preguntar      # las pantallas los usan como ui.Atras, ui.RECARGAR...

con = Console(highlight=False)
LEYENDO = 'Leyendo… (Ctrl+C para cancelar)'
_mensajes = []      # resultado de la última acción: se muestra arriba de la pantalla siguiente (la limpieza no lo borra)


# ------------------------------------------------------------------ pantalla
def pantalla(titulo='', datos=False):
    """datos=True: la pantalla muestra lecturas y se puede actualizar; se dice de qué hora son."""
    con.clear()
    con.print(f'[{tema.BARRA}] Watchtower Vault [/]' + (f'  [{tema.TITULO}]{escape(titulo)}[/]' if titulo else ''))
    con.rule(style=tema.MARCO)
    hora = cache.leido_a_las()
    if datos and hora:
        con.print(f'Leído a las {hora} · F5 o Ctrl+R actualiza', style='dim')
    for texto, estilo in _mensajes:
        marca = '[!] ' if 'red' in estilo or 'yellow' in estilo else '[OK] '
        con.print(marca + texto, style=estilo, markup=False)
    _mensajes.clear()


def avisar(texto, estilo='bold green'):
    _mensajes.append((texto, estilo))


# ------------------------------------------------------------------ preguntas
def menu(pregunta, opciones, volver='‹ Volver', buscar=False, inicial=None, colores=None, recarga=False):
    """opciones: [(valor, rótulo)] o separadores (None, título). Devuelve el valor, o None si elige volver.
    recarga=True: F5 o Ctrl+R olvidan lo leído y devuelven RECARGAR (la pantalla se vuelve a leer).
    colores: {valor: color de tema} para filas de datos, cuyo rótulo no dice una acción."""
    elecciones = [questionary.Separator(r) if v is None else questionary.Choice(r, value=v) for v, r in opciones]
    if volver:
        elecciones += [questionary.Separator(' '), questionary.Choice(volver, value='\0')]
    q = questionary.select(pregunta, choices=elecciones, style=tema.ESTILO, default=inicial, use_search_filter=buscar, use_jk_keys=not buscar,
                           instruction='(escriba para buscar)' if buscar else ' ',
                           **({} if pregunta.strip() else {'qmark': ''}))     # sin pregunta, sin «?» suelto
    tema.colorear(q, {c.title: (colores or {}).get(c.value) or tema.rol(c.title)
                      for c in elecciones if not isinstance(c, questionary.Separator)})
    try:
        r = preguntar(q, recarga)
    except Atras:
        if volver:      # en un menú con «Volver», Esc hace lo mismo
            return None
        raise
    if r is RECARGAR:
        cache.limpiar()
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
    if len(partir(lineas)) > con.height - 14:       # vista previa larga: se lee por páginas antes de decidir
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


def partir(texto):
    """Texto (o lista de líneas) cortado al ancho de la terminal."""
    lineas = texto if isinstance(texto, list) else texto.split('\n')
    return [t.plain.rstrip() for linea in lineas for t in (Text(linea).wrap(con, con.width) or [Text()])]


def leer_texto(titulo, texto, salir='‹ Volver'):
    """Texto de cualquier largo, por páginas (la pantalla de la app no tiene barra de desplazamiento)."""
    lineas = partir(texto)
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
    """Lectura con indicador, cancelable. Propaga d.Fallo si la herramienta falla y d.Cancelado con Ctrl+C."""
    with con.status(LEYENDO):
        return fn(*args)


def trabajar(fn, *args, **kw):
    with con.status('Trabajando…'):
        return fn(*args, **kw)


def cambiar(usuario, *args, stdin='', quien='', forzar=None):
    """Cambio con wv-vpn. Si lo protege (--force), segunda confirmación escribiendo el usuario (o la palabra de `forzar`).
    Devuelve el sobre, o None si no se hizo. Las claves que traiga se entregan aquí.
    Todo va dentro de «ocupado»: entre el cambio y la entrega de sus claves no queda un hueco en que otra app con --forzar
    pueda cerrar esta y perderlas."""
    with candado.ocupado():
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


def panel(texto, titulo='', color=tema.MARCO, reservar=None):
    """reservar=filas que ocupa el resto de la pantalla: el recuadro se corta para caber y devuelve True."""
    t, cortado = tema.ficha(texto), False
    if reservar is not None:
        lineas, alto = t.wrap(con, con.width - 6), max(3, con.height - reservar)
        if len(lineas) > alto:
            t, cortado = Text('\n').join(lineas[:alto - 1]), True
            t.append(f'\n… y {len(lineas) - alto + 1} líneas más', style='dim')
    con.print(Panel(t, title=f'[{tema.TITULO}] {titulo} [/]' if titulo else None,
                    border_style=color, expand=False, padding=(0, 2)))
    return cortado
