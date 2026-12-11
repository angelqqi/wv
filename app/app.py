#!/usr/bin/env python3
"""Watchtower Vault: app de administración por menús (Rich + questionary) sobre las herramientas wv-*.
Cada pantalla lee con --json y cada cambio lo hace la herramienta; aquí no se valida nada que ella ya valide.
Se dibuja en la pantalla alternativa de la terminal: al salir, la terminal queda como estaba."""
import fcntl
import os
import signal
import sys
import tempfile
import time
import traceback

from rich.markup import escape

import avisos
import cache
import constantes as K
import datos as d
import servidor
import ui
from areas import areas
from usuarios import alta, ficha, usuarios
from vigilancia import vigilancia


def intentar(fn, defecto):
    """Una lectura de Inicio que falla no impide ver el resto."""
    try:
        return fn()
    except d.Fallo as e:
        ui.avisar(f'No se pudo leer: {e}', 'red')
        return defecto


def claves_por_vencer(claves):
    ui.pantalla('Claves vencidas o por vencer')
    r = ui.menu('Elija una cuenta', [(c['usuario'], f'{c["usuario"]} ({c["tipo"]}): ' +
                                      (f'venció hace {-c["dias"]} días' if c['dias'] < 0 else f'vence en {c["dias"]} días')) for c in claves], buscar=True)
    if r:
        ficha(r)


def pendientes():
    """[(color, texto, rótulo del atajo, acción)] en orden de importancia."""
    out = []
    server, archivos, comparado, _ = avisos.separar(intentar(lambda: d.revision()[0], []))
    for aviso in server[:2]:
        out.append(('yellow', avisos.corto(aviso), None, None))
    if len(server) > 2:
        out.append(('yellow', f'Otros avisos del servidor: {len(server) - 2}', None, None))
    if archivos:
        fecha = f' (comparado {comparado})' if comparado else ''
        out.append(('yellow', f'Cambios en archivos importantes: {len(archivos)} grupo(s){fecha}', 'Revisar los cambios en archivos', vigilancia))
    elif server:
        out[-1] = (*out[-1][:2], 'Ver los avisos del servidor', vigilancia)
    claves = intentar(d.claves, [])
    if len(claves) > 1:     # una sola línea: con muchas cuentas no crece
        vencidas = sum(c['dias'] < 0 for c in claves)
        out.append(('red' if vencidas else 'yellow', f'Claves vencidas o por vencer: {len(claves)} cuentas ({vencidas} ya vencidas)',
                    'Ver las claves por vencer', lambda: claves_por_vencer(claves)))
        claves = []
    for c in claves:
        cuando = f'venció hace {-c["dias"]} días' if c['dias'] < 0 else f'vence en {c["dias"]} días'
        out.append(('red' if c['dias'] < 0 else 'yellow', f'Clave de {c["usuario"]} ({c["tipo"]}): {cuando}',
                    f'Ver la ficha de {c["usuario"]}', lambda u=c['usuario']: ficha(u)))
    c = intentar(d.certificado, {})
    if c:
        if c['certificado'] != 'vigente':
            dias = int(c['dias_restantes'])
            out.append(('red' if dias < 0 else 'yellow', 'Certificado de la VPN: ' + (f'venció hace {-dias} días' if dias < 0 else f'vence en {dias} días'),
                        'Abrir el certificado de la VPN', lambda: servidor.abrir('certificado')))
        if 'anterior_huella' in c:
            out.append(('yellow', 'Certificado de la VPN: cambio hecho sin cerrar', 'Cerrar el cambio de certificado', lambda: servidor.abrir('certificado')))
    cuenta = intentar(d.instalacion, {}).get('cuenta_inicial')
    if cuenta:
        out.append(('yellow', f'Cuenta de instalación «{cuenta}»: sigue entrando por SSH y por el panel web. '
                    'Compruebe que su cuenta de administrador entra y ciérrela.', 'Cerrar la cuenta de instalación',
                    servidor.cerrar_cuenta))
    n = len(servidor.filas_bloqueos(intentar(d.bloqueos, {})))
    if n:
        out.append(('yellow', f'Bloqueos activos ({n}): direcciones o cuentas bloqueadas por intentos fallidos', 'Ver los bloqueos', lambda: servidor.abrir('bloqueos')))
    if intentar(d.red, {}).get('pending'):
        out.append(('red', 'Red del servidor: cambio sin confirmar, se deshace solo', 'Confirmar el cambio de red', lambda: servidor.abrir('red')))
    return out


