"""Vigilancia: cambios en archivos (integridad) y quién entró y cuándo."""
from rich.markup import escape
from textual.widgets import Collapsible, DataTable, Static, TabbedContent, TabPane

import constantes as K
import datos as d
from ventanas import Campo, Confirmar, Formulario, Texto

from .base import Vista, enfocar_primero, fila


class Vigilancia(Vista):
    ACCIONES = ('revisar', 'comparar', 'informe-1', 'informe-7', 'informe-30', 'informe-fuera', 'informe-persona')

    def compose(self):
        with TabbedContent(id='pestanas', initial='p-cambios'):
            with TabPane('Cambios en archivos', id='p-cambios'):
                yield Static(id='cambios', classes='despues')
                yield fila('', ('Revisar y aprobar', 'revisar', 'primary'), ('Comparar ahora', 'comparar'))
                yield Collapsible(Static(K.QUE_ES, classes='nota'), title='¿Qué es esto?', collapsed=True, classes='ayuda-col')
            with TabPane('Accesos', id='p-accesos'):
                yield DataTable(id='tabla-eventos', zebra_stripes=True, cursor_type='row')
                yield Static('* fuera de horario', classes='nota')
                yield fila('Informe', ('Hoy', 'informe-1'), ('7 días', 'informe-7'), ('30 días', 'informe-30'),
                           ('Fuera de hora', 'informe-fuera'), ('Usuario', 'informe-persona'))

    def mostrar(self, pestana):
        self.app.set_focus(None)      # si el foco queda en la pestaña que se oculta, Textual la vuelve a activar un instante
        self.query_one(TabbedContent).active = 'p-' + pestana
        self.call_after_refresh(self.enfocar)

    @property
    def pestana(self):
        return self.query_one(TabbedContent).active[2:]

    def pintar(self):
        a = self.app
        self.query_one('#cambios', Static).update(
            f'[b]Hay {len(a.cambios)} aviso(s) sobre archivos importantes[/]\n' + escape('\n'.join(a.cambios)) + '\n\n¿Reconoce estos cambios?'
            if a.cambios else 'Sin cambios desde la última revisión.')
        self.boton('revisar').display = bool(a.cambios)
        t = self.query_one('#tabla-eventos', DataTable)
        if not t.columns:
            t.add_columns('Fecha', 'Hora', 'Origen', 'Usuario', 'Desde', 'Resultado')
        t.clear()
        for e in reversed(a.eventos):
            dia, _, resto = e['ts'].partition('T')
            t.add_row(dia, resto[:5], K.ORIGEN.get(e['src'], e['src']), e['user'], e['ip'], ('Entró' if e['ok'] else 'Rechazado') + (' *' if e.get('off') else ''))

    def boton(self, nombre):
        return next(b for b in self.query('Button') if b.name == nombre)

    def enfocar(self):
        """Solo dentro de la pestaña que se ve: enfocar algo de la otra la activaría (Textual sigue al foco)."""
        panel = self.query_one(TabbedContent).active_pane
        if panel is not None:
            enfocar_primero(panel, preferir='lista' if self.pestana == 'accesos' else 'boton')

    def on_tabbed_content_tab_activated(self, e):
        if e.tabbed_content.id == 'pestanas':
            e.stop()
            self.call_after_refresh(self.enfocar)

    async def hacer(self, accion):
        a = self.app
        if accion.startswith('informe-'):
            if accion == 'informe-persona':
                v = await a.push_screen_wait(Formulario('Accesos de un usuario', [Campo('usuario', 'Usuario')],
                                                        validar=lambda v: None if v['usuario'] else 'Escriba el usuario.', aceptar='Ver'))
                if not v:
                    return
                a.informe = (30, v['usuario'], False)
            else:
                a.informe = {'informe-1': (1, '', False), 'informe-7': (7, '', False), 'informe-30': (30, '', False),
                             'informe-fuera': (30, '', True)}[accion]
            await a.recargar('eventos')
            return
        if accion == 'comparar':
            r = await a.pedir(d.comparar)
            if r:
                await a.push_screen_wait(Texto('Comparación con la foto guardada', '\n'.join(r['salida'])))
                await a.recargar('revision')      # Inicio y esta pestaña muestran lo que acaba de encontrar la comparación
            return
        # revisar: compara y prepara la base nueva; aprobar es una sola ventana con lo que cambió y la confirmación
        r = await a.pedir(d.cambiar, 'review', herramienta='wv-aide', cambio=True)
        if r is None:
            return
        if not r['datos'].get('hay_cambios'):
            a.notify('No hay cambios que aprobar.')
            return await a.recargar('revision')
        if await a.push_screen_wait(Confirmar('¿Reconoce estos cambios?', '\n'.join(r['salida'][:40]), aceptar='Sí, aprobarlos')):
            await a.aplicar('wv-aide', 'accept', aviso='Cambios aprobados: la foto se renovó.')
