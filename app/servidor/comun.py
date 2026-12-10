"""Dibujo de un panel de ajuste y selección de filas."""
import datos as d
import ui


def panel(titulo, ayuda, estado):
    while True:
        try:
            texto, acciones = ui.leer(estado)
        except d.Fallo as e:
            return ui.avisar(str(e), 'bold red')
        ui.pantalla(titulo, datos=True)
        ui.panel(texto)
        r = ui.menu('¿Qué quiere hacer?', [*[(i, rotulo) for i, (rotulo, _) in enumerate(acciones)],
                                           *([('?', 'Cómo funciona')] if ayuda else [])], recarga=True)
        if r is None:
            return
        if r is ui.RECARGAR:
            continue
        try:
            if r == '?':
                ui.leer_texto(titulo, ui.con.render_str(ayuda).plain)
            else:
                acciones[r][1]()
        except ui.Atras:
            pass
        except d.Fallo as e:
            ui.avisar(str(e), 'bold red')


def elegir_fila(pregunta, filas, titulos, recarga=False):
    """filas: [(valor, columnas)]. Devuelve el valor o None."""
    if not filas:
        ui.avisar('No hay nada que elegir.', 'yellow')
        return None
    cab, lineas = ui.columnas([c for _, c in filas], titulos)
    return ui.menu(pregunta, [(None, cab), *[(v, l) for (v, _), l in zip(filas, lineas)]], recarga=recarga)
