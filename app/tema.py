"""Aspecto: colores por significado, color de cada opción según su acción y etiquetas de las fichas.
Colores con nombre (los de la terminal), así se leen con cualquier tema. El color nunca es la única señal:
la opción dice lo que hace y la elegida lleva » y fondo.
La consola de la máquina no tiene fondos claros y pinta la negrita como color claro: sobre un fondo, letra negra,
sin negrita y sin vídeo inverso (con él, la letra queda del mismo color que el fondo)."""
import re

from prompt_toolkit.styles import Style
from rich.text import Text

MARCO = 'cyan'                  # bordes de paneles y tablas
TITULO = 'bold bright_cyan'
ETIQUETA = 'cyan'               # el «Área:» de una ficha
BARRA = 'black on cyan'         # nombre de la app en cada pantalla

ESTILO = Style([
    ('qmark', 'fg:ansibrightcyan bold'), ('question', 'bold'), ('pointer', 'fg:ansibrightcyan bold'),
    ('answer', 'fg:ansigreen'), ('instruction', 'fg:ansigray'),
    ('separator', 'fg:ansibrightcyan bold'),      # encabezados de lista y divisiones
    ('crear', 'fg:ansibrightgreen'), ('cuidado', 'fg:ansiyellow'), ('peligro', 'fg:ansibrightred'),
    ('volver', 'fg:ansibrightblack'), ('normal', ''),
    ('edita', 'fg:ansibrightgreen'), ('ver', 'fg:ansibrightcyan'), ('sin', 'fg:ansibrightblack'),   # acceso a una carpeta
    ('elegida', 'noreverse nobold fg:ansiblack bg:ansicyan'),    # la opción bajo el cursor, igual para todas
    ('highlighted', ''), ('selected', ''),        # sin el vídeo inverso que questionary trae de fábrica
])

# Una opción toma el color según cómo empieza su rótulo; lo que no está aquí es «normal».
_ROLES = (('peligro', ('Eliminar', 'Descartar', 'Restaurar')),
          ('cuidado', ('→', 'Dar de baja', 'Quitar', 'Deshacer', 'Apagar', 'Renovar', 'Hacerlo', 'Cambiar ahora', 'Cerrar', 'Desbloquear')),
          ('crear', ('+', 'Sí', 'Crear', 'Agregar', 'Preparar', 'Aceptar', 'Aplicar', 'Activar', 'Confirmar', 'Devolver', 'Dar acceso', 'Nuevo usuario')),
          ('volver', ('‹', 'No', 'Salir', 'Cómo funciona', '¿Qué es', 'Ayuda')))
_NEUTRAS = ('Activar o apagar',)  # empiezan como una acción de color, pero solo abren una lista


def rol(rotulo):
    if rotulo.startswith(_NEUTRAS):
        return 'normal'
    for nombre, inicios in _ROLES:
        for i in inicios:
            if rotulo == i or rotulo.startswith((i + ' ', i + ',')) or (i in ('+', '→', '‹') and rotulo.startswith(i)):
                return nombre
    return 'normal'


def colorear(pregunta, colores):
    """Da color a las opciones de una pregunta de questionary. Se hace al dibujar para que el rótulo
    siga siendo texto simple (el filtro de búsqueda de questionary lo necesita). colores: {rótulo: color}."""
    for control in pregunta.application.layout.find_all_controls():
        original = getattr(control, 'text', None)
        if getattr(original, '__name__', '') != '_get_choice_tokens':
            continue

        def con_color(dibujar=original):
            salida, bajo_cursor = [], False
            for t in dibujar():
                if t[0] == '[SetCursorPosition]':
                    bajo_cursor = True
                elif t[1] in colores:     # questionary marca también la opción inicial: solo cuenta la del cursor
                    t = (f'class:{colores[t[1]]}' + (' class:elegida' if bajo_cursor else ''), t[1])
                    bajo_cursor = False
                salida.append(t)
            return salida
        control.text = con_color


# ------------------------------------------------------------------ fichas
_CAMPO = re.compile(r'^ *(?:(?!  )[^:\n(•]){1,30}:(?=\s|$)', re.M)
_ESTADOS = (('bold green', r'(?<=: )(activa|encendido|vigente|Completa)\b'),
            ('bold yellow', r'(?<=: )(apagado|por vencer)\b'),
            ('bold red', r'(?<=: )(sin acceso|vencido)\b'))


def ficha(marcado):
    """Texto con marcado de Rich -> las etiquetas «Campo:» en color y los estados resaltados."""
    t = Text.from_markup(marcado)
    for m in _CAMPO.finditer(t.plain):
        t.stylize(ETIQUETA, m.start(), m.end())
    for estilo, patron in _ESTADOS:
        t.highlight_regex(patron, estilo)
    return t
