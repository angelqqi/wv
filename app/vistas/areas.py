"""Áreas y carpetas: tabla de áreas y, al lado (o al abrirla con Enter), lo que se puede hacer con la elegida.
«Permisos de carpetas» abre la tabla carpetas × grupos: quién entra a cada carpeta y si solo ve o también edita."""
from rich.text import Text
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.widgets import DataTable, Label, Static
from rich.markup import escape

import constantes as K
import datos as d
from ventanas import Campo, Confirmar, Formulario, Ventana, boton

from .base import Maestro, fila, volver

SIGUIENTE = {'none': 'ro', 'ro': 'rw', 'rw': 'none'}


def grupos_con_acceso(areas):
    """Columnas de la tabla: dirección y las áreas (el mismo orden que usa wv-vpn)."""
    return [K.FIJOS[1], *sorted(areas)]


def entran(acceso, nivel):
    return [g for g, n in sorted(acceso.items(), key=lambda x: (x[0] != K.FIJOS[1], x[0])) if n == nivel]


class Permisos(Ventana):
    """Devuelve {carpeta: {grupo: 'none'|'ro'|'rw'}} con SOLO lo cambiado, o None. No aplica nada."""

    def __init__(self, areas, carpeta=None, ver_color='', edita_color=''):
        super().__init__()
        self.areas, self.carpeta = areas, carpeta
        self.colores = {'ro': ver_color, 'rw': edita_color}
        self.grupos = grupos_con_acceso(areas)
        self.tabla = {c: {g: x['acceso'].get(g, 'none') for g in self.grupos if g != c} for c, x in areas.items()}

    def compose(self):
        with Vertical(classes='caja ancha permisos'):
            yield Label('Permisos de carpetas', classes='titulo')
            yield Static('Filas: carpetas. Columnas: grupos. En la casilla elegida, Enter o clic la cambia. La dueña siempre edita.', classes='nota')
            yield DataTable(id='tabla-permisos', cursor_type='cell', fixed_columns=1, zebra_stripes=True)
            with VerticalScroll(id='vista-caja', can_focus=False):
                yield Static(id='vista-grupo')
            yield Static('', id='error', classes='error')
            with Horizontal(classes='botones'):
                yield boton('Aplicar…', 'ok', 'primary')
                yield boton('Cancelar', 'no')

    def on_mount(self):
        super().on_mount()
        t = self.query_one(DataTable)
        t.add_column('Carpeta', key='')
        for g in self.grupos:
            t.add_column(g, key=g)
        for c in sorted(self.tabla):
            t.add_row(Text(c, style='bold'), *[self.casilla(c, g) for g in self.grupos], key=c)
        fila_ = sorted(self.tabla).index(self.carpeta) if self.carpeta in self.tabla else 0
        t.move_cursor(row=fila_, column=1)
        t.focus()
        self.ver()

    def ajustar(self):
        pass    # la tabla ocupa lo que sobra (ver estilo.tcss): no se recorta como los textos de las otras ventanas

    def casilla(self, carpeta, grupo):
        if carpeta == grupo:
            return Text('Dueña', style='dim')
        nivel = self.tabla[carpeta][grupo]
        return Text(K.NIVELES.get(nivel, '—'), style=f'bold {self.colores[nivel]}' if nivel in self.colores else 'dim')

    def elegida(self):
        t = self.query_one(DataTable)
        celda = t.coordinate_to_cell_key(t.cursor_coordinate)
        return celda.row_key.value, celda.column_key.value or None

    def ver(self):
        """Lo que vería alguien del grupo de la columna elegida (con los cambios sin aplicar incluidos)."""
        carpeta, grupo = self.elegida()
        grupo = grupo or carpeta     # en la columna de nombres: el grupo de esa carpeta
        niveles = {c: 'rw' if c == grupo else fila_[grupo] for c, fila_ in self.tabla.items()}
        ve = [f'{c} ({K.NIVELES[n].lower()})' for c, n in sorted(niveles.items()) if n != 'none']
        if grupo == K.FIJOS[1]:
            ve.insert(0, f'{grupo} (edita)')
        no = [c for c, n in sorted(niveles.items()) if n == 'none']
        self.query_one('#vista-grupo', Static).update(
            f'[b]Alguien de {escape(grupo)}[/] entra a: {escape(", ".join(ve) or "ninguna")}'
            + (f'\nNo entra a: {escape(", ".join(no))}' if no else ''))

    def on_data_table_cell_highlighted(self, e):
        e.stop()
        self.query_one('#error', Static).update('')
        self.ver()

    def on_data_table_cell_selected(self, e):
        e.stop()
        carpeta, grupo = e.cell_key.row_key.value, e.cell_key.column_key.value or None    # la casilla pulsada, no la del cursor de ahora
        if not grupo:
            return
        if carpeta == grupo:
            return self.query_one('#error', Static).update(f'{carpeta} es la dueña de su carpeta: siempre edita.')
        self.tabla[carpeta][grupo] = SIGUIENTE[self.tabla[carpeta][grupo]]
        self.query_one(DataTable).update_cell(carpeta, grupo, self.casilla(carpeta, grupo), update_width=True)
        self.query_one('#error', Static).update('')
        self.ver()

    def cambios(self):
        out = {}
        for c, fila_ in sorted(self.tabla.items()):
            nuevos = {g: n for g, n in fila_.items() if n != self.areas[c]['acceso'].get(g, 'none')}
            if nuevos:
                out[c] = nuevos
        return out

    def on_button_pressed(self, e):
        e.stop()
        if e.button.name != 'ok':
            return self.dismiss(None)
        if not self.cambios():
            return self.query_one('#error', Static).update('No cambió ningún permiso.')
        self.dismiss(self.cambios())


