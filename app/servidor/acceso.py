"""Ajustes: acceso desde internet, correo de avisos, horario y feriados."""
import re

from rich.markup import escape

import constantes as K
import datos as d
import ui
from .comun import elegir_fila


# ------------------------------------------------------------------ acceso desde internet
def internet():
    i = d.internet()
    activo = i.get('acceso_internet') == 'si'

    def activar():
        ui.pantalla('Acceso desde internet')
        direccion = ui.pedir_texto('Dirección (dominio o IP pública fija)', i.get('direccion', ''),
                                   validar=lambda x: None if x else 'Falta la dirección.')
        url = ui.pedir_texto('URL de actualización (solo con dominio; opcional)', secreto=True, ayuda='Se guarda como clave: no se muestra después.')
        if ui.confirmar('Activar el acceso desde internet', f'Dirección: {direccion}\nLa VPN aceptará conexiones desde internet (puerto UDP 1194). '
                        'SSH, el panel web y las carpetas siguen cerrados.'):
            ui.aplicar('wv-internet', 'activar', direccion, *(['-'] if url else []), stdin=url + '\n' if url else '', json_=False,
                       aviso='Acceso desde internet activado.')

    def apagar():
        if ui.confirmar('Apagar el acceso desde internet', 'La VPN volverá a aceptar solo la red de la oficina. '
                        'Quienes trabajan desde fuera dejarán de poder entrar.', aceptar='Apagar'):
            ui.aplicar('wv-internet', 'desactivar', json_=False, aviso='Acceso desde internet apagado.')

    texto = f'Estado: [b]{"encendido" if activo else "apagado"}[/]\n' + (
        f'Dirección: {escape(i.get("direccion", ""))}\nActualización del DNS: {i.get("actualizador")}\n'
        f'Puerto de la VPN desde internet: {i.get("puerto_1194_desde_internet")}\n' if activo else '') + \
        f'Los perfiles apuntan a: {escape(i.get("perfiles_apuntan_a", "-"))}'
    return texto, ([('Cambiar', activar), ('Actualizar ahora', lambda: ui.aplicar('wv-internet', 'actualizar', json_=False, aviso='Aviso de IP enviado al DNS.')),
                    ('Apagar', apagar)] if activo else [('Activar', activar)])


# ------------------------------------------------------------------ correo
def correo():
    ac = d.config_accesos()
    c = ac.get('correo', {})

    def configurar():
        ui.pantalla('Correo de avisos')
        enviar = ui.si('¿Enviar avisos por correo?', c.get('enabled', False))
        preset = ui.menu('Servicio de correo', [('google', 'Gmail'), ('other', 'Otro servidor (SMTP)')], volver=None, inicial=c.get('preset', 'google'))
        user = ui.pedir_texto('Cuenta que envía', c.get('user', ''), ayuda='La dirección completa, por ejemplo avisos@gmail.com')
        pares = [f'preset={preset}', f'user={user}']
        if preset == 'other':      # con Gmail el servidor, el puerto y el cifrado los pone la herramienta
            otro = c.get('preset') == 'other'
            host = ui.pedir_texto('Servidor SMTP', c.get('host', '') if otro else '', ayuda='smtp.miempresa.cl',
                                  validar=lambda x: None if re.fullmatch(r'[A-Za-z0-9.-]+', x) else 'Escriba el servidor del proveedor.')
            port = ui.pedir_texto('Puerto', c.get('port', 587) if otro else 587,
                                  validar=lambda x: None if x.isdigit() and 0 < int(x) < 65536 else 'Un número entre 1 y 65535.')
            security = ui.menu('Cifrado', [('starttls', 'STARTTLS (puerto 587)'), ('ssl', 'SSL/TLS (puerto 465)')], volver=None,
                               inicial=c.get('security', 'starttls'))
            pares += [f'host={host}', f'port={port}', f'security={security}']
        destinos = ui.pedir_texto('Quién recibe los avisos', ', '.join(c.get('recipients', [])), ayuda='Varios correos separados por coma.')
        ui.aplicar('wv-access', 'set', 'mail', *pares, f'recipients={destinos}', f'enabled={"true" if enviar else "false"}', '--apply',
                   aviso='Correo guardado.')

    def clave():
        ui.pantalla('Contraseña del correo')
        v = ui.pedir_texto('Contraseña de la cuenta', secreto=True, ayuda='En Gmail: una contraseña de aplicación.',
                           validar=lambda x: None if x else 'Escriba la contraseña.')
        ui.aplicar('wv-access', 'set-password', stdin=v + '\n', aviso='Contraseña guardada.')

    texto = (f'Estado: [b]{"encendido" if c.get("enabled") else "apagado"}[/]\n'
             f'Servicio: {"Gmail" if c.get("preset", "google") == "google" else "Otro servidor"} '
             f'({c.get("host") or "smtp.gmail.com"}:{c.get("port")}, {"SSL/TLS" if c.get("security") == "ssl" else "STARTTLS"})\n'
             f'Cuenta que envía: {escape(c.get("user") or "-")}\n'
             f'Reciben los avisos: {escape(", ".join(c.get("recipients", [])) or "nadie todavía")}\n'
             f'Contraseña guardada: {"sí" if ac.get("clave_correo_guardada") else "no"}')
    return texto, [('Configurar', configurar), ('Contraseña', clave),
                   ('Enviar prueba', lambda: ui.aplicar('wv-access', 'test-mail', aviso='Correo de prueba enviado: revise la bandeja.'))]


