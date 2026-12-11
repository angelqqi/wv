"""Ajustes: puntos de restauración e instalación."""
from rich.markup import escape

import constantes as K
import datos as d
import ui
from .comun import elegir_fila


# ------------------------------------------------------------------ puntos de restauración
def restaurar():
    r = d.puntos()
    puntos = r['puntos']

    def elegir():
        i = elegir_fila('¿Qué punto?', [(x['id'], (x['fecha'][:16], 'Antes de restaurar' if x['tipo'] == 'previo' else 'Manual', x['usuario'], x['nota']))
                                        for x in puntos], ('Fecha', 'Tipo', 'Quién', 'Nota'))
        if not i:
            return None, ''
        x = next(x for x in puntos if x['id'] == i)
        return x, f'{x["fecha"][:16]}, {x["usuario"]}, {x["archivos"]} archivos' + (f'\n«{x["nota"]}»' if x['nota'] else '')

    def crear():
        ui.pantalla('Crear un punto de restauración')
        nota = ui.pedir_texto('Para qué es (opcional)', ayuda='Ej.: antes de cambiar la IP.',
                              validar=lambda x: None if len(x) <= 120 else 'Hasta 120 caracteres.')
        ui.aplicar('wv-restaurar', 'crear', *(['--nota', nota] if nota else []), aviso='Punto creado.')

    def volver_a():
        x, quien = elegir()
        if x and ui.confirmar(
                'Restaurar la configuración',
                f'{quien}\n\nSe reinician Samba y OpenVPN (los archivos abiertos y las conexiones VPN se cortan). {K.AVISO_WEBMIN}\n\n'
                'Se reponen los archivos de configuración de ese momento: lo que cambió después en ellos se pierde. Antes se guarda un punto '
                'nuevo para poder deshacerlo. No se tocan los usuarios ni sus claves.\nSi se cambia la red, hágalo desde la consola del servidor.',
                escribir='RESTAURAR', aceptar='Restaurar'):
            s = ui.aplicar('wv-restaurar', 'restaurar', x['id'])
            if s is not None:
                ui.leer_texto('Configuración restaurada', s['salida'])

    def quitar():
        x, quien = elegir()
        if x and ui.confirmar('Quitar el punto', f'{quien}\n\nSe borra esta copia. No cambia el servidor.', aceptar='Quitar'):
            ui.aplicar('wv-restaurar', 'quitar', x['id'], aviso='Punto borrado.')

    libre = f'; {r["libre_bytes"] // 2**20} MiB libres' if r.get('libre_bytes') is not None else ''
    texto = (f'{len(puntos)} punto(s). Se guardan en {escape(r["carpeta"])} ({"disco de datos" if r["disco_de_datos"] else "mismo disco del sistema"}){libre}.\n'
             f'Ocupan {r.get("total_bytes", 0) // 1024} KiB. Se conservan los {r["conservar"]} más nuevos.'
             + ('' if r['disco_de_datos'] else '\nAviso: si el disco del sistema falla, también se pierden.')
             + ''.join(f'\n  {escape(x["fecha"][:16])}  {escape(x["usuario"])}  {escape(x["nota"])}' for x in puntos[:8]))
    return texto, [('Crear punto', crear), ('Restaurar', volver_a), ('Quitar', quitar),
                   ('Historial', lambda: ui.leer_texto('Historial de puntos', ui.leer(d.historial_restaurar) or ['Sin registros.']))]


# ------------------------------------------------------------------ instalación
def cerrar_cuenta():
    cuenta = ui.leer(d.instalacion.fresco).get('cuenta_inicial')
    if not cuenta:
        return ui.avisar('La cuenta de instalación ya está cerrada.', 'yellow')
    if not ui.confirmar(
            'Cerrar la cuenta de instalación',
            f'«{cuenta}» dejará de entrar por SSH y por el panel web. Seguirá entrando en la consola del servidor, para emergencias.\n\n'
            f'{K.AVISO_WEBMIN}\n\nAntes de seguir, compruebe en otra conexión que su cuenta de administrador (adm-…) entra al servidor y al '
            'panel web. Si algo falla al cerrar, la configuración anterior se restaura sola.', escribir='CERRAR', aceptar='Cerrar la cuenta'):
        return
    r = ui.aplicar('wv-install', '--cerrar-cuenta-inicial', json_=False)
    if r is not None:
        ui.leer_texto('Cuenta de instalación cerrada', r['salida'][-4:])


def instalacion():
    i = d.instalacion()
    cuenta = i['cuenta_inicial']
    cab, lineas = ui.columnas([(e['numero'], e['descripcion'][:58], e['estado']) for e in i['etapas']], ('Etapa', 'Qué hace', 'Estado'))
    texto = escape('\n'.join([cab, *lineas])) + '\n\n' + (
        f'[b yellow]Cuenta de instalación «{escape(cuenta)}»: abierta.[/] Todavía entra por SSH y por el panel web: mientras siga abierta, el servidor no está terminado. '
        'Ciérrela cuando haya comprobado que su cuenta de administrador (adm-…) entra. Seguirá sirviendo en la consola, para emergencias.' if cuenta
        else 'La cuenta de instalación está cerrada.')
    return texto, [('Cerrar la cuenta de instalación', cerrar_cuenta)] if cuenta else []