class Areas(Maestro):
    ACCIONES = ('area-nueva', 'area-permisos', 'area-permisos-esta', 'area-eliminar', 'carpetas-sync')

    def lista(self):
        yield Static('Cada área tiene su carpeta compartida. Otros grupos entran solo si usted lo permite.', classes='nota')
        yield fila('', ('Nueva área', 'area-nueva', 'primary'), ('Permisos', 'area-permisos'), ('Reponer carpetas', 'carpetas-sync'))
        yield DataTable(id='tabla-areas', zebra_stripes=True, cursor_type='row')

    def detalle(self):
        yield Static('Elija un área de la lista.', id='area-vacio', classes='nota')
        with Vertical(id='area-ficha'):
            yield volver('‹ Áreas')
            yield Static(id='area-nombre', classes='persona')
            yield Static(id='area-datos', classes='despues')
            yield fila('', ('Cambiar permisos', 'area-permisos-esta'), ('Eliminar área', 'area-eliminar'))
            yield Static('Eliminar un área guarda sus archivos en la carpeta de archivo; no se borran.', classes='nota')

    def pintar(self):
        a = self.app
        t = self.query_one('#tabla-areas', DataTable)
        previa = self.area_actual()
        pos = t.cursor_row
        t.clear()
        if not t.columns:
            t.add_columns('Área', 'Usuarios', 'Otros que entran')
        for nombre, x in sorted(a.areas.items()):
            otros = ', '.join(f'{g} ({K.NIVELES[n].lower()})' for n in ('rw', 'ro') for g in entran(x['acceso'], n))
            t.add_row(nombre, str(len(x['miembros'])), escape(otros) if otros else Text('nadie', style='dim'), key=nombre)
        if t.row_count:
            try:
                t.move_cursor(row=t.get_row_index(previa) if previa else min(pos, t.row_count - 1))
            except Exception:
                t.move_cursor(row=min(pos, t.row_count - 1))
        self.pintar_detalle()

    def area_actual(self):
        t = self.query_one('#tabla-areas', DataTable)
        if not t.row_count:
            return None
        try:
            return t.coordinate_to_cell_key((t.cursor_row, 0)).row_key.value
        except Exception:
            return None

    def pintar_detalle(self):
        a = self.app
        nombre = self.area_actual()
        x = a.areas.get(nombre) if nombre else None
        self.query_one('#area-ficha').display = bool(x)
        self.query_one('#area-vacio').display = not x
        if x:
            self.query_one('#area-nombre', Static).update(escape(nombre))
            edita = [nombre, *entran(x['acceso'], 'rw')]
            self.query_one('#area-datos', Static).update(
                f'Usuarios: {escape(", ".join(x["miembros"]) or "ninguno")}\n'
                f'Editan su carpeta: {escape(", ".join(edita))}\n'
                f'Solo la ven: {escape(", ".join(entran(x["acceso"], "ro")) or "nadie")}')

    def on_data_table_row_highlighted(self, e):
        e.stop()
        self.pintar_detalle()

    def on_data_table_row_selected(self, e):
        e.stop()
        self.pintar_detalle()
        self.ver_detalle()
        self.call_after_refresh(self.enfocar_detalle)

    def enfocar_lista(self):
        self.query_one('#tabla-areas', DataTable).focus()

    def area_elegida(self):
        nombre = self.area_actual()
        if not nombre:
            self.app.notify('No hay áreas todavía.', severity='warning')
        return nombre

    async def hacer(self, accion):
        if accion == 'area-nueva':
            await self.area_nueva()
        elif accion == 'area-permisos':
            await self.permisos()
        elif accion == 'area-permisos-esta':
            area = self.area_elegida()
            if area:
                await self.permisos(area)
        elif accion == 'area-eliminar':
            area = self.area_elegida()
            if area:
                await self.cambiar_area(f'Eliminar el área {area}', f'Área: {area}\nLos usuarios del área deben pasar antes a otra.',
                                        [('area-del', area)], escribir=area, aceptar='Eliminar el área')
        elif accion == 'carpetas-sync':
            await self.cambiar_area('Reponer carpetas', 'Deja las carpetas compartidas como dice la configuración de áreas.', [('shares-sync',)])

    async def area_nueva(self):
        v = await self.app.push_screen_wait(Formulario(
            'Nueva área', [Campo('nombre', 'Nombre del área', ayuda='Sin espacios, en minúsculas. Será el nombre de su carpeta.')],
            nota='Al crearla solo entra su propio grupo. Para que otros entren, use «Permisos».', aceptar='Continuar',
            validar=lambda v: None if v['nombre'] else 'Falta el nombre del área.'))
        if v:
            await self.cambiar_area('Nueva área', f'Área: {v["nombre"]}', [('area-add', v['nombre'])])

    async def permisos(self, carpeta=None):
        a = self.app
        if not a.areas:
            return a.notify('No hay áreas todavía.', severity='warning')
        cambios = await a.push_screen_wait(Permisos(a.areas, carpeta, a.tono('primary'), a.tono('success')))
        if not cambios:
            return
        ordenes = [('area-set', c, *[x for g, n in cs.items() for x in ('--grupo', g, '--nivel', n)]) for c, cs in cambios.items()]
        texto = 'Cambian los permisos de: ' + ', '.join(cambios)
        if len(ordenes) > 1:
            texto += f'\nSon {len(ordenes)} carpetas: Samba se reinicia {len(ordenes)} veces, una por carpeta.'
        await self.cambiar_area('Aplicar permisos', texto, ordenes)

    async def cambiar_area(self, titulo, texto, ordenes, escribir=None, aceptar='Sí, aplicar'):
        """Órdenes de áreas: primero `--plan` (qué cambiaría), luego una sola ventana con la vista previa y la confirmación."""
        a = self.app
        lineas = []
        for orden in ordenes:
            plan = await a.pedir(d.plan, *orden)
            if plan is None:
                return
            lineas += plan
        if not await a.push_screen_wait(Confirmar(titulo, texto + '\n\n' + '\n'.join(lineas), escribir=escribir, aceptar=aceptar)):
            return
        hechas = 0
        for orden in ordenes:     # cada orden es todo o nada; si una falla, las siguientes no se intentan
            if await a.pedir(d.cambiar, *orden, cambio=True) is None:
                break
            hechas += 1
        if hechas:
            await a.recargar('areas', 'roles', 'personas')
            self.ver_lista()
