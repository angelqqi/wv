"""Áreas y carpetas: quién entra a cada carpeta y si solo ve o también edita."""
from rich.markup import escape

import candado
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
        ui.pantalla('Áreas y carpetas', datos=True)
        r = ui.menu('Elija', [('+', '+ Nueva área'), ('p', 'Permisos de carpetas'), ('s', 'Reponer carpetas'),
                              (None, ' '), (None, cab), *[('a:' + n, l) for n, l in zip(sorted(lista), lineas)]], recarga=True)
        if r is None:
            return
        if r is ui.RECARGAR:
            continue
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
        ui.pantalla('Área ' + nombre, datos=True)
        ui.panel(f'Usuarios: {escape(", ".join(x["miembros"]) or "ninguno")}\n'
                 f'Editan su carpeta: {escape(", ".join([nombre, *entran(x["acceso"], "rw")]))}\n'
                 f'Solo la ven: {escape(", ".join(entran(x["acceso"], "ro")) or "nadie")}')
        ui.con.print('Eliminar un área guarda sus archivos en la carpeta de archivo; no se borran.', style='dim')
        r = ui.menu('¿Qué quiere hacer?', [('p', 'Cambiar permisos'), ('e', 'Eliminar área')], recarga=True)
        if r is None:
            return
        if r is ui.RECARGAR:
            continue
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
    """Una carpeta y todos los grupos hacia abajo. Los cambios se acumulan y se aplican juntos."""
    if not lista:
        return ui.avisar('No hay áreas todavía.', 'yellow')
    carpeta = carpeta or ui.menu('¿Qué carpeta?', [(c, c) for c in sorted(lista)], buscar=True)
    if carpeta is None:
        return
    antes = lista[carpeta]['acceso']
    tabla = {g: antes.get(g, 'none') for g in [K.FIJOS[1], *sorted(lista)] if g != carpeta}
    nombres = {'none': 'Sin acceso', **K.NIVELES}
    colores = {'none': 'sin', 'ro': 'ver', 'rw': 'edita'}
    elegido = None
    while True:
        cambios = {g: v for g, v in tabla.items() if v != antes.get(g, 'none')}
        cab, lineas = ui.columnas([(g, nombres[v] + (' *' if g in cambios else '')) for g, v in tabla.items()], ('Grupo', 'Acceso'))
        ui.pantalla('Permisos · carpeta ' + carpeta)
        ui.con.print(f'La carpeta es del área {carpeta}, que siempre edita. * = cambio sin aplicar.', style='dim', markup=False)
        opciones = [(None, cab), *zip(tabla, lineas)]
        if cambios:
            opciones += [(None, ' '), ('+', 'Aplicar los cambios')]
        g = ui.menu('Elija un grupo para cambiar su acceso', opciones, buscar=True, inicial=elegido,
                    volver='‹ Volver (descarta lo no aplicado)' if cambios else '‹ Volver',
                    colores={g: colores[v] for g, v in tabla.items()})
        if g is None:
            return
        if g == '+':        # ningún grupo puede llamarse así
            orden = ('area-set', carpeta, *[x for g, n in cambios.items() for x in ('--grupo', g, '--nivel', n)])
            if cambiar_area('Aplicar permisos', f'Cambian los permisos de la carpeta {carpeta}.', [orden]):
                return
            continue
        elegido = g
        try:
            tabla[g] = ui.menu(f'Acceso de {g} a la carpeta {carpeta}', list(nombres.items()), volver=None,
                               inicial=tabla[g], colores=colores)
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
    with candado.ocupado():     # varias órdenes seguidas: otra app con --forzar no puede cerrar esta entre una y otra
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
