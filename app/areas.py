"""Áreas y carpetas: quién entra a cada carpeta y si solo ve o también edita."""
from rich.markup import escape
from rich.table import Table

import constantes as K
import datos as d
import ui


def entran(acceso, nivel):
    return [g for g, n in sorted(acceso.items(), key=lambda x: (x[0] != K.FIJOS[1], x[0])) if n == nivel]


def areas():
    while True:
        lista = ui.leer(d.areas)
        cab, lineas = ui.columnas(
            [(n, len(x['miembros']), ', '.join(f'{g} ({K.NIVELES[v].lower()})' for v in ('rw', 'ro') for g in entran(x['acceso'], v)) or 'nadie')
             for n, x in sorted(lista.items())], ('Área', 'Usuarios', 'Otros que entran'))
        ui.pantalla('Áreas y carpetas')
        r = ui.menu('Elija', [('+', '+ Nueva área'), ('p', 'Permisos de carpetas'), ('s', 'Reponer carpetas'),
                              (None, cab), *[('a:' + n, l) for n, l in zip(sorted(lista), lineas)]])
        if r is None:
            return
        try:
            if r == '+':
                nueva()
            elif r == 'p':
                permisos(lista)
            elif r == 's':
                cambiar_area('Reponer carpetas', 'Deja las carpetas compartidas como dice la configuración de áreas.', [('shares-sync',)])
            else:
                ficha(r[2:])
        except ui.Atras:
            pass


def ficha(nombre):
    while True:
        lista = ui.leer(d.areas)
        x = lista.get(nombre)
        if not x:
            return
        ui.pantalla('Área ' + nombre)
        ui.panel(f'Usuarios: {escape(", ".join(x["miembros"]) or "ninguno")}\n'
                 f'Editan su carpeta: {escape(", ".join([nombre, *entran(x["acceso"], "rw")]))}\n'
                 f'Solo la ven: {escape(", ".join(entran(x["acceso"], "ro")) or "nadie")}')
        ui.con.print('Eliminar un área guarda sus archivos en la carpeta de archivo; no se borran.', style='dim')
        r = ui.menu('¿Qué quiere hacer?', [('p', 'Cambiar permisos'), ('e', 'Eliminar área')])
        if r is None:
            return
        try:
            if r == 'p':
                permisos(lista, nombre)
            else:
                cambiar_area(f'Eliminar el área {nombre}', f'Área: {nombre}\nLos usuarios del área deben pasar antes a otra.',
                             [('area-del', nombre)], escribir=nombre, aceptar='Eliminar el área')
        except ui.Atras:
            pass


def nueva():
    ui.pantalla('Nueva área')
    ui.con.print('Al crearla solo entra su propio grupo. Para que otros entren, use «Permisos».', style='dim')
    nombre = ui.pedir_texto('Nombre del área', ayuda='Sin espacios, en minúsculas. Será el nombre de su carpeta.',
                            validar=lambda x: None if x else 'Falta el nombre del área.')
    cambiar_area('Nueva área', f'Área: {nombre}', [('area-add', nombre)])


def permisos(lista, carpeta=None):
    """Tabla carpetas × grupos. Los cambios se acumulan y se aplican juntos."""
    if not lista:
        return ui.avisar('No hay áreas todavía.', 'yellow')
    grupos = [K.FIJOS[1], *sorted(lista)]
    tabla = {c: {g: x['acceso'].get(g, 'none') for g in grupos if g != c} for c, x in lista.items()}
    nombres = {'none': '—', **K.NIVELES}
    while True:
        cambios = {c: n for c, fila in sorted(tabla.items())
                   if (n := {g: v for g, v in fila.items() if v != lista[c]['acceso'].get(g, 'none')})}
        ui.pantalla('Permisos de carpetas')
        ui.con.print('Filas: carpetas. Columnas: grupos. * = cambio sin aplicar.', style='dim')
        t = Table('Carpeta', *grupos)
        for c in sorted(tabla):
            t.add_row(c, *['[dim]Dueña[/]' if c == g else nombres[tabla[c][g]] + ('[yellow]*[/]' if g in cambios.get(c, {}) else '')
                           for g in grupos])
        ui.con.print(t)
        r = ui.menu('¿Qué quiere hacer?', [('c', 'Cambiar una casilla'), *([('a', 'Aplicar los cambios')] if cambios else [])],
                    volver='‹ Volver (descarta lo no aplicado)' if cambios else '‹ Volver')
        if r is None:
            return
        if r == 'a':
            ordenes = [('area-set', c, *[x for g, n in cs.items() for x in ('--grupo', g, '--nivel', n)]) for c, cs in cambios.items()]
            texto = 'Cambian los permisos de: ' + ', '.join(cambios)
            if len(ordenes) > 1:
                texto += f'\nSon {len(ordenes)} carpetas: Samba se reinicia {len(ordenes)} veces, una por carpeta.'
            if cambiar_area('Aplicar permisos', texto, ordenes):
                return
            continue
        try:
            c = carpeta or ui.menu('¿Qué carpeta?', [(c, c) for c in sorted(tabla)])
            if c is None:
                continue
            g = ui.menu(f'¿Qué grupo, en la carpeta {c}?', [(g, f'{g}  (ahora: {nombres[tabla[c][g]]})') for g in grupos if g != c])
            if g is None:
                continue
            tabla[c][g] = ui.menu('Acceso', [('none', 'Sin acceso'), ('ro', K.NIVELES['ro']), ('rw', K.NIVELES['rw'])],
                                  volver=None, inicial=tabla[c][g])
        except ui.Atras:
            pass


def cambiar_area(titulo, texto, ordenes, escribir=None, aceptar='Sí, aplicar'):
    """Primero `--plan` (qué cambiaría), luego una sola confirmación. True si se aplicó algo."""
    try:
        lineas = [l for orden in ordenes for l in ui.leer(d.plan, *orden)]
    except d.Fallo as e:
        ui.avisar(str(e), 'bold red')
        return False
    if not ui.confirmar(titulo, texto + '\n\n' + '\n'.join(lineas), escribir=escribir, aceptar=aceptar):
        return False
    hechas = 0
    for orden in ordenes:     # cada orden es todo o nada; si una falla, las siguientes no se intentan
        try:
            ui.trabajar(d.cambiar, *orden)
        except d.Fallo as e:
            ui.avisar(f'No se hizo el cambio: {e}' + (f' ({hechas} de {len(ordenes)} sí se aplicaron)' if hechas else ''), 'bold red')
            break
        hechas += 1
    if hechas == len(ordenes):
        ui.avisar('Listo.')
    return hechas > 0
