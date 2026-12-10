"""Ajuste: certificado de la VPN y su renovación."""
from rich.markup import escape

import datos as d
import ui


# ------------------------------------------------------------------ certificado
def cert_hacer(orden, *nombres, titulo='', forzar=None):
    r = ui.cambiar('', 'cert', orden, *nombres, forzar=forzar)
    if r and titulo:
        ui.leer_texto(titulo, r['salida'])


def certificado():
    c = d.certificado.fresco()
    sig, ant = c['siguiente'], 'anterior_huella' in c
    estado = {'vigente': 'vigente', 'por_vencer': '[b yellow]por vencer[/]', 'vencido': '[b red]vencido[/]'}[c['certificado']]
    texto = f'Estado: {estado}\nVence: {c["vence"]} (en {c["dias_restantes"]} días)\nHuella: {c["huella"][:23]}...'
    if sig != 'no':
        texto += (f'\n\n[b]Certificado nuevo {"listo para cambiar" if sig == "listo" else "preparado"}[/]: vence {c["siguiente_vence"]}\n'
                  f'Perfiles entregados: {c["entregados"]}' + (f'\nFaltan: {escape(", ".join(c["pendientes"]))}' if c['pendientes'] else ''))
    if sig == 'preparado':
        texto += '\n\nEntregue el perfil nuevo a cada usuario (Usuarios > su ficha > Perfil VPN) y márquelo aquí.'
    if ant:
        texto += f'\n\n[b]Cambio hecho el {c["anterior_cambiado"]}[/], todavía sin cerrar: se puede deshacer.'
        texto += '\nCuando todo funcione, «Cerrar el cambio» quita la huella vieja y ya no se podrá deshacer.'

    def confirmar_y(orden, cabecera, aviso, aceptar, escribir=None, **kw):
        def f():
            if ui.confirmar(cabecera, aviso, escribir=escribir, aceptar=aceptar):
                cert_hacer(orden, **kw)
        return f

    def entregado():
        cual = ui.menu('¿A quién ya se le entregó el perfil nuevo?', [('*', 'A todos los que faltan')] + [(u, u) for u in c['pendientes']])
        if cual:
            cert_hacer('entregado', *(c['pendientes'] if cual == '*' else [cual]))

    acciones = []
    if sig == 'no' and not ant:
        acciones.append(('Preparar certificado nuevo', confirmar_y(
            'preparar', 'Preparar el certificado nuevo', 'Se crea un certificado nuevo y se regeneran los perfiles de todos los usuarios para que '
            'confíen en el actual y en el nuevo. El servidor sigue usando el actual: nadie se corta.', 'Preparar', titulo='Certificado nuevo preparado')))
    if sig != 'no':
        acciones += [('Marcar entregado', entregado)] if c['pendientes'] else []
        acciones.append(('Cambiar ahora', confirmar_y(
            'cambiar', 'Cambiar el certificado del servidor', 'El servidor pasa a usar el certificado nuevo y OpenVPN se reinicia: las sesiones '
            'VPN se cortan unos segundos. El anterior queda de respaldo hasta cerrar el cambio.', 'Cambiar', 'CAMBIAR', titulo='Certificado cambiado',
            forzar=('Faltan perfiles por entregar', 'Esos usuarios perderán la VPN hasta recibir el perfil nuevo.', 'CAMBIAR'))))
        acciones.append(('Descartar', confirmar_y('descartar', 'Descartar el certificado nuevo',
                         'Los perfiles ya entregados siguen funcionando; se regeneran con una sola huella.', 'Descartar')))
    if ant:
        acciones.append(('Cerrar el cambio', confirmar_y('cerrar', 'Cerrar el cambio',
                         'Se quita la huella vieja de los perfiles y se borra la copia anterior: ya no se podrá deshacer.', 'Cerrar')))
        acciones.append(('Deshacer el cambio', confirmar_y(
            'deshacer', 'Deshacer el cambio', 'Se vuelve al certificado anterior y OpenVPN se reinicia: las sesiones VPN se cortan unos segundos '
            '(el nuevo se descarta).', 'Deshacer', 'DESHACER')))
    return texto, acciones
