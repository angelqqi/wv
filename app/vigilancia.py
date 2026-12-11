"""Vigilancia: cambios en archivos (integridad) y quién entró y cuándo."""
from rich.markup import escape

import avisos
import constantes as K
import datos as d
import ui


def vigilancia():
    while True:
        cambios = ui.leer(d.revision)[0]
        ui.pantalla('Vigilancia', datos=True)
        server, archivos, comparado, consejo = avisos.separar(cambios)
        lineas = []
        if server:
            lineas += ['Servidor:', *[f'• {x}' for x in server]]
        if archivos:
            lineas += [f'Archivos (comparado {comparado}):' if comparado else 'Archivos:', *[f'• {x}' for x in archivos]]
            lineas += [consejo] if consejo else []
        else:
            ui.con.print('Sin cambios en archivos desde la última revisión.', style='green')
        cortado = bool(lineas) and ui.panel(escape('\n'.join(lineas)), titulo='Avisos', color='yellow', reservar=13)
        r = ui.menu('¿Qué quiere hacer?', [*([('todo', 'Ver todos los avisos')] if cortado else []),
                                           *([('revisar', 'Revisar y aprobar los cambios')] if archivos else []),
                                           ('comparar', 'Comparar ahora'), ('accesos', 'Ver accesos'), ('que', '¿Qué es esto?')], recarga=True)
        if r is None:
            return
        if r is ui.RECARGAR:
            continue
        try:
            if r == 'todo':
                ui.leer_texto('Avisos', lineas)
            elif r == 'que':
                ui.leer_texto('Integridad de archivos', K.QUE_ES)
            elif r == 'comparar':
                ui.leer_texto('Comparación con la foto guardada', ui.leer(d.comparar)['salida'])
            elif r == 'accesos':
                accesos()
            else:
                revisar()
        except ui.Atras:
            pass
        except d.Fallo as e:
            ui.avisar(str(e), 'bold red')


def revisar():
    """Compara y prepara la base nueva; aprobar es una sola confirmación con lo que cambió."""
    r = ui.aplicar('wv-aide', 'review', aviso='Comparación hecha.')
    if r is None:
        return
    if not r['datos'].get('hay_cambios'):
        return ui.avisar('No hay cambios que aprobar.')
    if ui.confirmar('¿Reconoce estos cambios?', '\n'.join(r['salida']), aceptar='Sí, aprobarlos'):
        ui.aplicar('wv-aide', 'accept', aviso='Cambios aprobados: la foto se renovó.')


def accesos():
    while True:
        ui.pantalla('Accesos')
        r = ui.menu('Informe', [('1', 'Hoy'), ('7', '7 días'), ('30', '30 días'), ('fuera', 'Fuera de horario (30 días)'), ('u', 'De un usuario (30 días)')])
        if r is None:
            return
        try:
            if r == 'u':
                dias, usuario, fuera = 30, ui.pedir_texto('Usuario', validar=lambda x: None if x else 'Escriba el usuario.'), False
            else:
                dias, usuario, fuera = (30, '', True) if r == 'fuera' else (int(r), '', False)
            eventos = ui.leer(d.informe_accesos, dias, usuario, fuera)
        except ui.Atras:
            continue
        except d.Fallo as e:
            ui.avisar(str(e), 'bold red')
            continue
        filas = []
        for e in reversed(eventos):
            dia, _, resto = e['ts'].partition('T')
            filas.append((dia, resto[:5], K.ORIGEN.get(e['src'], e['src']), e['user'], e['ip'],
                          ('Entró' if e['ok'] else 'Rechazado') + (' *' if e.get('off') else '')))
        cab, lineas = ui.columnas(filas, ('Fecha', 'Hora', 'Origen', 'Usuario', 'Desde', 'Resultado'))
        ui.leer_texto('Accesos (* = fuera de horario)', [cab, *lineas] if lineas else ['No hay accesos en ese período.'])
