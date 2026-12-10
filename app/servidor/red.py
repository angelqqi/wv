"""Ajuste: red del servidor."""
from rich.markup import escape

import constantes as K
import datos as d
import ui


# ------------------------------------------------------------------ red
def red():
    r = d.red.fresco()
    pendiente = r.get('pending', '')

    def confirmar():
        if ui.confirmar('Confirmar el cambio de red', 'Solo vale si esta conexión es NUEVA y llegó a la dirección nueva. Al confirmar, el cambio '
                        'queda definitivo y ya no se deshace.', aceptar='Confirmar'):
            s = ui.aplicar('wv-setip', '--confirmar', json_=False)
            if s:
                ui.leer_texto('Cambio confirmado', s['salida'])

    def cambiar():
        ui.pantalla('Red del servidor')
        direccion = ui.pedir_texto('Dirección con máscara', r.get('address', ''), ayuda='Por ejemplo 192.168.1.15/24',
                                   validar=lambda x: None if '/' in x else 'Falta la máscara (…/24).')
        router = ui.pedir_texto('Router (puerta de enlace)', r.get('gateway', ''), validar=lambda x: None if x else 'Falta el router.')
        dns = ui.pedir_texto('DNS', r.get('dns', ''), ayuda='Varios separados por coma. Vacío = dejar el actual.')
        pc = ui.pedir_texto('PC de administración (opcional)', r.get('admin_pc', ''), ayuda='Su IP no se bloquea nunca. Vacío = ninguna.')
        datos = (direccion, router, dns.replace(' ', '') or '-', pc or '-')
        lineas = ui.leer(d.comprobar_red, *datos)      # la herramienta rechaza lo peligroso sin cambiar nada
        if ui.confirmar('Cambiar la red del servidor', '\n'.join(lineas) + f'\n\nLa conexión actual puede cortarse. Tendrá {K.PLAZO_RED} minutos '
                        'para entrar por la dirección nueva y confirmar; si no, vuelve la red anterior.', escribir='CAMBIAR RED', aceptar='Aplicar'):
            s = ui.aplicar('wv-setip', '--aplicar', *datos, json_=False)
            if s:
                ui.leer_texto('Cambio programado', s['salida'])

    texto = (f'Dirección: {escape(r.get("address", "-"))}\nRouter: {escape(r.get("gateway", "-"))}\n'
             f'DNS: {escape(r.get("dns", "-").replace(",", ", "))}\nPC de administración: {escape(r.get("admin_pc") or "ninguno")}' +
             (f'\n\n[b yellow]Cambio sin confirmar[/] ({escape(pendiente)}): si no se confirma pronto, vuelve la red anterior.\n'
              'Abra la app desde una conexión NUEVA a la dirección nueva y confirme aquí. Si no puede entrar, espere: la red anterior vuelve sola.' if pendiente else ''))
    return texto, [('Confirmar el cambio', confirmar)] if pendiente else [('Cambiar la red', cambiar)]
