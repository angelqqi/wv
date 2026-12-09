"""Ajuste: integridad de archivos (AIDE)."""
from rich.markup import escape

import constantes as K
import datos as d
import ui
from .comun import elegir_fila


# ------------------------------------------------------------------ integridad de archivos
def aide():
    a = d.aide()
    if not a:
        return 'La integridad de archivos todavía no está instalada (etapa 16).', []
    base, h = a['base'], a['revision_diaria']
    nuevo_aviso = 'Guardado. Falta aprobar la foto nueva en Vigilancia > Revisar y aprobar.'

    def grupo():
        n = elegir_fila('¿Qué grupo?', [(g['nombre'], ('Sí' if g['activo'] else 'No', g['titulo'], len(g['rutas']))) for g in a['grupos']],
                        ('Vigilado', 'Grupo', 'Rutas'))
        return n and next(g for g in a['grupos'] if g['nombre'] == n)

    def activar():
        g = grupo()
        if not g:
            return
        nuevo = 'off' if g['activo'] else 'on'
        if ui.confirmar(('Dejar de vigilar' if nuevo == 'off' else 'Vigilar') + f': {g["titulo"]}',
                        ('Los cambios en estos archivos ya no se avisarán.' if nuevo == 'off' else 'Estos archivos entran en la comparación diaria.')
                        + '\nDespués hay que aprobar la foto nueva en Vigilancia.', aceptar='Sí'):
            ui.aplicar('wv-aide', 'group', g['nombre'], nuevo, '--apply', aviso=nuevo_aviso)

    def rutas():
        g = grupo()
        if g:
            ui.leer_texto(g['titulo'], g['rutas'] + ([] if g['activo'] else ['', '(grupo apagado: no se compara)']))

    ruta_ok = lambda x: None if x.startswith('/') else 'La ruta empieza con /.'

    def ruta_mas():
        g = grupo()
        if g:
            v = ui.pedir_texto('Ruta a vigilar', ayuda='Empieza con /. Una carpeta incluye lo que hay dentro.', validar=ruta_ok)
            ui.aplicar('wv-aide', 'path', 'add', g['nombre'], v, '--apply', aviso=nuevo_aviso)

    def ruta_menos():
        g = grupo()
        if not g:
            return
        v = ui.menu(f'¿Qué ruta se quita de {g["titulo"]}?', [(x, x) for x in g['rutas']])
        if v and ui.confirmar('Quitar ruta', f'{v} dejará de vigilarse.', aceptar='Quitar'):
            ui.aplicar('wv-aide', 'path', 'del', g['nombre'], v, '--apply', aviso=nuevo_aviso)

    def exclusiones():
        ui.pantalla('Rutas excluidas de la comparación')
        ui.panel(escape('\n'.join(a['excluidos'])) or 'No hay exclusiones.')
        op = ui.menu('¿Qué quiere hacer?', [('mas', 'Agregar una exclusión'), *([('menos', 'Quitar una exclusión')] if a['excluidos'] else [])])
        if op == 'mas':
            v = ui.pedir_texto('Ruta que no se compara', validar=ruta_ok)
            ui.aplicar('wv-aide', 'exclude', 'add', v, '--apply', aviso=nuevo_aviso)
        elif op == 'menos':
            v = ui.menu('¿Qué exclusión se quita?', [(x, x) for x in a['excluidos']])
            if v and ui.confirmar('Quitar exclusión', f'{v} volverá a compararse.', aceptar='Quitar'):
                ui.aplicar('wv-aide', 'exclude', 'del', v, '--apply', aviso=nuevo_aviso)

    def hora():
        ui.pantalla('Hora y comparación')
        v = ui.pedir_texto('Hora de la comparación diaria', h['hora'], validar=lambda x: None if K.HORA.fullmatch(x) else 'Va como HH:MM.')
        retraso = ui.pedir_texto('Minutos de margen (0 a 720)', h['retraso_max_min'], ayuda='El servidor elige un momento al azar dentro del margen.',
                                 validar=lambda x: None if x.isdigit() else 'Es un número.')
        check = ui.si('¿Mostrar la comparación en los avisos de Inicio?', a['comparar_en_check'])
        nuevos = [x for x, cambio in ((f'daily_time={v}', v != h['hora']), (f'random_delay_minutes={retraso}', retraso != str(h['retraso_max_min'])),
                                      (f'check_in_wv_check={"true" if check else "false"}', check != a['comparar_en_check'])) if cambio]
        if not nuevos:
            return ui.avisar('No cambió nada.', 'yellow')
        ui.aplicar('wv-aide', 'set', *nuevos, '--apply', aviso='Guardado y aplicado.')

    texto = ((f'Foto guardada el {base["creada"][:16].replace("T", " ")} por {escape(base["por"])}' if base else 'Todavía no hay foto guardada')
             + f'\nComparación diaria desde las {h["hora"]} (hasta {h["retraso_max_min"]} min después)\n'
             f'Aparece en los avisos de Inicio: {"sí" if a["comparar_en_check"] else "no"}\n'
             f'Grupos vigilados: {sum(g["activo"] for g in a["grupos"])} de {len(a["grupos"])} · rutas excluidas: {len(a["excluidos"])}')
    return texto, [('Activar o apagar un grupo', activar), ('Ver rutas', rutas), ('Agregar ruta', ruta_mas), ('Quitar ruta', ruta_menos),
                   ('Exclusiones', exclusiones), ('Hora y comparación', hora),
                   ('Historial', lambda: ui.leer_texto('Quién actualizó la foto', ui.leer(d.historial_aide) or ['Sin registros.']))]