def inicio():
    while True:
        # Inicio avisa de seguridad: lo suyo no se queda guardado más que VIGENCIA_INICIO
        cache.caducar(K.VIGENCIA_INICIO, d.personas, d.revision, d.claves, d.certificado, d.instalacion, d.bloqueos, d.red)
        try:
            with ui.con.status(ui.LEYENDO):
                personas, lista, leido = intentar(d.personas, []), pendientes(), True
        except d.Cancelado:     # sin datos no se afirma nada: ni cifras ni «Nada pendiente»
            personas, lista, leido = [], [], False
            ui.avisar('Consulta cancelada.', 'yellow')
        activas = [p for p in personas if p['estado'] == 'activo']
        ui.pantalla('Inicio', datos=True)
        opciones = [*[(f'p{i}', '→ ' + x[2]) for i, x in enumerate(lista) if x[2]],
                    ('u', 'Usuarios'), ('n', 'Nuevo usuario'), ('a', 'Áreas y carpetas'), ('v', 'Vigilancia'), ('s', 'Servidor'), ('?', 'Ayuda'), ('x', 'Salir')]
        if leido:
            ui.con.print(f'[b bright_cyan]{len(activas)}[/] usuarios activos · [b bright_cyan]{sum(p["ip_vpn"] != "-" for p in activas)}[/] con acceso remoto')
            if ui.panel('\n'.join(f'[{color}]•[/] {escape(texto)}' for color, texto, _, _ in lista) or '[green]Nada pendiente.[/]',
                        titulo='Pendiente', color='yellow' if lista else 'green', reservar=len(opciones) + 9):
                opciones.insert(0, ('todo', 'Ver todos los pendientes'))
        else:
            ui.panel('Sin leer. F5 o Ctrl+R para leer.', titulo='Pendiente', color='yellow')
        try:
            r = ui.menu('Menú principal', opciones, volver=None, recarga=True)
        except ui.Atras:        # Esc en el menú principal: salir solo si se confirma
            try:
                if ui.si('¿Salir?'):
                    return
            except ui.Atras:
                pass
            continue
        if r is ui.RECARGAR:
            continue
        if r == 'x':
            return
        try:
            if r == 'todo':
                ui.leer_texto('Pendiente', [f'• {x[1]}' for x in lista])
            elif r.startswith('p'):
                lista[int(r[1:])][3]()
            else:
                {'u': usuarios, 'n': alta, 'a': areas, 'v': vigilancia, 's': servidor.servidor,
                 '?': lambda: ui.leer_texto('Ayuda', K.AYUDA)}[r]()
        except ui.Atras:
            pass
        except d.Cancelado:
            ui.avisar('Consulta cancelada.', 'yellow')
        except d.Fallo as e:
            ui.avisar(str(e), 'bold red')
        except (ui.Inactivo, d.Cerrado):
            raise
        except Exception as e:      # un error inesperado no cierra la app: queda anotado
            ruta = os.path.join(tempfile.gettempdir(), 'wv-errores.log')
            try:
                with open(ruta, 'a', encoding='utf-8') as f:
                    f.write(time.strftime('%F %T') + '\n' + traceback.format_exc() + '\n')
            except OSError:
                pass
            ui.avisar(f'Error inesperado ({type(e).__name__}). Detalle en {ruta}', 'bold red')


def candado():
    """Deja una sola app abierta. El candado se suelta solo al terminar el proceso, aunque lo maten."""
    try:
        fd = os.open(K.CANDADO, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
    except OSError as e:
        sys.exit(f'ERROR: no se pudo abrir {K.CANDADO}: {e.strerror}')
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        quien = os.read(fd, 200).decode(errors='replace').strip()
        sys.exit('ERROR: la app ya está abierta' + (f' por {quien}' if quien else ''))
    usuario = os.environ.get('SUDO_USER') or os.environ.get('USER') or 'root'
    os.ftruncate(fd, 0)
    os.write(fd, f'{usuario} en {os.ttyname(0)} desde las {time.strftime("%H:%M")}'.encode())
    return fd      # sin cerrar: cerrarlo soltaría el candado


def main():
    if os.geteuid() != 0 and not os.environ.get('WV_SIN_ROOT'):     # WV_SIN_ROOT: solo para pruebas con herramientas falsas
        sys.exit('ERROR: ejecutar con sudo')
    if not (sys.stdin.isatty() and sys.stdout.isatty()):
        sys.exit('ERROR: se necesita una terminal')
    candado()
    # Ctrl+C vale dentro de una pregunta (ahí es una tecla y vuelve un paso) y durante una lectura, que cancela
    # (llamadas.leer_con_plazo). Mientras se cambia algo o se muestran claves no hace nada.
    signal.signal(signal.SIGINT, lambda *_: None)
    try:
        with ui.con.screen(hide_cursor=False):
            inicio()
    except ui.Inactivo:
        print(f'La app se cerró tras {max(1, K.INACTIVIDAD // 60)} minutos sin uso.')
    except d.Cerrado:
        sys.exit(1)


if __name__ == '__main__':
    main()
