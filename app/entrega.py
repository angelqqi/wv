"""Entrega de claves, código QR y perfil VPN: se muestran una sola vez."""
import base64
import select
import sys

from rich.text import Text

import constantes as K
import datos as d
import ui


def qr_texto(filas, margen=4):
    ancho = len(filas[0]) + 2 * margen
    vacia = [False] * ancho
    m = [vacia] * margen + [[False] * margen + f + [False] * margen for f in filas] + [vacia] * margen
    if len(m) % 2:
        m.append(vacia)
    lineas = [''.join(' ▄▀█'[2 * a + b] for a, b in zip(m[i], m[i + 1])) for i in range(0, len(m), 2)]
    return Text('\n'.join(lineas), style='#000000 on #ffffff', no_wrap=True)


def copiar(texto):
    sys.stdout.write(f'\x1b]52;c;{base64.b64encode(texto.encode()).decode()}\x07')     # portapapeles de la terminal (OSC 52)
    sys.stdout.flush()


def entregar(usuario, secretos):
    claves = {K.ETIQUETAS[k]: v for k, v in secretos.items() if k in K.ETIQUETAS}
    perfil, otp = secretos.get('perfil_vpn', ''), secretos.get('otp_url', '')
    nota = ''
    while True:
        ui.pantalla(f'Entregar a {usuario}' if claves or otp else f'Perfil VPN de {usuario}')
        if claves or otp:
            ui.con.print('Se muestra una sola vez.\n', style='yellow')
        for etiqueta, valor in claves.items():
            ui.con.print(f'{etiqueta}:', style='bold')
            ui.con.print(f'  {valor}', markup=False, soft_wrap=True)
        if otp:
            ui.con.print('Código del teléfono: opción «Ver código QR».')
        if perfil:
            ui.con.print(f'Perfil VPN (.ovpn): {len(perfil.splitlines())} líneas. Pegarlo en un archivo con extensión .ovpn en el equipo de la persona.')
        if nota:
            ui.con.print(nota, style='green', markup=False)
        opciones = [(f'c:{e}', f'Copiar {e[0].lower()}{e[1:]}') for e in claves]
        opciones += [('qr', 'Ver código QR')] if otp else []
        opciones += [('perfil', 'Copiar perfil VPN')] if perfil else []
        opciones += [('fuera', 'Mostrar en consola'), ('fin', 'Aceptar')]
        try:
            r = ui.menu(' ', opciones, volver=None)
            if r == 'fin':
                if (claves or otp) and not ui.si('No se podrá volver a ver. ¿Cerrar?'):
                    continue
                return
            if r == 'qr':
                ui.con.clear()
                try:
                    ui.con.print(qr_texto(ui.leer(d.qr, otp)))
                except (d.Fallo, d.Cancelado) as e:     # cancelar aquí no puede sacar de la entrega: se perderían las claves
                    ui.con.print(f'{e if isinstance(e, d.Fallo) else "Dibujo cancelado."}\n{otp}', markup=False, soft_wrap=True)
                ui.con.print('\n1. Abrir la app de códigos\n2. Escanear el cuadro' + ('\n3. Anotar la clave' if claves else ''))
                ui.menu(' ', [], volver='‹ Volver')
            elif r == 'perfil':
                copiar(perfil)
                nota = 'Perfil copiado. Si no lo puede pegar, use «Mostrar en consola» y seleccione el texto.'
            elif r == 'fuera':
                mostrar_fuera(usuario, claves, otp, perfil)
            else:
                copiar(claves[r[2:]])
                nota = f'{r[2:]} copiada.'
        except ui.Atras:
            nota = 'Para salir de esta pantalla elija «Aceptar».'


def mostrar_fuera(usuario, claves, otp, perfil):
    """Sale un momento a la terminal normal, que sí se puede desplazar. Lo impreso queda en su historial."""
    ui.con.set_alt_screen(False)
    try:
        print('\n'.join([f'{e}: {v}' for e, v in claves.items()] + ([f'Código del teléfono: {otp}'] if otp else [])
                        + (['', f'--- {usuario}.ovpn ---', perfil.rstrip('\n'), '--- fin ---'] if perfil else [])))
        print('\nQuedará en el historial de esta terminal. Enter para volver a la app. ', end='', flush=True)
        if not select.select([sys.stdin], [], [], K.INACTIVIDAD)[0]:
            raise ui.Inactivo
        sys.stdin.readline()
    finally:
        ui.con.set_alt_screen(True)