# ------------------------------------------------------------------ horario y feriados
def horario():
    h, feriados = d.config_accesos().get('acceso', {}), d.feriados()

    def cambiar():
        ui.pantalla('Horario laboral')
        hora = lambda x: None if K.HORA.fullmatch(x) else 'Las horas van como HH:MM, por ejemplo 08:00.'
        start = ui.pedir_texto('Desde', h.get('start', ''), validar=hora)
        end = ui.pedir_texto('Hasta', h.get('end', ''), validar=lambda x: hora(x) or (None if x > start else 'Debe ser posterior al inicio.'))
        dias = ui.pedir_texto('Días', ','.join(h.get('workdays', [])), ayuda=', '.join(K.DIAS) + ' (separados por coma)',
                              validar=lambda x: None if x and all(p in K.DIAS for p in re.split(r'[,\s]+', x) if p) else 'Días: ' + ', '.join(K.DIAS))
        ui.aplicar('wv-access', 'set', 'access', f'start={start}', f'end={end}', f'workdays={dias}', '--apply', aviso='Horario guardado.')

    def agregar():
        ui.pantalla('Nuevo feriado')
        dia = ui.pedir_texto('Fecha (AAAA-MM-DD)', validar=lambda x: None if re.fullmatch(r'\d{4}-\d\d-\d\d', x) else 'Escriba AAAA-MM-DD.')
        nombre = ui.pedir_texto('Nombre', validar=lambda x: None if x else 'Falta el nombre.')
        ui.aplicar('wv-access', 'holiday', 'add', dia, nombre)

    def quitar():
        dia = elegir_fila('¿Qué feriado se quita?', [(k, (k, v)) for k, v in feriados.items()], ('Fecha', 'Feriado'))
        if dia and ui.confirmar('Quitar feriado', f'{dia}  {feriados[dia]}', aceptar='Quitar'):
            ui.aplicar('wv-access', 'holiday', 'del', dia)

    texto = (f'Días: {", ".join(K.DIAS.get(x, x) for x in h.get("workdays", []))}\nDe {h.get("start")} a {h.get("end")}\n'
             f'Revisión de accesos cada {h.get("interval_minutes")} minutos\n\nFeriados:\n'
             + (escape('\n'.join(f'  {k}  {v}' for k, v in feriados.items())) or '  ninguno'))
    return texto, [('Cambiar horario', cambiar), ('Agregar feriado', agregar), ('Quitar feriado', quitar)]
