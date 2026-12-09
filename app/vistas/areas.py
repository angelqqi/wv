"""Áreas y carpetas: tabla de áreas y, al lado (o al abrirla con Enter), lo que se puede hacer con la elegida."""
from rich.text import Text
from textual.containers import Vertical
from textual.widgets import DataTable, Static
from rich.markup import escape

import datos as d
from ventanas import Campo, Confirmar, Formulario

from .base import Maestro, fila, volver


class Areas(Maestro):
    ACCIONES = ('area-nueva', 'area-cambiar', 'area-eliminar', 'carpetas-sync')

    def lista(self):
        yield Static('Cada área tiene su carpeta compartida. Dirección puede leer las que usted autorice.', classes='nota')
        yield fila('', ('Nueva área', 'area-nueva', 'primary'), ('Reponer carpetas', 'carpetas-sync'))
        yield DataTable(id='tabla-areas', zebra_stripes=True, cursor_type='row')

    def detalle(self):
        yield Static('Elija un área de la lista.', id='area-vacio', classes='nota')
        with Vertical(id='area-ficha'):
            yield volver('‹ Áreas')
            yield Static(id='area-nombre', classes='persona')
            yield Static(id='area-datos', classes='despues')
            yield fila('', ('Cambiar quién la lee', 'area-cambiar'), ('Eliminar área', 'area-eliminar'))
            yield Static('Eliminar un área guarda sus archivos en la carpeta de archivo; no se borran.', classes='nota')

    def pintar(self):
        a = self.app
        t = self.query_one('#tabla-areas', DataTable)
        previa = self.area_actual()
        pos = t.cursor_row
        t.clear()
        ok = a.tono('success')
        if not t.columns:
            t.add_columns('Área', 'Usuarios', 'Dirección lee')
        for nombre, x in sorted(a.areas.items()):
            t.add_row(nombre, str(len(x['miembros'])), Text('Sí', style=f'bold {ok}') if x['direccion_lee'] else Text('No', style='dim'), key=nombre)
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
            self.query_one('#area-datos', Static).update(
                f'Usuarios: {escape(", ".join(x["miembros"]) or "ninguno")}\nDirección puede leer su carpeta: {"sí" if x["direccion_lee"] else "no"}')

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
            await self.area_formulario()
        elif accion == 'area-cambiar':
            area = self.area_elegida()
            if area:
                await self.area_formulario(area)
        elif accion == 'area-eliminar':
            area = self.area_elegida()
            if area:
                await self.cambiar_area(f'Eliminar el área {area}', f'Área: {area}\nLos usuarios del área deben pasar antes a otra.',
                                        'area-del', area, escribir=area, aceptar='Eliminar el área')
        elif accion == 'carpetas-sync':
            await self.cambiar_area('Reponer carpetas', 'Deja las carpetas compartidas como dice la configuración de áreas.', 'shares-sync')

    async def area_formulario(self, area=None):
        """Crear (area=None) o cambiar si Dirección lee la carpeta de un área."""
        a = self.app
        campos = [Campo('direccion', '¿Dirección puede leer esta carpeta?', tipo='marca', valor=a.areas[area]['direccion_lee'] if area else False)]
        if not area:
            campos.insert(0, Campo('nombre', 'Nombre del área', ayuda='Sin espacios, en minúsculas. Será el nombre de su carpeta.'))
        v = await a.push_screen_wait(Formulario('Nueva área' if not area else f'Área {area}', campos, aceptar='Continuar',
                                                validar=lambda v: None if area or v['nombre'] else 'Falta el nombre del área.'))
        if v:
            nombre = area or v['nombre']
            lee = 'yes' if v['direccion'] else 'no'
            await self.cambiar_area('Nueva área' if not area else f'Cambiar el área {area}', f'Área: {nombre}',
                                    'area-add' if not area else 'area-set', nombre, '--direccion-reads', lee)

    async def cambiar_area(self, titulo, texto, *args, escribir=None, aceptar='Sí, aplicar'):
        """Orden de áreas: primero `--plan` (qué cambiaría), luego una sola ventana con la vista previa y la confirmación."""
        a = self.app
        lineas = await a.pedir(d.plan, *args)
        if lineas is None:
            return None
        if not await a.push_screen_wait(Confirmar(titulo, texto + '\n\n' + '\n'.join(lineas), escribir=escribir, aceptar=aceptar)):
            return None
        r = await a.pedir(d.cambiar, *args, cambio=True)
        if r is not None:
            await a.recargar('areas', 'roles', 'personas')
            self.ver_lista()
        return r
